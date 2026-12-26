"""An answer holds for the places the person had on the screen. A later reading that adds or moves one leaves that one open: it is asked about, and never
drawn as confirmed by a person. Made-up building."""
import copy
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_sleeve_store as S  # noqa: E402
from tests import test_sleeve_drawing_routes as R  # noqa: E402
from tests import test_sleeve_fixture_outlets as O  # noqa: E402

fresh = R.fresh
M = R.M
ONE, TWO, NEW = (120, 130, "sanitary", {}), (180, 130, "vent", {}), (240, 60, "sanitary", {})


def reading(*ends, rows=None, fixtures=None):
    """What a reading keeps, as it comes back from the store."""
    return S.unpack(S.pack({"fixtures": fixtures, "plumbing": rows or R.ROWS[:-1] + ([M.ends("2", *ends)] if ends else []), "structure": [m for f in "123" for m in M.columns(f)], "scales": {f"A{f}": M.PPI for f in "123"},
                     "titles": {}, "grids": {f"S{f}": M.GRID for f in "123"}, "shifts": [], "rules": [], "proofs": {}, "page_sizes": {}}))


def floor(held, person):
    return next(d for d in S.floors(copy.deepcopy(held), person) if d["floor"]["key"] == "2")


def ends_of(doc):
    return [q for q in doc["questions"] if q["id"].startswith("ends:")]


def by_a_person(doc):
    return sorted((round(s["at_pt"][0] / M.PPI), round(s["at_pt"][1] / M.PPI)) for s in doc["sleeves"] if "a person said" in str(s))


def say(person, doc, value, q=None, at="t1"):
    q = q or ends_of(doc)[0]
    return S.with_answer(person, q, q["id"], value, "Pat", at, "2")


@pytest.mark.parametrize("value, drawn", [("all", 2), ("none", 0)])
def test_a_pipe_end_that_comes_later_is_asked_about(value, drawn):
    person = say({}, floor(reading(ONE, TWO), {}), value)
    same = floor(reading(ONE, TWO), person)
    assert len(by_a_person(same)) == drawn and not ends_of(same)
    later = floor(reading(ONE, TWO, NEW), person)
    q, = ends_of(later)
    assert len(by_a_person(later)) == drawn and len(q["choices"]) == 1 and "An answer was given before" in q["why"]
    both = say(person, later, "all", q, "t2")
    assert {a["id"]: a["value"] for a in both["answers"]} == {"ends:2": value, q["id"]: "all"}         # the first answer stands as it was said
    done = floor(reading(ONE, TWO, NEW), both)
    assert len(by_a_person(done)) == drawn + 1 and not ends_of(done)


def test_a_pipe_end_that_moved_is_open_and_the_drawings_own_error_is_no_move():
    person = say({}, floor(reading(ONE, TWO), {}), "all")
    near = floor(reading((120.3, 130.2, "sanitary", {}), TWO), person)
    assert len(by_a_person(near)) == 2 and not ends_of(near)
    moved = floor(reading((128, 130, "sanitary", {}), TWO), person)
    assert len(by_a_person(moved)) == 1 and len(ends_of(moved)[0]["choices"]) == 1
    other = floor(reading((120, 130, "gas", {}), TWO), person)                                          # another pipe at the place of the first
    assert len(by_a_person(other)) == 1 and len(ends_of(other)[0]["choices"]) == 1


def test_an_answer_kept_without_its_places_is_asked_again():
    person = {"answers": [{"id": "ends:2", "value": "all", "by": "Pat", "at": "t", "floor": "2", "text": "Which?"}]}
    d = floor(reading(ONE, TWO), person)
    assert not by_a_person(d) and len(ends_of(d)[0]["choices"]) == 2 and [a["by"] for a in S.floor_payload(d, person)["answered"]] == ["Pat"]


