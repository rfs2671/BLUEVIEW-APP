"""ANSWERING THE PROBLEMS TO CHECK, over HTTP through the real app (sign-in, gates, handlers) with only the database replaced. An answer is kept with who, when
and what was shown; it comes back by itself after a new reading while the place looks the same; and no line of the list is ever lost by it. Made-up building.
Run alone: python -m pytest tests/test_the_problems_can_be_answered.py"""
from __future__ import annotations

import asyncio
import copy
import io
import os
import sys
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
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import rate_limits  # noqa: E402
from lib import plan_clash_answers as A  # noqa: E402

PROJ, CO = ObjectId(), "co-a"
PEOPLE = {"admin": ("admin", CO, {}), "pm": (server.ROLE_PM, CO, {"pm_access": server.PM_ACCESS_FULL}), "pm_here": (server.ROLE_PM, CO, {"pm_access": "assigned", "assigned_projects": [str(PROJ)]}),
          "pm_elsewhere": (server.ROLE_PM, CO, {"pm_access": "assigned", "assigned_projects": [str(ObjectId())]}), "other_company": ("admin", "co-b", {}),
          "super": (server.ROLE_SUPERINTENDENT, CO, {"assigned_projects": [str(PROJ)]}), "cp": ("cp", CO, {"assigned_projects": [str(PROJ)]}), "waiting": ("admin", CO, {"account_status": "pending"})}
BASE = f"/api/projects/{PROJ}"
LIST, SAY = ("GET", "/plan-clash", None), "/plan-clash/answers"
PASSWORD_HASH = server.hash_password("pw-made-up-1")


def db_with(*lines):
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "Made Up House", "status": "active", "is_deleted": False})
    for who, (role, co, more) in PEOPLE.items():
        db.users.docs.append(dict({"_id": ObjectId(), "email": f"{who}@x.test", "name": f"{who} person", "password": PASSWORD_HASH, "role": role, "company_id": co, "account_status": "approved",
                                   "is_deleted": False}, **more))
    read_again(db, *lines)
    return db


def read_again(db, *lines):
    """A new reading of the drawings replaces every row of the list."""
    db[C.COLLECTION].docs[:] = [dict(copy.deepcopy(r), _id=ObjectId()) for r in X.rows(*lines, project_id=PROJ)]


def ask(db, *calls, at_once=False, url_token=False):
    """[response] of real requests: [(who, method, path, body)]; `at_once`: all on their way together, every look at the answers giving way as a database does."""
    col, find, one = db[A.COLLECTION], db[A.COLLECTION].find, db[A.COLLECTION].find_one

    async def go():
        with patch.object(server, "db", db):
            server.auth_rate_limiter._hits.clear()
            rate_limits.reset_counter()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                heads, tokens = {None: {}}, {}
                for who in {w for w, *_ in calls if w}:
                    r = await c.post("/api/auth/login", json={"email": f"{who}@x.test", "password": "pw-made-up-1"})
                    assert r.status_code == 200, r.text
                    tokens[who] = r.json()["token"]
                    heads[who] = {} if url_token else {"Authorization": f"Bearer {tokens[who]}"}
                send = lambda w, m, p, b: c.request(m, BASE + p, json=b, headers=heads[w], params={"token": tokens[w]} if url_token else None)      # noqa: E731
                if at_once:
                    async def slow(*a, **k):
                        got = await one(*a, **k)
                        await asyncio.sleep(0.02)
                        return got

                    class Slow:
                        def __init__(self, *a, **k):
                            self.cur = find(*a, **k)

                        async def to_list(self, n=None):
                            got = await self.cur.to_list(n)
                            await asyncio.sleep(0.02)
                            return got
                    await send(*[(w, *LIST) for w, *_ in calls][0])
                    col.find, col.find_one = Slow, slow
                    return await asyncio.gather(*(send(*x) for x in calls))
                return [await send(*x) for x in calls]
    try:
        return asyncio.run(go())
    finally:
        col.find, col.find_one = find, one


@pytest.fixture(autouse=True)
def fresh():
    server._CLASH_LISTS.clear()


def seen(db, who="admin"):
    r, = ask(db, (who, *LIST))
    assert r.status_code == 200, r.text
    return r.json()


def places(j):
    from lib.plan_clash_list import every_place
    return every_place(j["items"]) + [n for n in j["not_checked"] if n.get("id")]


