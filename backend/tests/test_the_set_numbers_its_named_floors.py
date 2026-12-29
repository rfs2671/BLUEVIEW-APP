"""GROUND FLOOR and LEVEL 2 get a floor's number only where the titles of the whole set say it (lib.plan_floors_by_the_set):
any other set leaves them as printed. Made-up titles."""
import os
import random

import pytest

from lib.plan_floors_by_the_set import facts, numbered
from lib.plan_title_floors import floor_reason, floors_read, parse
from lib.plan_walls import floor_of

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

FILES = {"f1": {"name": "a.pdf"}}


def pages(titles, numbers=None):
    return [{"_id": f"p{i}", "file_id": "f1", "page_number": i, "sheet_number": numbers[i] if numbers else f"A-{100 + i}.00", "sheet_title": t}
            for i, t in enumerate(titles)]


def floors(titles, numbers=None):
    """{title as printed: the floors every step reads from it}, through the one function every step gets its pages from."""
    import server
    got = dict(server._glyph_track_pages(pages(titles, numbers), FILES, {"f1"}))["filed"]
    return {titles[p["page_number"]]: floors_read(p["sheet_title"]).numbers for p in got}


def test_ground_is_the_first_floor_of_a_set_that_goes_on_with_a_second():
    got = floors(["CELLAR FLOOR PLAN", "GROUND FLOOR PLAN", "PROPOSED GROUND FL. PLUMBING PLAN", "2ND FLOOR PLAN", "3RD-5TH FLOOR PLAN", "ROOF PLAN"])
    assert got["GROUND FLOOR PLAN"] == got["PROPOSED GROUND FL. PLUMBING PLAN"] == (1,)
    assert got["2ND FLOOR PLAN"] == (2,) and got["CELLAR FLOOR PLAN"] == got["ROOF PLAN"] == ()


def test_levels_are_the_floors_where_level_2_comes_right_after_the_ground_floor():
    got = floors(["CELLAR PLAN", "GROUND FLOOR PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 FLOOR PLAN", "LEVELS 7 & 9 PLAN", "LVL 08 FRAMING PLAN", "ROOF PLAN"])
    assert [got[t] for t in ("GROUND FLOOR PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 FLOOR PLAN", "LEVELS 7 & 9 PLAN", "LVL 08 FRAMING PLAN")] \
        == [(1,), (2,), (3, 4, 5, 6), (7, 9), (8,)]


def test_levels_are_the_floors_where_the_cellar_is_drawn_apart_from_level_1():
    got = floors(["CELLAR PLAN", "LEVEL 1 PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 PLAN", "ROOF PLAN"])
    assert [got[t] for t in ("LEVEL 1 PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 PLAN")] == [(1,), (2,), (3, 4, 5, 6)]


def test_levels_are_the_floors_where_level_1_is_said_to_be_at_the_street():
    got = floors(["LEVEL 1 - GROUND FLOOR PLAN", "LEVEL 1 FRAMING PLAN", "LEVEL 2 PLAN", "ROOF PLAN"])
    assert got["LEVEL 1 FRAMING PLAN"] == (1,) and got["LEVEL 2 PLAN"] == (2,)


@pytest.mark.parametrize("titles", [
    ["LEVEL 1 PLAN", "LEVEL 2 PLAN", "LEVEL 3 PLAN", "ROOF PLAN"],                       # the only numbering there is: LEVEL 1 may be the cellar
    ["LEVEL 1 - CELLAR PLAN", "LEVEL 2 PLAN", "LEVEL 3 PLAN"],
    ["CELLAR LEVEL 1 PLAN", "LEVEL 2 PLAN", "LEVEL 3 PLAN"],
    ["LEVEL 1 PLAN", "LEVEL 2 - GROUND FLOOR PLAN", "LEVEL 3 PLAN", "LEVEL 2 PLAN"],
    ["CELLAR PLAN", "LEVEL 1 PLAN", "MEZZANINE PLAN", "LEVEL 2 PLAN"],                    # LEVEL 2 may be the mezzanine or the floor over it
    ["CELLAR PLAN", "LEVEL 1 PLAN", "LEVEL 2 - MEZZANINE PLAN", "LEVEL 2 PLAN", "LEVEL 3 PLAN"],
    ["CELLAR PLAN", "BASEMENT PLAN", "LEVEL 1 PLAN", "LEVEL 2 PLAN"],                     # LEVEL 1 may be the basement
    ["GROUND FLOOR PLAN", "MEZZANINE PLAN", "LEVEL 2 PLAN"],
    ["GROUND FLOOR PLAN", "LEVEL 3 PLAN", "LEVEL 2 PLAN"][::-1],                          # LEVEL 2 is before the ground floor
])
def test_a_level_keeps_no_floor_where_nothing_shows_what_level_1_is(titles):
    got = floors(titles)
    assert got["LEVEL 2 PLAN"] == () and all(got[t] == () for t in titles if t.startswith("LEVEL"))
    assert floor_of("LEVEL 2 PLAN") is None and floor_of("LEVEL 2 FLOOR PLAN") is None and floor_of("5 FLOOR PLAN") == "FLOOR_5"
    assert "no title of the set shows which floor that is" in floor_reason("LEVEL 2 PLAN")