def test_any_answers_over_any_readings():
    """Whatever comes, goes and is answered: a hole by a person's word stands only where a person said yes, and every other end is asked about or was said no to."""
    for seed in range(12):
        rnd = random.Random(seed)
        world = [(100 + 25 * i, 60 + 40 * (i % 3), rnd.choice(["sanitary", "vent"]), {}) for i in range(8)]
        person, truth = {}, {}
        for step in range(5):
            here = [w for w in world if rnd.random() < 0.6] or world[:1]
            held = reading(*here)
            d = floor(held, person)
            key = lambda p: (round(p[0] / M.PPI), round(p[1] / M.PPI))                                  # noqa: E731
            asked = {key(c["at_pt"]) for q in ends_of(d) for c in q["choices"]}
            assert set(by_a_person(d)) == {w[:2] for w in here if truth.get(w[:2]) is True} and asked == {w[:2] for w in here if w[:2] not in truth}
            if asked and rnd.random() < 0.8:
                q, = ends_of(d)
                picked = [c["id"] for c in q["choices"] if rnd.random() < 0.5]
                truth.update({key(c["at_pt"]): c["id"] in picked for c in q["choices"]})
                person = say(person, d, picked or "none", q, f"t{step}")


def plan(*tanks, drains=()):
    p = O.Plan()
    p.room(200, 100).box(0, 0, 60, 90)
    for x, y in tanks:
        p.toilet(x, y, tank=False)
    for x, y in drains:
        p.room(x, y).box(-5, -5, 5, 5)
        p.oval(0, 0, 4, 4)
    return p


def outlets(p, person, sheet):
    return next(d for d in S.floors(reading(rows=O.pipes(), fixtures=O.held({sheet: p})), person) if d["floor"]["key"] == "2")


@pytest.mark.parametrize("sheet, first, more, base", [("A2", dict(tanks=[(0, 25)]), dict(tanks=[(0, 25), (0, 65)]), "hung:2"),
                                                      ("P-102", dict(tanks=[], drains=[(420, 120)]), dict(tanks=[], drains=[(420, 120), (300, 200)]), "fd_mark")])
def test_the_same_holds_for_toilets_without_a_tank_and_for_marks_of_floor_drains(sheet, first, more, base):
    of = lambda k: plan(*k["tanks"], drains=k.get("drains", ()))                                        # noqa: E731
    mine = lambda d: [q for q in d["questions"] if q["id"].split(":")[0] == base.split(":")[0]]         # noqa: E731
    d = outlets(of(first), {}, sheet)
    q, = mine(d)
    assert q["id"] == base
    for value, holes in (("no", 1), ("yes", 0)) if base == "hung:2" else (("yes", 1), ("no", 0)):
        person = S.with_answer({}, q, q["id"], value, "Pat", "t", "2")
        assert not mine(outlets(of(first), person, sheet)) and len(outlets(of(first), person, sheet)["outlets"]) == holes
        later = outlets(of(more), person, sheet)
        q2, = mine(later)
        assert len(later["outlets"]) == holes and q2["id"] != base and len(q2["places"]) == 1
        assert not mine(outlets(of(more), S.with_answer(person, q2, q2["id"], value, "Pat", "t2", "2"), sheet))
    unsure = S.with_answer({}, q, q["id"], "not_sure", "Pat", "t", "2")
    ids = lambda d: [x["id"] for x in S.floor_payload(d, unsure)["questions"]]                          # noqa: E731
    assert base not in ids(outlets(of(first), unsure, sheet))                                           # looked at, left open: not put again
    assert [i for i in ids(outlets(of(more), unsure, sheet)) if i.startswith(base)] == [base + ":2"]    # but the new one is


def test_an_answer_from_a_screen_older_than_the_reading_is_not_taken_for_todays_places():
    db = R.db_with(R.held())
    q, = [q for q in R.ask(db, "admin", ("GET", "/2", None))[0].json()["questions"] if q["kind"] == "ends"]
    newer = R.held("r2", at=datetime(2026, 12, 25, 12, tzinfo=timezone.utc))
    newer["data"] = S.pack(reading(ONE, TWO, NEW))
    db[S.COLLECTION].docs.append(newer)
    late, again = R.ask(db, "admin", ("PUT", "/2/answer", {"id": q["id"], "value": "all", "shown": q["shown"]}), ("GET", "/2", None))
    assert late.status_code == 409 and "Look again" in late.json()["detail"]
    now, = [q for q in again.json()["questions"] if q["kind"] == "ends"]
    assert len(now["choices"]) == 3 and not again.json()["answered"]
    put, after = R.ask(db, "admin", ("PUT", "/2/answer", {"id": now["id"], "value": "all", "shown": now["shown"]}), ("GET", "/2", None))
    assert put.status_code == 200 and not [q for q in after.json()["questions"] if q["kind"] == "ends"]
