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
    # no level waits for a sheet: a second sheet of the same floor, or two titles that slipped under a roof nobody else draws
    mine = series("P", 200, [1, 2, 3, 3, 4], "SANITARY ")
    got, why = pairs(mine, arch)
    assert {p["sheet_number"] for p, _a in got} == {"P-200.00", "P-201.00"} and set(why) == {"P-202.00", "P-203.00", "P-204.00"}, why
    assert "nothing settles which: the title of P-204.00, after them, may be wrong too" in why["P-204.00"]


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
    ("an enlarged plan", series("P", 200, FOUR, "SANITARY ") + [pg("P-210.00", "ENLARGED 3RD FLOOR SANITARY PLAN", 3), pg("P-211.00", "PARTIAL 3RD FLOOR SANITARY PLAN", 3)],
     4),                       # (since the join a plan of part of a floor is laid on no whole plan: it is named, with its reason)
    ("a typical sheet and a floor of its own", [pg("P-201.00", "1ST FLOOR SANITARY PLAN", 1), pg("P-202.00", "2ND-4TH FLOOR SANITARY PLAN", (2, 3, 4)),
                                                pg("P-203.00", "3RD FLOOR SANITARY PLAN", 3)], 4),
    ("the framing as it is beside the new", series("S", 100, FOUR, "FRAMING ") + [pg("S-110.00", "EXISTING 3RD FLOOR FRAMING PLAN", 3)], 4),
    ("the elevator's bulkhead beside the bulkhead", series("S", 100, [*FOUR, "ROOF", "BULKHEAD"], "FRAMING ") + [
        pg("S-110.00", "ELEVATOR BULKHEAD FRAMING PLAN", "BULKHEAD")], 6)])       # (a level of its own since the join, and no architect's plan is titled for it: named)
def test_two_right_sheets_of_a_floor_are_not_contested(name, mine, n):
    got, why = pairs(mine, series("A", 100, [*FOUR, "ROOF", "BULKHEAD"]))
    assert len(got) == n and not wrong(got) and not any("both say" in w for w in why.values()), (name, why)
    assert {p["sheet_number"] for p, _a in got} | set(why) == {p["sheet_number"] for p in mine}, (name, why)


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


# -- the ground, the floor as the first digit, two sheets a floor ---------------------------------------------------------------------------

@pytest.mark.parametrize("ground", ["UNDERGROUND SANITARY PLAN", "CELLAR FLOOR SANITARY PLAN UNDERGROUND"])
def test_a_floors_sheet_with_the_title_of_the_ground_is_never_laid_on_the_lowest_floor(ground):
    levels = ["CELLAR", 1, 2, 3, 4, "ROOF"]
    arch = series("A", 100, levels)

    def sheets():
        return [pg("P-200.00", ground, "GROUND"), *series("P", 201, levels, "SANITARY ")]
    got = SK.pair_by_title_level(sheets(), arch)
    assert [(p["sheet_number"], a["sheet_number"]) for p, a in got["below_slab"]] == [("P-200.00", "A-100.00")] and not got["refused"] and not got["ground_contested"]
    for i in range(1, 7):
        mine = sheets()
        mine[i]["sheet_title"] = ground
        got = SK.pair_by_title_level(mine, arch)
        why = {p["sheet_number"]: w for p, w in got["refused"]}
        assert [p["sheet_number"] for p, _a in got["below_slab"]] in (["P-200.00"], []), (i, why)
        assert "both say UNDERGROUND" in why[mine[i]["sheet_number"]] and mine[i] in got["ground_contested"], (i, why)
        assert {p["sheet_number"] for p, _a, _o in got["pairs"]} == {p["sheet_number"] for k, p in enumerate(mine) if k not in (0, i)}, (i, why)


def test_the_ground_may_be_drawn_after_the_cellar_or_last():
    for order in (["CELLAR", "GROUND", 1, 2, 3], ["GROUND", "CELLAR", 1, 2, 3], ["CELLAR", 1, 2, 3, "GROUND"]):
        mine = [pg(f"P-{200 + i}.00", "UNDERGROUND SANITARY PLAN" if x == "GROUND" else f"{words(x)} SANITARY PLAN", x) for i, x in enumerate(order)]
        got = SK.pair_by_title_level(mine, series("A", 100, ["CELLAR", 1, 2, 3]))
        assert len(got["pairs"]) == 4 and len(got["below_slab"]) == 1 and not got["refused"], (order, got["refused"])


