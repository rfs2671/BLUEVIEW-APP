"""THE PROBLEMS LIST LEARNS FROM THE ANSWERS (lib/plan_clash_learn.py), over HTTP through the real app with only the database replaced, on made-up columns with pipes
beside them. What people always said is fine is asked later and together: never dropped, never another company's word, never of a line for the engineer.
Run alone: python -m pytest tests/test_what_people_always_say_is_fine.py"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
for k, v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"), ("JWT_SECRET", "smoke_test_secret"), ("APP_BASE_URL", "https://app.levelog.com")):
    os.environ.setdefault(k, v)

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import clash_answers_case as X  # noqa: E402
import server  # noqa: E402
import test_clash_concrete_rules as B  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_clash as C, plan_clash_answers as A, plan_clash_learn as L, plan_clash_list as PL, rate_limits  # noqa: E402

P = 1.125                                       # points an inch of the made-up plans
J1, J2, J3, OTHER = (ObjectId() for _ in range(4))
JOBS = {J1: "co-a", J2: "co-a", J3: "co-a", OTHER: "co-b"}
FINE, REAL, ASK = "not_a_problem", "real_problem", "ask_engineer"


def building(beside=9, inside=1, shift=0.0):
    """`beside` columns with a pipe 2.5 in off their face, `inside` with one in the middle, as the check itself finds them."""
    cols, pipes = [], []
    for n in range(beside + inside):
        x, y = 100 + 150 * (n % 5), 100 + 150 * (n // 5) + shift
        cols.append(B.struct("column", B.box(x, y, 20, 20)))
        pipes.append(B.stack(x + 10, y + 20 + 2.5 * P if n < beside else y + 10, r=1.0 * P, tag=f"S-{n + 1}"))
    return B.run(cols, pipes, [])


def store(db, job, res):
    now = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    keep = [r for r in db[C.COLLECTION].docs if r["project_id"] != str(job)]
    db[C.COLLECTION].docs[:] = keep + [dict(r, _id=ObjectId()) for r in C.pass_rows(res, project_id=str(job), company_id=JOBS[job], now=now)]


@pytest.fixture
def db():
    server._CLASH_LISTS.clear()
    db = AsyncFakeDB()
    pw = server.hash_password("pw-made-up-1")
    for job, co in JOBS.items():
        db.projects.docs.append({"_id": job, "company_id": co, "name": "Made Up House", "status": "active", "is_deleted": False})
        store(db, job, building())
    for co in ("co-a", "co-b"):
        db.users.docs.append({"_id": ObjectId(), "email": f"{co}@x.test", "name": f"{co} person", "password": pw, "role": "admin", "company_id": co, "account_status": "approved", "is_deleted": False})
    return db


def ask(db, job, method="GET", path="/plan-clash", body=None):
    async def go():
        with patch.object(server, "db", db):
            server.auth_rate_limiter._hits.clear()
            rate_limits.reset_counter()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                r = await c.post("/api/auth/login", json={"email": f"{JOBS[job]}@x.test", "password": "pw-made-up-1"})
                return await c.request(method, f"/api/projects/{job}{path}", json=body, headers={"Authorization": f"Bearer {r.json()['token']}"})
    r = asyncio.run(go())
    assert r.status_code == 200, r.text
    return r


def seen(db, job=J1):
    return ask(db, job).json()


def beside(j):
    return [p for p in PL.every_place(j["items"]) if p["status"] == "within_tolerance"]


def say(db, job, places, answer=FINE, together=False, **more):
    said = seen(db, job)["answers"]
    one = lambda p: {"id": p["id"], "shown": p["shown"], "rev": (said.get(p["id"]) or {}).get("rev", 0)}      # noqa: E731
    for part in [places] if together else [[p] for p in places]:
        ask(db, job, "POST", "/plan-clash/answers", dict({"items": [one(p) for p in part], "answer": answer}, **more))


def moved(j):
    return sorted(i for g in j.get("usual") or () for i in g["ids"])


def ids(places):
    return sorted(p["id"] for p in places)


# ---- when, and when not

def test_after_eight_that_were_fine_the_rest_of_the_job_is_not_asked_one_by_one_and_nothing_leaves_the_list(db):
    store(db, J1, building(beside=11))
    j = seen(db)
    b = beside(j)
    assert len(b) == 11 and {tuple(p["category"]) for p in b} == {("pipe beside",)} and "usual" not in j
    say(db, J1, b[:7])
    assert not moved(seen(db)), "seven are not enough"
    say(db, J1, b[7:8])
    k = seen(db)
    assert moved(k) == ids(b[8:]) and [(g["many"], g["line"]) for g in k["usual"]] == [("pipes drawn beside concrete", L.HERE)]
    strip = lambda x: {q: v for q, v in x.items() if q not in ("answers", "usual", "summary")}      # noqa: E731
    assert strip(k) == strip(j), "the list itself is as it was"
    assert k["summary"]["within_tolerance"] == j["summary"]["within_tolerance"] and "4 to check, 8 answered" in k["summary"]["answered_line"], "still counted: 3 of these and the engineer's"


@pytest.mark.parametrize("other", [REAL, ASK])
def test_one_that_is_not_fine_brings_the_sort_back_and_undoing_it_takes_that_back(db, other):
    store(db, J1, building(beside=11))
    b = beside(seen(db))
    say(db, J1, b[:8])
    assert moved(seen(db))
    say(db, J1, b[8:9], other)
    assert not moved(seen(db))
    say(db, J1, b[8:9], None, undo=True)
    assert moved(seen(db)) == ids(b[8:])


def test_an_answer_that_was_undone_or_put_back_does_not_count(db):
    b = beside(seen(db))
    say(db, J1, b[:8])
    assert moved(seen(db)) == ids(b[8:])
    say(db, J1, b[:1], None, undo=True)
    assert not moved(seen(db))
    say(db, J1, b[:1])
    say(db, J1, b[1:2], None)
    assert not moved(seen(db))


def test_one_tap_for_many_places_is_one_look(db):
    b = beside(seen(db))
    say(db, J1, b[:8], together=True)
    assert not moved(seen(db))


def test_the_same_places_said_again_and_the_drawings_read_again_count_once(db):
    b = beside(seen(db))
    say(db, J1, b[:7])
    say(db, J1, b[:7], REAL)
    say(db, J1, b[:7])
    assert not moved(seen(db)), "seven places, whatever was tapped in between"
    store(db, J1, building())                                        # the same drawings, read again
    assert len(beside(seen(db))) == 9 and not moved(seen(db))
    store(db, J1, building(shift=300.0))                             # every place somewhere else: its answers are of places that are gone
    say(db, J1, beside(seen(db))[:7])
    assert sum(1 for d in db[A.COLLECTION].docs if d["answer"] == FINE) == 14 and not moved(seen(db))


def test_a_real_problem_counts_even_when_its_place_has_left_the_list(db):
    b = beside(seen(db))
    say(db, J1, b[:1], REAL)
    store(db, J1, building(shift=300.0))
    say(db, J1, beside(seen(db))[:8])
    assert not moved(seen(db))


# ---- over the jobs of a company, and never over companies

def test_what_two_jobs_showed_holds_for_the_next_job_and_what_one_showed_does_not(db):
    say(db, J1, beside(seen(db, J1)))
    assert not moved(seen(db, J3)), "one building repeats one draughtsman"
    say(db, J2, beside(seen(db, J2))[:3])
    assert not moved(seen(db, J3)), "three on the second job are too few"
    say(db, J2, beside(seen(db, J2))[3:4])
    j = seen(db, J3)
    assert moved(j) == ids(beside(j)) and {g["line"] for g in j["usual"]} == {L.JOBS}
    say(db, J2, beside(seen(db, J2))[4:5], REAL)
    assert not moved(seen(db, J3)) and not moved(seen(db, J1)), "one real problem on any job of the company"


def test_another_companys_answers_change_nothing(db):
    before = seen(db, OTHER)
    for job in (J1, J2):
        say(db, job, beside(seen(db, job)))
    assert moved(seen(db, J3)) and seen(db, OTHER) == before, "their fine is not ours"
    say(db, OTHER, beside(before)[:1], REAL)
    assert moved(seen(db, J3)), "nor is their problem"
    for d in db.projects.docs:
        if d["_id"] == J2:
            d["company_id"] = "co-b"                                 # the job went to the other company: its answers are nobody's lesson any more
    assert not moved(seen(db, J3))


def test_when_it_cannot_be_told_everything_is_asked(db):
    say(db, J1, beside(seen(db))[:8])
    with patch.object(L, "tally", side_effect=RuntimeError("x")):
        j = seen(db)
    assert "usual" not in j and len(j["answers"]) == 8


# ---- never

def test_a_line_for_the_engineer_is_never_moved_whatever_was_answered(db):
    store(db, J1, building(beside=9, inside=14))
    j = seen(db)
    flags = [p for p in PL.every_place(j["items"]) if p["status"] == "flag"]
    assert len(flags) == 14 and {tuple(p["category"]) for p in flags} == {("pipe in",)}
    say(db, J1, flags[:13] + beside(j)[:8])
    assert moved(seen(db)) == ids(beside(j)[8:])


def test_an_area_the_app_could_not_name_and_a_pipe_whose_two_plans_differ_stay_asked():
    lines = [dict(X.unread(100.0 * n, 100.0), crosses=True, kind=None, id=f"u{n}", status=None) for n in range(20)]
    lines += [{"id": f"d{n}", "kind": "vertical_at_column", "status": "within_tolerance", "category": ["pipe beside, plans differ"], "crop": {"box": [0, 0, 9, 9]}} for n in range(20)]
    lines += [{"id": f"j{n}", "kind": "vertical_at_column", "status": "within_tolerance", "category": ["open floor", "pipe beside"], "crop": {"box": [0, 0, 9, 9]}} for n in range(20)]
    for i in lines:
        i["shown"] = i["id"]
    docs = [{"_id": i["id"], "answer": FINE, "shown": i["id"], "place": A.place_of(i), "answered_by": "a", "answered_at": i["id"]} for i in lines[:19] + lines[20:39] + lines[40:59]]
    got = L.tally(docs, lines)
    assert got["unnamed area"]["fine"] == 19 and got["pipe beside, plans differ"]["fine"] == 19 and got["pipe beside"]["fine"] == 19
    assert L.usual(lines, {}, got, [got, got]) == []


def test_an_answer_to_a_line_for_the_engineer_says_nothing_of_the_ones_beside():
    """The same pipe in the wall on one floor and beside it on the next: "Real problem" is about the wall."""
    i = {"id": "a", "shown": "a", "kind": "vertical_at_column", "status": "flag", "category": ["pipe beside", "pipe in"], "crop": {"box": [0, 0, 9, 9]}}
    doc = {"_id": "1", "answer": REAL, "shown": "a", "place": A.place_of(i), "answered_by": "a", "answered_at": "1"}
    for lines in ([i], []):
        assert L.tally([doc], lines) == {"pipe in": {"fine": 0, "other": 1}}


# ---- the order of the list, without any answer

def test_beside_the_concrete_comes_after_what_is_in_it_as_one_line_that_says_so():
    rows = C.pass_rows(building(beside=9, inside=2), project_id="p", company_id="c", now=datetime(2026, 12, 26, tzinfo=timezone.utc))
    items = C.route_payload([*rows, dict(X.item(1, "Column 4 drawn in another place", 900, 900, status="plan_difference", kind="structure_vs_architect"), project_id="p")])["items"]
    assert [i["status"] for i in items] == ["flag", "flag", "plan_difference", "within_tolerance"]
    assert items[-1]["title"] == "9 places where a pipe is drawn close beside concrete, not in it" and len(items[-1]["places"]) == 9
    assert "in or against" not in str(items[-1]["title"]) + str(items[-1]["story"])


def test_a_pipe_beside_concrete_that_stands_in_a_way_out_is_not_put_last():
    way = {"id": "w", "title": "A drain pipe drawn close beside a concrete wall", "status": "within_tolerance", "sort": "beside", "rank": 0, "floors": ["1"], "kind": "vertical_in_concrete_wall"}
    assert PL.sort_of(way) == "way_out" and C._item_order(way) < C._item_order(dict(way, rank=1))
    assert C._item_order(dict(way, status="plan_difference", sort="moved")) < C._item_order(dict(way, rank=1))


# ---- the file

def test_the_file_says_how_many_were_not_asked_and_why_and_still_lists_them(db):
    from openpyxl import load_workbook
    b = beside(seen(db))
    rows = lambda: [[c.value for c in r] for r in load_workbook(io.BytesIO(ask(db, J1, path="/plan-clash.xlsx").content))["Problems to check"].iter_rows()]      # noqa: E731
    before = rows()
    assert not any(v[0] == "Not asked" for v in before)
    say(db, J1, b[:8])
    after = rows()
    line, = [v[1] for v in after if v[0] == "Not asked"]
    assert line == "1 place was not asked about one by one (1 pipe drawn beside concrete). On this job people always said these are fine. It is in this list and in its counts like every other. Check it on site."
    listed = lambda t: [v[:4] for v in t if v[3] and v[1] and "beside" in str(v[1])]      # noqa: E731
    assert listed(after) == listed(before) and len(listed(after)) == 9
    assert [v[4] for v in after if v[4] and str(v[4]).startswith("Not asked one by one")] == ["Not asked one by one: on this job people always said these are fine"]