def tap(j, *ns, answer="not_a_problem", **more):
    """The body one press sends for places ns of the list."""
    ps, said = places(j), j.get("answers") or {}
    return dict({"items": [{"id": ps[n]["id"], "shown": ps[n]["shown"], "rev": (said.get(ps[n]["id"]) or {}).get("rev", 0)} for n in ns], "answer": answer}, **more)


@pytest.mark.parametrize("who,ok", [("admin", True), ("pm", True), ("pm_here", True), ("pm_elsewhere", False), ("other_company", False), ("super", False), ("cp", False), ("waiting", False), (None, False)])
def test_who_may_answer(who, ok):
    db = db_with(*X.FEW)
    r, = ask(db, (who, "POST", SAY, tap(seen(db), 0)))
    assert r.status_code == 200 if ok else r.status_code in (401, 403, 404), (r.status_code, r.text)
    assert bool(db[A.COLLECTION].docs) == ok


def test_a_session_token_in_the_address_answers_nothing():
    db = db_with(*X.FEW)
    r, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0)), url_token=True)
    assert r.status_code == 401 and not db[A.COLLECTION].docs


def test_an_answer_is_kept_with_who_when_and_what_was_shown_and_the_line_stays():
    db = db_with(*X.FEW)
    before = seen(db)
    assert before["answers"] == {} and all(p["shown"] for p in places(before))
    r, = ask(db, ("pm_here", "POST", SAY, tap(before, 0, note="It is a dead pipe")))
    assert r.status_code == 200, r.text
    after = seen(db, "admin")
    strip = lambda j: {k: v for k, v in j.items() if k not in ("answers", "summary")}      # noqa: E731
    assert strip(after) == strip(before), "no line of the list moves, changes or goes"
    a, = after["answers"].values()
    assert (a["answer"], a["words"], a["note"], a["by"], a["rev"]) == ("not_a_problem", "Not a problem", "It is a dead pipe", "pm_here person", 1) and a["role"] and a["day"]
    assert r.json()["answers"] == after["answers"] or r.json()["answers"][places(before)[0]["id"]]["answer"] == "not_a_problem"
    doc, = db[A.COLLECTION].docs
    assert doc["project_id"] == str(PROJ) and doc["company_id"] == CO and doc["set"] == "filed" and doc["shown"] == places(before)[0]["shown"] and doc["place"]["title"]
    assert doc["answered_by"] and doc["answered_at"] and [h["answer"] for h in doc["history"]] == ["not_a_problem"]
    assert not any("answer" in r for r in db[C.COLLECTION].docs), "never in the rows a reading replaces"
    assert after["summary"]["answered_line"] == "3 to check, 1 answered" and not before["summary"].get("answered_line")


def test_every_line_can_be_answered_the_unread_and_the_ones_that_do_not_match_too():
    db = db_with(*X.FEW, X.differs())
    j = seen(db)
    inc, = j["inconsistencies"]
    body = tap(j, 0, 1, 2, 3)
    body["items"].append({"id": inc["id"], "shown": inc["shown"], "rev": 0})
    r, = ask(db, ("admin", "POST", SAY, dict(body, answer="ask_engineer")))
    assert r.status_code == 200 and len(db[A.COLLECTION].docs) == 5 and len(seen(db)["answers"]) == 5


def test_a_group_is_answered_together_and_each_place_alone():
    db = db_with(*X.many())
    j = seen(db)
    line = next(i for i in j["items"] if i.get("places"))
    ids = [p["id"] for p in line["places"]]
    all_ = {"items": [{"id": p["id"], "shown": p["shown"], "rev": 0} for p in line["places"]], "answer": "ask_engineer"}
    r, = ask(db, ("admin", "POST", SAY, all_))
    assert r.status_code == 200 and set(r.json()["answers"]) == set(ids) and len(db[A.COLLECTION].docs) == len(ids), "one document a place"
    one = line["places"][0]
    r, = ask(db, ("pm", "POST", SAY, {"items": [{"id": one["id"], "shown": one["shown"], "rev": 1}], "answer": "real_problem"}))
    said = seen(db)["answers"]
    assert r.status_code == 200 and [said[i]["answer"] for i in ids] == ["real_problem"] + ["ask_engineer"] * (len(ids) - 1)