def digits(letter, levels, word=""):
    """X-001 for the cellar, then the floor as the first digit: X-101, X-201, X-301."""
    storeys = [x for x in levels if x != "CELLAR"]
    return [pg(f"{letter}-{'001' if x == 'CELLAR' else f'{storeys.index(x) + 1}01'}.00", f"{words(x)} {word}PLAN", x) for x in levels]


@pytest.mark.parametrize("letter, word", [("P", "SANITARY "), ("S", "FRAMING ")])
@pytest.mark.parametrize("levels", [[1, 2, 3], ["CELLAR", 1, 2, 3, 4, "ROOF"], [1, (2, 3, 4), (5, 6, 7), "ROOF"], [1, 2, "MEZZANINE", 3, "ROOF"]], ids=str)
def test_where_the_floor_is_the_first_digit_a_copied_or_a_swapped_title_is_seen_all_the_same(letter, word, levels):
    whole, why = pairs(digits(letter, levels, word), digits("A", levels))
    assert len(whole) == len(levels) and not wrong(whole) and not why, why
    for i, j in itertools.combinations(range(len(levels)), 2):
        for kind in ("copy down", "copy up", "swap"):
            for on_the_architects in (False, True):
                a, mine = digits("A", levels), digits(letter, levels, word)
                it = a if on_the_architects else mine
                one, two = it[i]["sheet_title"], it[j]["sheet_title"]
                it[i]["sheet_title"], it[j]["sheet_title"] = {"copy down": (two, two), "copy up": (one, one), "swap": (two, one)}[kind]
                got, why = pairs(mine, a)
                assert not wrong(got), (it[i]["sheet_number"], it[j]["sheet_number"], kind, on_the_architects, wrong(got))
                assert {p["sheet_number"] for p, _a in got} | set(why) == {p["sheet_number"] for p in mine}


def test_the_rival_with_the_right_number_is_not_passed_over_for_the_copy():
    """S-201 prints 3RD FLOOR as S-301 does: S-301 is the third floor's, and nobody says that S-201 is."""
    arch, mine = digits("A", [1, 2, 3, 4]), digits("S", [1, 2, 3, 4], "FRAMING ")
    mine[1]["sheet_title"] = mine[2]["sheet_title"]
    got, why = pairs(mine, arch)
    assert {(p["sheet_number"], a["sheet_number"]) for p, a in got} == {("S-101.00", "A-101.00"), ("S-301.00", "A-301.00"), ("S-401.00", "A-401.00")}, why
    assert "S-201.00 is 2ND FLOOR, which no other sheet prints" in why["S-201.00"] and "S-301.00" not in why


@pytest.mark.parametrize("letter, word", [("P", "PLUMBING "), ("S", "FRAMING ")])
def test_two_roof_plans_cost_no_floor(letter, word):
    arch = series("A", 100, ["CELLAR", *FOUR, "ROOF"])
    for second in ("MAIN ROOF", "ROOF"):
        mine = series(letter, 101, [*FOUR, "ROOF"], word) + [pg(f"{letter}-106.00", f"{second} {word}PLAN", "ROOF")]
        got, why = pairs(mine, arch)
        assert {p["sheet_number"] for p, _a in got} == {f"{letter}-10{i}.00" for i in FOUR} and len(why) == 2, why
        assert all("both say ROOF; one title may be wrong" in w for w in why.values()), why


@pytest.mark.parametrize("rows", [FOUR + FOUR, [x for x in FOUR for _k in "ab"]], ids=["one set after the other", "side by side"])
def test_a_trade_that_draws_each_floor_on_two_sheets_copied_nothing(rows):
    arch = series("A", 100, ["CELLAR", *FOUR, "ROOF"])
    got, why = pairs(series("P", 201, rows, "PLUMBING "), arch)
    assert len(got) == 8 and not wrong(got) and not why, why
    for i, j in ((1, 2), (2, 1), (5, 6)):                          # ... and one that is wrong among them is still seen
        for swap in (False, True):
            mine = series("P", 201, rows, "PLUMBING ")
            if mine[i]["sheet_title"] == mine[j]["sheet_title"]:
                continue
            mine[i]["sheet_title"], mine[j]["sheet_title"] = mine[j]["sheet_title"], mine[i]["sheet_title"] if swap else mine[j]["sheet_title"]
            got, why = pairs(mine, arch)
            assert not wrong(got) and mine[i]["sheet_number"] in why, (i, j, swap, wrong(got), why)


