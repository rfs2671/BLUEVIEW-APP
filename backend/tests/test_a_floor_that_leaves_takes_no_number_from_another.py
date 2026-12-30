"""A hole keeps the number its own floor gave it, whatever other floor leaves the set. What a gone floor's sheets number is only kept from NEW holes. Only two old
floors the set shows to be one take a number from each other: the one both gave to different holes. Made-up buildings."""
from __future__ import annotations

import logging
import random
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]

import test_sleeve_drawing_routes as R  # noqa: E402
from lib import plan_sleeve_numbers as NO, plan_sleeve_store as S  # noqa: E402

GONE = ["mezzanine", "penthouse", "attic", "elevator_bulkhead", "level_5", "level_2", "ground", "roof", "cellar", "9"]


@pytest.fixture(autouse=True)
def fresh():
    R.server._SLEEVE_FLOORS.clear()
    logging.disable(logging.CRITICAL)
    yield
    logging.disable(logging.NOTSET)


def numbered(given, floors, floor, holes, names=None, settled=True):
    """{hole: its number} on one floor. `holes`: {name: (x, y)}, one point to the inch."""
    answers = {NO.KEY: NO.by_floor(given, names and {"printed": names})}
    if settled:
        NO.settle(answers, floors)
    rows = [{"id": f"{floor}:{h}", "at_pt": list(at), "hole": h} for h, at in sorted(holes.items(), key=lambda x: x[1])]
    rows = NO.keep(rows, answers, floor, 1.0)
    return rows, remembered({floor: rows}, given, names)


def remembered(floors, given, names):
    return NO.given_by([{"floor": {"key": f}, "sleeves": rows} for f, rows in floors.items()], given, names and {"printed": names})


@pytest.mark.parametrize("gone", GONE)
def test_a_floor_keeps_its_numbers_when_another_leaves_the_set(gone):
    holes = {f"h{i}": (100.0 * i, 50.0) for i in (1, 2, 3)}
    given = [{"floor": f, "id": f"{f}:h{i}", "no": i, "at": [100.0 * i, y]} for f, y in (("2", 50.0), (gone, 900.0)) for i in (1, 2, 3)]
    rows, new = numbered(given, ["1", "2", "3"], "2", holes)
    assert {r["hole"]: r["no"] for r in rows} == {"h1": 1, "h2": 2, "h3": 3} and new == []


def test_over_http_a_gone_floor_takes_no_number_and_a_new_hole_gets_none_of_its():
    """The numbers as they were stored before: no word of what the sheets print."""
    db = R.db_with(R.held())
    of = lambda j: {(s["service"], s["riser"], s["x"]): s["no"] for s in j["sleeves"]}                   # noqa: E731
    first = R.ask(db, "admin", ("GET", "/2", None))[0].json()
    ledger = next(d for d in db[S.COLLECTION].docs if d["record_type"] == S.R_NUMBERS)
    ledger["given"] += [{"floor": f, "id": f"{f}{i}", "no": i, "at": [5.0, 5.0 * i]} for f in ("penthouse", "level_5") for i in range(1, 7)]
    R.server._SLEEVE_FLOORS.clear()
    again, put, more = R.ask(db, "admin", ("GET", "/2", None), ("PUT", "/2/answer", {"id": "ends:2", "value": "all"}), ("GET", "/2", None))
    assert put.status_code == 200 and sorted(of(first).values()) == [1, 2] and of(again.json()) == of(first)
    now = of(more.json())
    assert {k: now[k] for k in of(first)} == of(first) and sorted(now.values()) == [1, 2, 7, 8]


def test_two_floors_shown_to_be_one_retire_the_number_both_gave_and_the_new_ones_stay():
    given = [{"floor": f, "id": f"{f}:{h}", "no": n, "at": list(at)} for f, h, n, at in (
        ("level_2", "a", 1, (0.0, 0.0)), ("level_2", "b", 2, (50.0, 0.0)), ("2", "c", 1, (90.0, 0.0)), ("2", "b", 2, (50.0, 0.0)))]
    holes, names = {"a": (0.0, 0.0), "b": (50.0, 0.0), "c": (90.0, 0.0)}, {"2": ["2", "level_2"]}
    rows, new = numbered(given, ["2"], "2", holes, names)
    got = {r["hole"]: r["no"] for r in rows}
    assert got["b"] == 2 and sorted((got["a"], got["c"])) == [3, 4]
    rows, _new = numbered(given + new, ["2"], "2", {**holes, "d": (-40.0, 0.0)}, names)                  # a hole that comes before them all
    assert {r["hole"]: r["no"] for r in rows} == {**got, "d": 5}