def test_the_same_tap_twice_and_a_changed_mind_are_never_an_error():
    db = db_with(*X.FEW)
    press = ("admin", "POST", SAY, tap(seen(db), 0))
    assert [r.status_code for r in ask(db, press, press, press, at_once=True)] == [200] * 3
    doc, = db[A.COLLECTION].docs
    assert doc["rev"] == 1 and len(doc["history"]) == 1
    late, other = ask(db, press, ("admin", "POST", SAY, dict(press[3], answer="real_problem")))
    assert late.status_code == other.status_code == 200 and db[A.COLLECTION].docs[0]["answer"] == "real_problem" and db[A.COLLECTION].docs[0]["rev"] == 2
    two = ask(db_with(*X.FEW), *[("admin", "POST", SAY, dict(press[3], answer=a)) for a in ("real_problem", "not_a_problem")], at_once=True)
    assert [r.status_code for r in two] == [200, 200]


def test_two_people_at_once_the_second_is_told_who_and_nothing_is_lost():
    db = db_with(*X.FEW)
    body = tap(seen(db), 0)
    got = ask(db, ("admin", "POST", SAY, body), ("pm", "POST", SAY, dict(body, answer="real_problem")), at_once=True)
    assert sorted(r.status_code for r in got) == [200, 409]
    lost = next(r for r in got if r.status_code == 409).json()["detail"]
    won = "admin person" if got[0].status_code == 200 else "pm person"
    said, = lost["answers"].values()
    assert won in lost["message"] and said["by"] == won and said["words"] in lost["message"] and len(db[A.COLLECTION].docs) == 1 and len(db[A.COLLECTION].docs[0]["history"]) == 1
    # the same answer by two people is no quarrel to settle, and the first one's name stays
    db = db_with(*X.FEW)
    assert [r.status_code for r in ask(db, ("admin", "POST", SAY, body), ("pm", "POST", SAY, body))] == [200, 200]
    assert db[A.COLLECTION].docs[0]["answered_by_name"] == "admin person"


def test_in_a_group_the_ones_somebody_else_answered_are_told_and_the_rest_is_saved():
    db = db_with(*X.FEW)
    j = seen(db)
    first, group = ask(db, ("pm", "POST", SAY, tap(j, 1, answer="real_problem")), ("admin", "POST", SAY, tap(j, 0, 1, 2)))
    ids = [p["id"] for p in places(j)]
    assert first.status_code == group.status_code == 200
    out = group.json()
    assert list(out["conflicts"]) == [ids[1]] and "pm person" in out["conflicts"][ids[1]] and out["answers"][ids[1]]["answer"] == "real_problem"
    assert [seen(db)["answers"][i]["answer"] for i in ids[:3]] == ["not_a_problem", "real_problem", "not_a_problem"]


def test_a_note_is_never_needed_and_can_be_added_after():
    db = db_with(*X.FEW)
    ask(db, ("admin", "POST", SAY, tap(seen(db), 0)))
    more, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0, note="  Closet  ")))
    again, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0)))
    long_, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0, note="x" * 5000)))
    assert more.status_code == again.status_code == 200 and long_.status_code == 422
    a, = seen(db)["answers"].values()
    assert a["note"] == "Closet" and a["answer"] == "not_a_problem"
    ask(db, ("admin", "POST", SAY, tap(seen(db), 0, answer="real_problem")))
    a, = seen(db)["answers"].values()
    assert a["note"] == "", "why it is no problem says nothing about why it is one"


def test_undo_gives_back_what_was_there_and_twice_is_no_error():
    db = db_with(*X.FEW)
    ask(db, ("pm", "POST", SAY, tap(seen(db), 0)))
    ask(db, ("admin", "POST", SAY, tap(seen(db), 0, answer="real_problem")))
    back = tap(seen(db), 0, answer=None, undo=True)
    assert [r.status_code for r in ask(db, ("admin", "POST", SAY, back), ("admin", "POST", SAY, back), at_once=True)] == [200, 200]
    a, = seen(db)["answers"].values()
    assert (a["answer"], a["by"]) == ("not_a_problem", "pm person")
    r, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0, answer=None)))
    a, = seen(db)["answers"].values()
    assert r.status_code == 200 and a["answer"] is None and seen(db)["summary"].get("answered_line") is None
    assert [h["answer"] for h in db[A.COLLECTION].docs[0]["history"]] == ["not_a_problem", "real_problem", "not_a_problem", None], "all of it is kept"
    r, = ask(db, ("admin", "POST", SAY, tap(seen(db), 0, answer=None, undo=True)))
    assert r.status_code == 200