def test_the_elevators_bulkhead_beside_the_bulkhead_leaves_the_numbers_their_say():
    levels = [1, 2, 3, (4, 5, 6), 7, "ROOF", "BULKHEAD"]
    arch = series("A", 1, ["CELLAR", *levels[:-2]])
    arch = [dict(p, sheet_number=f"A-00{i}.00") for i, p in enumerate(arch, 1)] + [pg("A-009.00", "ROOF/BULKHEAD PLAN", ("ROOF", "BULKHEAD"))]
    for i, j in itertools.permutations(range(6), 2):
        mine = series("S", 101, levels, "FRAMING ") + [pg("S-110.00", "ELEVATOR BULKHEAD FRAMING PLAN", "BULKHEAD")]
        mine[i]["sheet_title"] = mine[j]["sheet_title"]
        got, why = pairs(mine, arch)
        # the elevator's bulkhead is a level of its own that this architect does not draw: its framing sheet is named, never paired
        assert not wrong(got) and len(got) >= len(mine) - 3 and set(why) <= {mine[i]["sheet_number"], mine[j]["sheet_number"], "S-110.00"}, (i, j, why)


@pytest.mark.parametrize("letter, word", [("P", "SANITARY "), ("S", "FRAMING ")])
def test_titles_that_slipped_under_a_bulkhead_nobody_else_draws_are_refused_to_the_top(letter, word):
    levels = ["CELLAR", 1, 2, 3, 4, 5, "ROOF", "BULKHEAD"]
    arch = series("A", 100, levels[:-1])
    for n in (2, 3):
        mine = series(letter, 200, levels, word)
        for k in range(len(levels) - n, len(levels)):
            mine[k]["sheet_title"] = f"{words(levels[k - 1])} {word}PLAN"
        got, why = pairs(mine, arch)
        assert not wrong(got) and {p["sheet_number"] for p in mine[-n - 1:]} <= set(why) and len(got) == len(levels) - n - 1, (n, wrong(got), why)


def test_the_subcellar_and_the_cellar_or_two_storeys_that_changed_places():
    for levels, one in ((["SUBCELLAR", "CELLAR", 1, 2], 0), ([1, 2], 0), ([1, 2, 3], 0)):
        for letter, word in (("P", "SANITARY "), ("S", "FRAMING ")):
            arch, mine = series("A", 100, levels), series(letter, 200, levels, word)
            assert len(pairs(mine, arch)[0]) == len(levels)
            two = len(levels) - 1 if levels[0] == 1 else 1
            mine[one]["sheet_title"], mine[two]["sheet_title"] = mine[two]["sheet_title"], mine[one]["sheet_title"]
            got, why = pairs(mine, arch)
            assert not wrong(got) and {mine[one]["sheet_number"], mine[two]["sheet_number"]} <= set(why), (levels, letter, why)
    # a set that numbers every trade down the building is no such case
    down = [3, 2, 1]
    assert len(pairs(series("P", 200, down, "SANITARY "), series("A", 100, down))[0]) == 3


def test_a_typical_sheet_and_its_revision_are_one_sheet():
    arch = series("A", 100, [1, (2, 3, 4), "ROOF"])
    mine = series("P", 200, [1, (2, 3, 4), "ROOF"], "SANITARY ") + [pg("P-201.01", "2ND-4TH FLOOR SANITARY PLAN", (2, 3, 4))]
    got, why = pairs(mine, arch)
    assert len(got) == 4 and not why, why
    mine[-1]["sheet_title"] = "1ST FLOOR SANITARY PLAN"            # one number, two floors: nothing says which
    got, why = pairs(mine, arch)
    assert "P-201.00 and P-201.01 are one sheet by their number" in why["P-201.00"] and "P-201.01" in why, why
