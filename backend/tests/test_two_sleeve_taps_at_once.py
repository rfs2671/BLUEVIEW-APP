"""TWO TAPS ON THE SLEEVE DRAWING WITHIN A SECOND, through the real routes. A person who taps twice, changes his mind, or answers the next question before
the first is saved is never told that somebody else changed it; a real change by somebody else, or a new reading, still is. Made-up building.
Run alone: python -m pytest tests/test_two_sleeve_taps_at_once.py"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_sleeve_drawing_routes as R  # noqa: E402
from test_sleeve_drawing_routes import S, fresh, held, server  # noqa: E402,F401  (`fresh` clears what is kept between two tests)

import httpx  # noqa: E402



def at_once(db, *calls):
    """[response] of requests that are all on their way at the same time: [(who, method, path, body)]. Every look at the answers gives way, as a real database does."""
    col, one = db[S.ANSWERS], db[S.ANSWERS].find_one

    async def slow(*a, **k):
        got = await one(*a, **k)
        await asyncio.sleep(0.02)
        return got

    async def go():
        with patch.object(server, "db", db), patch.object(server, "_SLEEVE_ONE_AT_A_TIME", asyncio.Lock()):
            server.auth_rate_limiter._hits.clear()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                heads = {}
                for who in {w for w, *_ in calls}:
                    r = await c.post("/api/auth/login", json={"email": f"{who}@x.test", "password": "pw-made-up-1"})
                    heads[who] = {"Authorization": f"Bearer {r.json()['token']}"}
                await c.get(R.BASE + "/2", headers=heads[calls[0][0]])          # the floor is on the screen
                col.find_one = slow
                return await asyncio.gather(*(c.request(m, R.BASE + p, json=b, headers=heads[w]) for w, m, p, b in calls))
    try:
        return asyncio.run(go())
    finally:
        col.find_one = one


def question(db):
    return next(q for q in R.ask(db, "admin", ("GET", "/2", None))[0].json()["questions"] if q["id"] == "ends:2")


def body(q, value):
    return {"id": q["id"], "value": value, "shown": q["shown"]}


def kept(db):
    return {a["id"]: a["value"] for a in db[S.ANSWERS].docs[0]["answers"]}


def test_the_same_tap_twice_is_saved_once_and_never_refused():
    db = R.db_with(held())
    tap = ("admin", "PUT", "/2/answer", body(question(db), "all"))
    got = at_once(db, tap, tap, tap)
    assert [r.status_code for r in got] == [200, 200, 200], [r.text for r in got]
    assert kept(db) == {"ends:2": "all"} and len(db[S.ANSWERS].docs[0]["history"]) == 1
    late, = R.ask(db, "admin", tap[1:])                         # and once more, after the first one is in
    assert late.status_code == 200 and len(db[S.ANSWERS].docs[0]["history"]) == 1


def test_picked_numbers_sent_twice_are_the_same_answer():
    db = R.db_with(held())
    q = question(db)
    one, two = R.ask(db, "admin", ("PUT", "/2/answer", body(q, [q["choices"][0]["id"]])), ("PUT", "/2/answer", body(q, [q["choices"][0]["id"]])))
    assert one.status_code == two.status_code == 200 and len(db[S.ANSWERS].docs[0]["history"]) == 1


def test_another_answer_from_the_same_screen_is_a_changed_mind():
    db = R.db_with(held())
    q = question(db)
    one, two = R.ask(db, "admin", ("PUT", "/2/answer", body(q, "all")), ("PUT", "/2/answer", body(q, "none")))
    assert (one.status_code, two.status_code) == (200, 200), two.text
    assert kept(db) == {"ends:2": "none"} and [h["value"] for h in db[S.ANSWERS].docs[0]["history"]] == ["all", "none"]


@pytest.mark.parametrize("second", ["admin", "pm"])
def test_two_different_things_at_once_are_both_kept(second):
    """The hole size and an answer, by one person or by two: neither has anything to do with the other."""
    db = R.db_with(held())
    q = question(db)
    got = at_once(db, ("admin", "PUT", "/2/answer", body(q, "all")), (second, "PUT", "/rule", {"add_in": 2}))
    assert [r.status_code for r in got] == [200, 200], [r.text for r in got]
    doc, = db[S.ANSWERS].docs
    assert kept(db) == {"ends:2": "all"} and doc["rule"]["add_in"] == 2 and len(doc["history"]) == 2


def test_another_person_who_was_first_is_named_and_not_written_over():
    db = R.db_with(held())
    q = question(db)
    a, b = at_once(db, ("admin", "PUT", "/2/answer", body(q, "all")), ("pm", "PUT", "/2/answer", body(q, "none")))
    assert sorted((a.status_code, b.status_code)) == [200, 409]
    first, said = (("admin person", b) if a.status_code == 200 else ("pm person", a))
    assert first in said.json()["detail"] and len(db[S.ANSWERS].docs[0]["history"]) == 1
    late, = R.ask(db, "pm" if first == "admin person" else "admin", ("PUT", "/2/answer", body(q, "none")))
    assert late.status_code == 409 and first in late.json()["detail"]


def test_two_people_who_pick_another_hole_size_at_once_are_told():
    db = R.db_with(held())
    got = at_once(db, ("admin", "PUT", "/rule", {"add_in": 2}), ("pm", "PUT", "/rule", {"add_in": 3}))
    assert sorted(r.status_code for r in got) == [200, 409]
    db = R.db_with(held())
    got = at_once(db, *[("admin", "PUT", "/rule", {"add_in": 2})] * 2)
    assert [r.status_code for r in got] == [200, 200]


def test_a_question_that_a_new_reading_changed_is_still_refused():
    db = R.db_with(held())
    q = question(db)
    r, = R.ask(db, "admin", ("PUT", "/2/answer", dict(body(q, "all"), shown="000000000000")))
    assert r.status_code == 409 and not db[S.ANSWERS].docs