def test_after_a_new_reading_the_answer_stands_while_the_place_looks_the_same():
    db = db_with(*X.FEW)
    j = seen(db)
    ask(db, ("admin", "POST", SAY, tap(j, 0, 3)))
    # the sheet was read again: other page id, so other ids of the lines; and another wording of the app
    moved = [copy.deepcopy(r) for r in X.FEW]
    for r in moved:
        r["crop"]["page_id"], r["id"] = "page-9", "again-" + r["id"]
    moved[0]["title"] = "1 waste pipe is drawn in a beam of concrete"
    read_again(db, *moved)
    j2 = seen(db)
    assert {p["id"] for p in places(j)} & {p["id"] for p in places(j2)} == set()
    assert {i: a["answer"] for i, a in j2["answers"].items()} == {places(j2)[0]["id"]: "not_a_problem", places(j2)[3]["id"]: "not_a_problem"}
    r, = ask(db, ("admin", "POST", SAY, tap(j2, 0, answer="real_problem")))
    assert r.status_code == 200 and len(db[A.COLLECTION].docs) == 2, "the same place, the same document"


@pytest.mark.parametrize("change", ["moved", "bigger", "floors", "sure", "number"])
def test_after_a_change_of_the_drawing_the_place_is_open_again_and_says_what_was_answered(change):
    db = db_with(*X.FEW)
    j = seen(db)
    ask(db, ("admin", "POST", SAY, tap(j, 0, note="Closet")))
    new = copy.deepcopy(X.BEAM)
    if change == "moved":
        new = X.item(1, X.BEAM["title"], 312, 300)
    elif change == "bigger":
        new["crop"]["marks"][0][2] = 9.0
    elif change == "floors":
        new["floors"] = ["2", "3"]
    elif change == "sure":
        new["status"] = "within_tolerance"
    else:
        new["title"] = "2 waste pipes drawn in a concrete beam"
    read_again(db, new, *X.FEW[1:])
    j2 = seen(db)
    place = next(p for p in places(j2) if "beam" in p["title"])
    a = j2["answers"][place["id"]]
    assert a["answer"] is None and a["before"]["mine"] and a["before"]["said"].startswith("You answered this before the drawings changed: Not a problem (admin person, ") and a["before"]["note"] == "Closet"
    assert seen(db, "pm")["answers"][place["id"]]["before"]["said"].startswith("This was answered before the drawings changed: Not a problem (admin person, ")
    late, = ask(db, ("admin", "POST", SAY, tap(j, 0)))
    if change != "moved":                               # a screen that still shows the old place answers nothing about the new one
        assert late.status_code == 409 and "changed" in late.json()["detail"]["message"]
    r, = ask(db, ("admin", "POST", SAY, tap(j2, [p["id"] for p in places(j2)].index(place["id"]), answer="ask_engineer")))
    assert r.status_code == 200 and len(db[A.COLLECTION].docs) == 1
    assert [h["answer"] for h in db[A.COLLECTION].docs[0]["history"]] == ["not_a_problem", "ask_engineer"]


@pytest.mark.parametrize("status", ["flag", "within_tolerance"])
def test_not_a_problem_said_of_an_area_nobody_could_name_is_asked_again_once_it_has_a_name(status):
    db = db_with(X.unread(300, 300))
    j = seen(db)
    assert ask(db, ("admin", "POST", SAY, tap(j, 0)))[0].status_code == 200
    # the next reading knows what stands there: a beam, and a pipe in it
    read_again(db, X.item(1, "1 waste pipe drawn in a concrete beam", 300, 300, status=status))
    j2 = seen(db)
    beam, = [p for p in places(j2) if "beam" in p["title"]]
    assert not (j2["answers"].get(beam["id"]) or {}).get("answer"), "the old answer was used for the beam"
    assert beam["engineer"] is True
    assert [o["words"] for o in j2["answers_kept"]] == ["Not a problem"], "what was said of the area is kept, beside the list"