def test_a_cellar_on_another_drafters_sheet_shows_nothing_of_level_1():
    ts = ["CELLAR PLAN", "LEVEL 1 FRAMING PLAN", "LEVEL 2 PLAN"]
    assert floors(ts, ["A-100.00", "S-101.00", "S-102.00"])["LEVEL 2 PLAN"] == ()
    assert floors(ts, ["S-100.00", "S-101.00", "S-102.00"])["LEVEL 2 PLAN"] == (2,)
    assert floors(ts, [None, None, None])["LEVEL 2 PLAN"] == ()


def test_a_sheet_number_missing_over_the_ground_floor_may_be_the_first_floors():
    for up in ("LEVEL 2 PLAN", "2ND FLOOR PLAN"):
        ts = ["GROUND FLOOR PLAN", "GROUND FLOOR RCP", up]
        assert floors(ts, ["A-101.00", "A-102.00", "A-103.00"])["GROUND FLOOR PLAN"] == (1,)
        assert floors(ts, ["A-101.00", "A-102.00", "A-104.00"])["GROUND FLOOR PLAN"] == ()
        assert floors(ts, ["A1.01", "A1.02", "A1.03"])["GROUND FLOOR PLAN"] == (1,)


def test_a_mezzanine_moves_only_the_levels_no_title_reaches():
    ts = ["LEVEL 1 - 1ST FLOOR PLAN", "LEVEL 2 PLAN", "LEVEL 3 - 3RD FLOOR PLAN", "LEVEL 4 PLAN", "MEZZANINE PLAN"]
    assert floors(ts)["LEVEL 2 PLAN"] == (2,) and floors(ts)["LEVEL 4 PLAN"] == ()
    assert floors(ts[:4])["LEVEL 4 PLAN"] == (4,)
    assert floors(ts[:3] + ["LEVEL 14 PLAN"])["LEVEL 14 PLAN"] == ()                      # a 13th floor may be left out


def test_a_title_that_prints_both_settles_the_others():
    got = floors(["1ST FLOOR PLAN", "2ND FLOOR PLAN", "LEVEL 02 - SECOND FLOOR LIGHTING PLAN", "LEVEL 1 FRAMING PLAN"])
    assert got["LEVEL 1 FRAMING PLAN"] == (1,)
    assert floors(["GROUND FLOOR (1ST FLOOR) PLAN", "GROUND FLOOR POWER PLAN"])["GROUND FLOOR POWER PLAN"] == (1,)


