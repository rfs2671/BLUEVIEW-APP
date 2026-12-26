"""A number once given stays: a later answer, an answer taken back, or a new reading never gives a hole's number to another hole."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_sleeve_store as S  # noqa: E402
from tests import test_sleeve_drawing_routes as R  # noqa: E402

fresh = R.fresh


def _of(r):
    assert r.status_code == 200, r.text[:300]
    return {(s["service"], s["riser"], s["x"], s["y"]): s["no"] for s in r.json()["sleeves"]}


def test_an_answer_adds_a_number_and_moves_none():
    db = R.db_with(R.held())
    one, = R.ask(db, "admin", ("GET", "/2", None))
    first, q = _of(one), next(q for q in one.json()["questions"] if q["id"].startswith("ends:"))
    a, b = (c["id"] for c in q["choices"][:2])
    values = ([a], None, [b], [a, b], "none", [a])
    got = R.ask(db, "admin", *[c for v in values for c in (("PUT", "/2/answer", {"id": q["id"], "value": v}), ("GET", "/2", None))])
    given = dict(first)
    for value, put, r in zip(values, got[::2], got[1::2]):
        now = _of(r)
        assert put.status_code == 200 and len(set(now.values())) == len(now) and set(first.items()) <= set(now.items())
        for hole, n in now.items():
            assert given.setdefault(hole, n) == n, (value, hole, n, given)
        assert len(set(given.values())) == len(given), given             # no number has stood for two holes
    assert sorted(given.values()) == list(range(1, len(first) + 3))


def test_a_new_reading_keeps_the_numbers():
    import asyncio
    from unittest.mock import patch
    db = R.db_with(R.held())
    first = _of(R.ask(db, "admin", ("GET", "/2", None))[0])
    rows = [dict(d) for d in db[S.COLLECTION].docs if d["record_type"] in (S.R_INPUT, S.R_UNDER, S.R_BESIDE)]
    again = [{k: v for k, v in d.items() if k not in ("_id", "run", "created_at", "project_id")} for d in rows]
    with patch.object(R.server, "db", db):
        asyncio.run(R.server._write_sleeve_drawing(rows[0]["project_id"], again, None))
    R.server._SLEEVE_FLOORS.clear()
    assert [d["record_type"] for d in db[S.COLLECTION].docs].count(S.R_NUMBERS) == 1
    assert _of(R.ask(db, "admin", ("GET", "/2", None))[0]) == first


def test_any_coming_and_going():
    from lib import plan_sleeve_numbers as N
    for seed in range(200):
        rnd = random.Random(seed)
        prefix = rnd.choice(["", "D-", "F-"])
        world = [{"id": f"h{i}", "at_pt": [rnd.random() * 900, rnd.random() * 900]} for i in range(14)]
        given, once, last = [], {}, 0
        for _step in range(8):
            here = [dict(w, id=w["id"] + rnd.choice(["", "", "x"])) for w in world if rnd.random() < 0.6]       # (another name for the same place)
            rows = N.keep(here, {N.KEY: N.by_floor(given)}, "2", 1.0, prefix)
            doc = {"floor": {"key": "2"}, "ducts" if prefix else "sleeves": rows}
            for r in rows:
                assert once.setdefault(r["id"][:3].rstrip("x"), r["no"]) == r["no"], (seed, r, once)
            nos = [N._n(r["no"]) for r in rows]
            assert nos == sorted(set(nos)) and len(set(once.values())) == len(once)
            assert all(n <= last + len(rows) for n in nos)
            last = max(nos + [last])
            given += N.given_by([doc], given)


def test_a_sheet_number_has_no_underscore():
    from lib import plan_sleeve_sheet as H
    assert H.number_of({"key": "elevator_bulkhead"}) == "SL-ELEVATOR BULKHEAD" and H.number_of({"key": "3"}) == "SL-03"