#: how one floor of a building is called, by its place in it: (its key, what its sheets print)
def called(n, style):
    return {"number": (str(n), [str(n)]), "level": (f"level_{n}", [f"level_{n}"]), "level shown": (str(n), [f"level_{n}"]),
            "ground": ("ground", ["ground"]), "ground shown": ("1", ["ground"])}[style] if isinstance(n, int) else (n, [n])


def shown_to_be(old, new):
    """Whether the set shows that the floor is the one it was: its sheets print a name they printed, or it has its key (a 1st floor is not today's GROUND)."""
    return bool(set(old[1]) & set(new[1])) or (old[0] == new[0] and new[1] != ["ground"])


@pytest.mark.parametrize("seed", range(150))
def test_made_up_buildings_whose_floors_come_go_and_are_renamed(seed):
    """At every reading: a hole that is still there keeps its number while its floor is the one it was; no number is on two holes of a floor; and a hole gets
    only its own number of before or one that nobody had."""
    rng = random.Random(seed)
    spot = lambda h: (40.0 * h, 30.0 * (h * 7 % 5))                                                     # noqa: E731
    places = [1, 2, 3, "mezzanine", "penthouse", "attic", "cellar", "roof"]
    here = {p: {"style": "number", "holes": set(rng.sample(range(12), rng.randint(1, 5)))} for p in rng.sample(places, rng.randint(2, 5))}
    given, last, had = [], {}, {}                             # `had`: {place: {number: the holes that ever had it}}
    before_the_change = rng.randint(0, 3)                     # readings stored with no word of what the sheets print, each key numbered from 1
    for step in range(9):
        old = step < before_the_change
        for p in list(here):
            f = here[p]
            f["holes"] ^= {h for h in range(12) if rng.random() < 0.1}
            if isinstance(p, int) and rng.random() < 0.35:
                f["style"] = rng.choice(["number", "level"] + ([] if old else ["level shown"]) + (["ground"] if p == 1 else []) + (["ground shown"] if p == 1 and not old else []))
            if len(here) > 1 and rng.random() < 0.15:
                del here[p]
        for p in places:
            if p not in here and rng.random() < 0.15:
                here[p] = {"style": rng.choice(["number", "level"]) if isinstance(p, int) else "number", "holes": set(rng.sample(range(12), 3))}
        call = {p: called(p, f["style"]) for p, f in here.items()}
        names = None if old else {k: pr for k, pr in call.values()}
        docs = {}
        for p, f in here.items():
            rows, _new = numbered(given, [k for k, _p in call.values()], call[p][0], {h: tuple(v + rng.uniform(-.4, .4) for v in spot(h)) for h in f["holes"]}, names, settled=not old)
            docs[call[p][0]] = rows
            got, ever = {r["hole"]: r["no"] for r in rows}, had.setdefault(p, {})
            assert len(set(got.values())) == len(got), "one number on two holes"
            if p in last and shown_to_be(last[p][0], call[p]):
                for h in set(got) & set(last[p][1]):
                    n = last[p][1][h]
                    both = {(g["floor"], tuple(round(v / 20) for v in g["at"])) for g in given if g["no"] == n and shown_to_be((g["floor"], g.get("floor_printed") or [g["floor"]]), call[p])}
                    # (two names shown to be one floor, and this number on two holes by them)
                    assert got[h] == n or any(a[0] != b[0] and a[1] != b[1] for a in both for b in both), f"{p}: hole {h} was {n} and is {got[h]}"
            for h, n in got.items():
                if not old:
                    assert h in ever.get(n, {h}), f"{p}: number {n} went to another hole"
                ever.setdefault(n, set()).add(h)
            last[p] = (call[p], got)
        given += remembered(docs, given, names)
        assert remembered(docs, given, names) == [], "the same reading is remembered twice"
