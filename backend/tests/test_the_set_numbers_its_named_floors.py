"""GROUND FLOOR and LEVEL 2 get a floor's number only where the titles of the whole set say it (lib.plan_floors_by_the_set):
any other set leaves them as printed. Made-up titles."""
import os
import random

import pytest

from lib.plan_floors_by_the_set import facts, numbered
from lib.plan_title_floors import floors_read, parse
from lib.plan_walls import floor_of

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

FILES = {"f1": {"name": "a.pdf"}}


def pages(titles):
    return [{"_id": f"p{i}", "file_id": "f1", "page_number": i, "sheet_number": f"A-{100 + i}.00", "sheet_title": t} for i, t in enumerate(titles)]


def floors(titles):
    """{title as printed: the floors every step reads from it}, through the one function every step gets its pages from."""
    import server
    got = dict(server._glyph_track_pages(pages(titles), FILES, {"f1"}))["filed"]
    return {titles[p["page_number"]]: floors_read(p["sheet_title"]).numbers for p in got}


def test_ground_is_the_first_floor_of_a_set_that_goes_on_with_a_second():
    got = floors(["CELLAR FLOOR PLAN", "GROUND FLOOR PLAN", "PROPOSED GROUND FL. PLUMBING PLAN", "2ND FLOOR PLAN", "3RD-5TH FLOOR PLAN", "ROOF PLAN"])
    assert got["GROUND FLOOR PLAN"] == got["PROPOSED GROUND FL. PLUMBING PLAN"] == (1,)
    assert got["2ND FLOOR PLAN"] == (2,) and got["CELLAR FLOOR PLAN"] == got["ROOF PLAN"] == ()


def test_levels_are_the_floors_of_a_set_with_no_other_numbering():
    got = floors(["CELLAR PLAN", "GROUND FLOOR PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 FLOOR PLAN", "LEVELS 7 & 9 PLAN", "LVL 08 FRAMING PLAN", "ROOF PLAN"])
    assert [got[t] for t in ("GROUND FLOOR PLAN", "LEVEL 2 PLAN", "LEVELS 3-6 FLOOR PLAN", "LEVELS 7 & 9 PLAN", "LVL 08 FRAMING PLAN")] \
        == [(1,), (2,), (3, 4, 5, 6), (7, 9), (8,)]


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
    """(titles, {title: its floor counted from the street, or None for one that is no numbered floor}) of a random building."""
    top, how, true = rng.randint(2, 14), rng.choice(["ground", "ground+1st", "level", "level from the cellar", "level+ground"]), {}

    def add(name, n):
        for k in rng.sample(KINDS, rng.randint(1, 3)):
            true[rng.choice(WORDS) + name + k] = n
    for x in rng.sample(["CELLAR", "ROOF", "LOWER LEVEL", "BULKHEAD", "UPPER ROOF"], rng.randint(0, 4)):
        add(x, None)
    if how == "ground":
        add("GROUND FLOOR", 1), [add(f"{nth(n)} FLOOR", n) for n in range(2, top + 1)]
    elif how == "ground+1st":                               # the 1st floor is over the ground floor: its number is not 1
        add("GROUND FLOOR", None), [add(rng.choice([f"{nth(n)} FLOOR", f"FLOOR {n}"]), n) for n in range(1, top + 1)]
    elif how == "level":
        [add(rng.choice([f"LEVEL {n}", f"LEVEL {n:02d}", f"LEVEL {n} FLOOR"]), n) for n in range(1, top + 1)]
    elif how == "level+ground":
        add("GROUND FLOOR", 1), [add(rng.choice([f"LEVEL {n}", f"LVL {n}"]), n) for n in range(2, top + 1)]
    else:                                                   # LEVEL 1 is the cellar: the other trades name the floors
        [add(f"LEVEL {n + 1}", None) for n in range(0, top + 1)]
        [add(f"{nth(n)} FLOOR", n) for n in range(1, top + 1)]
        if rng.random() < 0.5:
            true[f"LEVEL {top + 1} - {nth(top)} FLOOR PLAN"] = None
    ts = list(true)
    rng.shuffle(ts)
    return ts, true, how


def test_no_building_gets_a_wrong_floor():
    rng, placed = random.Random(29), 0
    for _ in range(1500):
        ts, true, how = a_building(rng)
        for p in numbered([("filed", pages(ts))])[0][1]:
            t = ts[p["page_number"]]
            if p["sheet_title"] == t:
                continue
            placed += 1
            assert floors_read(p["sheet_title"]).numbers == (true[t],), (how, t, p["sheet_title"])
            got = parse(p["sheet_title"])
            assert got["status"] != "named" or got["tokens"] == [f"FLOOR_{true[t]}"], (t, p["sheet_title"])
        if how in ("ground", "level", "level+ground"):
            assert facts(ts)["ground" if how == "ground" else "level"], ts
    assert placed > 5000


def test_the_order_of_the_sheets_changes_nothing():
    rng = random.Random(3)
    for _ in range(200):
        ts, _true, _how = a_building(rng)
        a = facts(ts)
        rng.shuffle(ts)
        assert facts(ts) == a


def test_junk_never_raises():
    rng = random.Random(5)
    bits = ["LEVEL", "GROUND", "2ND", "FLOOR", "L2", "1", "-", "(", ")", "&", "PLAN", "P1", "TO", "LVL.", "\u2013", "ROOF", "99", "\n"]
    for _ in range(3000):
        ts = [" ".join(rng.choices(bits, k=rng.randint(0, 6))) for _ in range(3)]
        for p in numbered([("filed", pages(ts))])[0][1]:
            assert p["sheet_title"] == ts[p["page_number"]] or floors_read(p["sheet_title"]).numbers