def test_an_answer_whose_place_left_the_list_is_kept_and_said():
    db = db_with(*X.FEW)
    ask(db, ("admin", "POST", SAY, tap(seen(db), 0)))
    read_again(db, *X.FEW[1:])
    j = seen(db)
    old, = j["answers_kept"]
    assert j["answers"] == {} and old["words"] == "Not a problem" and "beam" in old["title"] and old["by"] == "admin person"
    late, = ask(db, ("admin", "POST", SAY, {"items": [{"id": "gone", "shown": "x", "rev": 0}], "answer": "real_problem"}))
    assert late.status_code == 409 and len(db[A.COLLECTION].docs) == 1


def test_an_answer_never_goes_to_another_place_or_another_set():
    """A second pipe 20 points away, a line of another kind at the same spot, the other set: each is a place of its own."""
    near = X.item(4, "1 vent pipe drawn in a concrete beam", 320, 300)
    other = X.item(1, "1 waste pipe drawn in a concrete beam", 300, 300, track="post_co", page="page-c")
    kind = X.item(5, "1 pipe narrows the way out", 300, 300, kind="exit_width", member=False)
    db = db_with(X.BEAM, near, kind, other)
    j = seen(db)
    n = next(k for k, p in enumerate(places(j)) if p["title"] == X.BEAM["title"] and p["track"] == "filed")
    ask(db, ("admin", "POST", SAY, tap(j, n)))
    assert list(seen(db)["answers"]) == [places(j)[n]["id"]]
    read_again(db, near, kind, other)
    assert not [a for a in seen(db)["answers"].values() if a["answer"]]


def test_the_engineer_still_decides_what_carries_the_building():
    db = db_with(*X.FEW, X.differs(), X.item(6, "The two plans put a column in a different place", 600, 600, status="plan_difference", kind="structure_vs_architect"))
    j = seen(db)
    eng = {p.get("title") or p["what"].split(":")[0]: p["engineer"] for p in places(j)}
    assert eng.pop(X.ROOM["title"]) is False and all(eng.values()) and j["inconsistencies"][0]["engineer"] is True
    r, = ask(db, ("admin", "POST", SAY, tap(j, 0)))
    a, = r.json()["answers"].values()
    assert a["engineer"] == "The engineer still decides this"
    flags = lambda k: [i["label"] for i in k["items"]]                       # noqa: E731
    assert flags(seen(db)) == flags(j) and "flag for engineer review" in flags(j)


def test_when_the_answers_cannot_be_read_the_list_still_shows_and_says_so():
    db = db_with(*X.FEW)

    def broken(*a, **k):
        raise RuntimeError("no database")
    was, db[A.COLLECTION].find = db[A.COLLECTION].find, broken
    j = seen(db)
    db[A.COLLECTION].find = was
    assert len(places(j)) == 4 and j["answers"] == {} and j["answers_unread"] is True


def test_the_excel_file_holds_the_answer_of_every_line_and_loses_none():
    from openpyxl import load_workbook
    db = db_with(*X.FEW, X.differs())
    j = seen(db)
    ask(db, ("admin", "POST", SAY, tap(j, 0, note="=1+1 a tolerance of the slab")), ("pm", "POST", SAY, tap(j, 3, answer="real_problem")))
    r, = ask(db, ("admin", "GET", "/plan-clash.xlsx", None))
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb["Problems to check"]
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    head = next(k for k, v in enumerate(rows) if v[0] == "Floor" and v[1] == "What meets what")
    assert rows[head][4:8] == ["Your answer", "Note", "By", "Date"]
    body = [v for v in rows[head + 1:head + 4]]
    assert [v[4] for v in body] == ["Not a problem. The engineer still decides this", "Not answered yet", "Not answered yet"]
    assert body[0][5] == "=1+1 a tolerance of the slab" and body[0][6].startswith("admin person") and "2026" in str(body[0][7]) or body[0][7]
    assert all(c.data_type != "f" for row in ws.iter_rows() for c in row), "a note is never a formula"
    spot = next(v for v in rows if v[1] and "Left of the stair" in str(v[1]))
    assert spot[4].startswith("Real problem") and any("2 to check, 2 answered" in str(v[1]) for v in rows)
    d = [[c.value for c in row] for row in wb["Details - Items"].iter_rows()]
    top = next(k for k, v in enumerate(d) if v[0] == "Status")
    assert d[top][9:13] == ["Your answer", "Note", "By", "Date"] and len(d) - top - 1 == 3 and d[top + 1][9].startswith("Not a problem")