@pytest.mark.parametrize("titles", [
    ["GROUND FLOOR PLAN", "1ST FLOOR PLAN", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "FIRST FLOOR PLAN", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "LEVEL 1 PLAN", "LEVEL 2 PLAN"],
    ["GROUND FLOOR PLAN", "1ST & 2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "MAIN FLOOR PLAN", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "GARDEN LEVEL PLAN", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "1ST FLOOR PLAN - EXCEPT 3RD", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "", "2ND FLOOR PLAN"],
    ["GROUND FLOOR PLAN", "ROOF PLAN"],
])
def test_ground_is_not_numbered_when_something_else_may_be_the_first_floor(titles):
    assert floors(titles)["GROUND FLOOR PLAN"] == ()


@pytest.mark.parametrize("titles", [
    ["1ST FLOOR PLAN", "2ND FLOOR PLAN", "LEVEL 2 PLAN"],                  # two numberings, and nothing says how they stand
    ["LEVEL 1 PLAN", "LEVEL 2 PLAN", "LEVEL 02 - FIRST FLOOR PLAN"],       # it says they differ
    ["LEVEL 02 - SECOND FLOOR PLAN", "LEVEL 03 - SECOND FLOOR PLAN", "LEVEL 2 PLAN"],
    ["GROUND FLOOR PLAN", "LEVEL 1 PLAN", "LEVEL 2 PLAN"],
    ["LEVEL 2 PLAN", "LEVEL P1 PLAN"],
])
def test_a_level_is_not_numbered_when_the_set_does_not_say_so(titles):
    assert floors(titles)["LEVEL 2 PLAN" if "LEVEL 2 PLAN" in titles else titles[-1]] == ()


def test_lower_and_every_other_name_stays_a_name():
    ts = ["CELLAR PLAN", "LOWER LEVEL PLAN", "GROUND FLOOR PLAN", "2ND FLOOR PLAN", "LOWER ROOF PLAN"]
    got = floors(ts)
    assert got["LOWER LEVEL PLAN"] == () and got["LOWER ROOF PLAN"] == () and got["GROUND FLOOR PLAN"] == (1,)
    now = {p["sheet_title"] for p in numbered([("filed", pages(ts))])[0][1]}
    assert "LOWER LEVEL PLAN" in now and floor_of("LOWER LEVEL PLAN") is None and floor_of("CELLAR PLAN") == "CELLAR"


def test_a_set_that_names_no_such_floor_is_the_same_pages():
    ps = pages(["CELLAR PLAN", "1ST FLOOR PLAN", "2ND FLOOR PLAN"])
    assert all(a is b for a, b in zip(ps, numbered([("filed", ps)])[0][1]))


WORDS = ["", "PROPOSED ", "PARTIAL ", "ENLARGED "]
KINDS = [" PLAN", " PLUMBING PLAN", " FRAMING PLAN", " LIGHTING PLAN", " RCP"]


def nth(n):
    return f"{n}{'TH' if 10 <= n % 100 <= 20 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


def a_building(rng):
    """(titles, their sheet numbers, {title: its floor counted from the street, None for no numbered floor, or that it is not shown}, how it is
    named, whether the set proves it) of a random building."""
    top = rng.randint(2, 14)
    how = rng.choice(["ground", "ground, one missing", "ground+1st", "level", "level, cellar apart", "level, tied", "level, 1 is the cellar",
                      "level, 1 is the cellar, and said", "level, half", "level, half, one said", "level from the cellar", "level+ground", "level+ground, one missing"])
    out = []                                                # (name, its true floor, its place up the building)

    def add(name, n, at, whole=None):
        for k in ([whole] if whole else rng.sample(KINDS, rng.randint(1, 3))):
            out.append(("" if whole else rng.choice(WORDS)) + name + k + "|" + str(n) + "|" + str(at))
    lv = lambda n: rng.choice([f"LEVEL {n}", f"LEVEL {n:02d}", f"LEVEL {n} FLOOR", f"LVL {n}"])
    for x in rng.sample(["ROOF", "BULKHEAD", "UPPER ROOF"], rng.randint(0, 3)):
        add(x, None, 90)
    if "cellar" not in how and rng.random() < 0.5 and how not in ("level", "level, half"):
        add("CELLAR", None, -1)
    if how.startswith("ground") and rng.random() < 0.3:
        add("LOWER LEVEL", None, -1)
    if how in ("ground", "ground, one missing"):
        add("GROUND FLOOR", 1, 1), [add(f"{nth(n)} FLOOR", n, n) for n in range(2, top + 1)]
    elif how == "ground+1st":                               # the 1st floor is over the ground floor: its number is not 1
        add("GROUND FLOOR", None, 0), [add(rng.choice([f"{nth(n)} FLOOR", f"FLOOR {n}"]), n, n) for n in range(1, top + 1)]
    elif how.startswith("level+ground"):
        add("GROUND FLOOR", 1, 1), [add(lv(n), n, n) for n in range(2, top + 1)]
    elif how in ("level", "level, cellar apart", "level, tied"):
        [add(lv(n), n, n) for n in range(1, top + 1)]
        if how == "level, cellar apart":
            add("CELLAR", None, 0)
        if how == "level, tied":
            add("LEVEL 1 - GROUND FLOOR PLAN", 1, 1, " (NORTH)")
    elif how.startswith("level, 1 is the cellar"):          # LEVEL 1 is the cellar, and nothing else numbers the floors
        [add(lv(n + 1), n or None, n) for n in range(0, top + 1)]
        if "said" in how:
            add(rng.choice(["LEVEL 1 - CELLAR", "CELLAR LEVEL 1", "LEVEL 1 (BASEMENT)"]), None, 0)
        elif rng.random() < 0.5:                            # another drafter's sheet names the cellar
            add("CELLAR", None, 200)
    elif how.startswith("level, half"):                     # a mezzanine has a level number of its own, or stands between two
        k, own = rng.randint(1, top), rng.random() < 0.5
        for n in range(1, top + 1):
            add(lv(n + (own and n > k)), n, n)
        add(rng.choice(["MEZZANINE", "INTERMEDIATE LEVEL"]) if not own or rng.random() < 0.5 else f"LEVEL {k + 1} - MEZZANINE", None, k + 0.5)
        if "said" in how:
            add(f"LEVEL {k} - {nth(k)} FLOOR", k, k, " PLAN")
        if rng.random() < 0.5:
            add("CELLAR", None, 0)
    else:                                                   # LEVEL 1 is the cellar: the other trades name the floors
        [add(f"LEVEL {n + 1}", n or None, n) for n in range(0, top + 1)]
        [add(f"{nth(n)} FLOOR", n, n) for n in range(1, top + 1)]
        if rng.random() < 0.5:
            add(f"LEVEL {top + 1} - {nth(top)} FLOOR", None, top, " PLAN")
    rows = sorted({t: (float(at), t, None if n == "None" else int(n)) for t, n, at in (x.rsplit("|", 2) for x in out)}.values())
    nos, no = [], 100
    for i, (at, _t, _n) in enumerate(rows):
        no += 1 + (how.endswith("one missing") and i > 0 and rows[i - 1][0] == 1 and at == 2)
        nos.append(f"S-{no}.00" if at == 200 else f"A-{no}.00")
    k = list(range(len(rows)))
    rng.shuffle(k)
    proven = how in ("ground", "level+ground", "level, cellar apart", "level, tied")
    return [rows[i][1] for i in k], [nos[i] for i in k], {t: n for _at, t, n in rows}, how, proven


def test_no_building_gets_a_wrong_floor():
    rng, placed, seen = random.Random(29), 0, set()
    for _ in range(4000):
        ts, nos, true, how, proven = a_building(rng)
        seen.add(how)
        for p in numbered([("filed", pages(ts, nos))])[0][1]:
            t = ts[p["page_number"]]
            if p["sheet_title"] == t:
                continue
            placed += 1
            assert floors_read(p["sheet_title"]).numbers == (true[t],), (how, t, p["sheet_title"])
            got = parse(p["sheet_title"])
            assert got["status"] != "named" or got["tokens"] == [f"FLOOR_{true[t]}"], (t, p["sheet_title"])
        if proven:
            assert facts(pages(ts, nos))["levels" if how.startswith("level") else "ground"], (how, ts)
    assert placed > 5000 and len(seen) == 13


def test_the_order_of_the_sheets_changes_nothing():
    rng = random.Random(3)
    for _ in range(200):
        ts, nos, _true, _how, _p = a_building(rng)
        ps = pages(ts, nos)
        a = facts(ps)
        rng.shuffle(ps)
        assert facts(ps) == a


def test_junk_never_raises():
    rng = random.Random(5)
    bits = ["LEVEL", "GROUND", "2ND", "FLOOR", "L2", "1", "-", "(", ")", "&", "PLAN", "P1", "TO", "LVL.", "\u2013", "ROOF", "99", "\n"]
    for _ in range(3000):
        ts = [" ".join(rng.choices(bits, k=rng.randint(0, 6))) for _ in range(3)]
        for p in numbered([("filed", pages(ts))])[0][1]:
            assert p["sheet_title"] == ts[p["page_number"]] or floors_read(p["sheet_title"]).numbers