def hatched_db():
    """Two lines a pipe goes through that one question about their hatching covers, and one no pipe goes through."""
    from lib import plan_hatch_meaning as H
    q = {"id": "hatch_made_up", "kind": H.KIND, "track": "filed", "style": "diagonal hatching|grey|usual", "title": "diagonal hatching", "question": H.QUESTION, "answers": [], "sheets": ["S-101"], "count": 3,
         "places": [], "hint": None, "legend": None, "crossed": 2, "geometry_hash": "g1", "number": 1, "of": 1}
    cover = {"hatch_questions": [q["id"]], "fill_style": "diagonal hatching"}
    db = db_with(X.BEAM, X.unread(900, 900), dict(X.unread(200, 200), **cover), dict(X.unread(200, 600), **cover), dict(X.unread(600, 600), **cover, crosses=[]))
    next(d for d in db[C.COLLECTION].docs if d["record_type"] == "clash_summary")["summary"] = {"hatch_questions": [q]}
    return db


def say_hatch(db, answer):
    q, = ask(db, ("admin", "GET", "/hatch-questions", None))[0].json()["questions"]
    r, = ask(db, ("admin", "POST", f"/hatch-questions/{q['id']}/answer", {"answer": answer, "rev": q["rev"], "evidence_hash": q["evidence_hash"]}))
    assert r.status_code == 200, r.text


def test_the_lines_of_one_hatching_count_once_and_its_answer_is_theirs():
    db = hatched_db()
    j = seen(db)
    assert j["hatch_asked"] == [{"id": "hatch_made_up", "track": "filed"}] and "answered_line" not in j["summary"]
    assert [n.get("hatch_questions") for n in j["not_checked"] if n.get("id")] == [None] + [["hatch_made_up"]] * 3
    say_hatch(db, "not_sure")
    assert "answered_line" not in seen(db)["summary"]                    # nobody named it: the question is open
    say_hatch(db, "below")
    j = seen(db)
    assert j["summary"]["answered_line"] == "2 to check, 1 answered" and len([n for n in j["not_checked"] if n.get("id")]) == 4
    from openpyxl import load_workbook
    r, = ask(db, ("admin", "GET", "/plan-clash.xlsx", None))
    cells = [str(c.value) for row in load_workbook(io.BytesIO(r.content)).worksheets[0].iter_rows() for c in row if c.value]
    assert sum(c.startswith("Concrete wall below. Said once for this hatching") for c in cells) == 3 and "2 to check, 1 answered. An answer takes no line off this list." in cells


def test_a_list_from_before_its_lines_named_their_question_counts_each_line_once():
    db = hatched_db()
    for d in db[C.COLLECTION].docs:
        d.pop("hatch_questions", None)
    j = seen(db)
    assert "hatch_asked" not in j and not any(n.get("hatch_questions") for n in j["not_checked"])


def test_a_list_with_no_such_question_is_as_it_was():
    assert "hatch_asked" not in seen(db_with(*X.FEW))


def test_an_answer_is_deleted_with_its_project_and_counts_in_no_number():
    src = (BACKEND / "server.py").read_text(encoding="utf-8")
    assert f'"{A.COLLECTION}"' in src
    from lib.plan_answers import ANSWER_COLLECTIONS
    assert A.COLLECTION not in ANSWER_COLLECTIONS


def test_a_room_name_printed_at_two_rooms_side_by_side_is_said_once():
    from lib import plan_clash_plain as P
    out = P.payload({"items": [{"title": "2 pipes near BATHROOM BATHROOM", "place": "By the LAUNDRY ROOM LAUNDRY ROOM.", "places": [{"where": "near STORAGE STORAGE, plan A-1"}]}],
                     "not_checked": [{"what": "Check on site: floor 2, near BATHROOM BATHROOM, plan A-102", "why": "Near BATHROOM BATHROOM."}]})
    i, n = out["items"][0], out["not_checked"][0]
    assert (i["title"], i["place"], i["places"][0]["where"]) == ("2 pipes near BATHROOM", "By the LAUNDRY ROOM.", "near STORAGE, plan A-1")
    assert (n["what"], n["why"]) == ("Check on site: floor 2, near BATHROOM, plan A-102", "Near BATHROOM.")
    assert P.name_once("BEDROOM 1 BEDROOM 2, W-1 W-1, 10 10, STAIR A STAIRS") == "BEDROOM 1 BEDROOM 2, W-1 W-1, 10 10, STAIR A STAIRS"
