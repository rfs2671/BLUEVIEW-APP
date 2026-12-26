"""The "which size will you order?" question goes through the question screen's own routes: listed, pictured, answered
once, and the answer reaches the evidence the order list, the export and the chat read. Through the real app (middleware,
real JWT, the routes' own dependencies); only the database, the PDF fetch and the page renderer are replaced.
Run alone: python -m pytest tests/test_the_size_question_is_on_the_question_screen.py"""
from __future__ import annotations

import asyncio
import os
import re
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_size_questions as sq  # noqa: E402
from lib.plan_set_health import COLLECTION as HEALTH  # noqa: E402
from test_the_width_question_is_on_the_question_screen import _Page, _png  # noqa: E402

CO, PROJ = "co-size", ObjectId()


def _doubt(mark, doors, content="a"):
    place = {"sheet": "A-101", "box": [10.0, 10.0, 50.0, 30.0], "label": [20.0, 12.0, 30.0, 20.0], "tag": None, "width_in": 36.0,
             "leaves": 1, "near": "BATH", "levels": ["2"]}
    return {"_id": f"h-{mark}", "project_id": str(PROJ), "record_type": "set_health", "kind": sq.DOUBT, "sheet": "A-900", "subject": mark,
            "family": "DOOR SCHEDULE", "track": "filed", "kind_of": "door", "scheduled_in": 38.0,
            "by_width": [{"width_in": 36.0, "leaves": 1, "count": doors, "sheets": {"A-101": doors}}],
            "schedule_place": {"sheet": "A-900", "box": [5.0, 5.0, 60.0, 15.0], "mark_box": [1.0, 5.0, 4.0, 15.0], "text": "3'-2\""},
            "doubt_places": [place] * doors, "content": {"A-900": "s", "A-101": content},
            "detail": "Schedule and plan disagree: d. Size to settle: 3'-2\" or 36\""}


def _db(*docs):
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "T", "status": "active", "is_deleted": False})
    db[HEALTH].docs.extend(docs or [_doubt("D-2", 4)])
    return db


def _as(db, role, company=CO, project=True):
    uid = ObjectId()
    db.users.docs.append({"_id": uid, "email": f"{uid}@w.test", "name": "a", "full_name": "Ann A", "company_id": company,
                          "assigned_projects": [str(PROJ)] if project else [], "account_status": "approved", "is_deleted": False,
                          "password": "x", "role": role})
    return {"Authorization": "Bearer " + server.create_token(str(uid), f"{uid}@w.test", role, company_id=company)}


def _run(db, steps):
    async def current(_pid):
        return [], {("filed", s): {"page_number": n, "file_id": "f1", "file_hash": "h"} for n, s in enumerate(("A-900", "A-101"), 1)}, {}

    async def pdf(*a, **k):
        return "unused.pdf"

    async def nothing(*a, **k):
        return [], False

    async def go():
        with patch.object(server, "db", db), patch.object(server, "_spot_current_items", current), \
                patch.object(server, "_spot_pdf", pdf), patch.object(server, "_sheet_checks_now", nothing), \
                patch("lib.plan_page.open_page", lambda *a, **k: _Page()), \
                patch.object(sq, "render", lambda a, b, q: _png()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await steps(c)
    return asyncio.run(go())


BASE = f"/api/projects/{PROJ}/spot-questions"


def _mine(r):
    return [x for x in r.json()["questions"] if x["group_id"].startswith(sq.PREFIX)]


def test_a_size_is_listed_pictured_answered_once_and_reaches_the_evidence():
    db = _db()
    admin = _as(db, "admin")

    async def steps(c):
        listed = await c.get(BASE, headers=admin)
        assert listed.status_code == 200, listed.text[:300]
        (q,) = _mine(listed)
        assert q["kind"] == "size" and q["count"] == 4 and listed.json()["state"] == "ready" and listed.json()["summary"]["open"] == 1
        one = f"{BASE}/{q['group_id']}/{q['spot_id']}"
        pic = await c.get(f"{one}/crop", headers=admin)
        assert pic.status_code == 200 and pic.json()["image"].startswith("data:image/png;base64,"), pic.text[:300]
        assert (await c.post(f"{one}/answer", headers=admin, json={"verdict": "schedule", "shown": "x", "seen": q["seen"]})).status_code == 409
        bad = await c.post(f"{one}/answer", headers=admin, json={"verdict": "9 feet", "shown": q["shown"], "seen": q["seen"]})
        assert bad.status_code == 422
        body = {"verdict": "schedule", "shown": q["shown"], "seen": q["seen"]}
        said = await c.post(f"{one}/answer", headers=admin, json=body)
        assert said.status_code == 200 and said.json()["answer"] == "yes" and said.json()["picked"] == "schedule", said.text[:300]
        # the reply was lost and the same person taps the same button again: it is that answer, stored once
        again = await c.post(f"{one}/answer", headers=admin, json=body)
        assert again.status_code == 200 and again.json()["seen"] == said.json()["seen"] and len(db[sq.COLLECTION].docs) == 1
        # another answer from the screen loaded before it is told who saved which size, and nothing is written over it
        late = await c.post(f"{one}/answer", headers=_as(db, "pm"), json=dict(body, verdict="not_sure"))
        assert late.status_code == 409 and re.fullmatch(r"Door type D-2 was already saved as 3'-2\" by Ann A, admin, [A-Z][a-z]{2} \d{1,2}\. Your answer was not saved\. You can change it here\.",
                                                        late.json()["detail"]), late.text
        assert db[sq.COLLECTION].docs[0]["choice"] == "schedule"
        assert not _mine(await c.get(BASE, headers=admin))
        # a changed mind, on the version the answer returned
        other = dict(body, verdict="architect", seen=said.json()["seen"])
        assert (await c.post(f"{one}/answer", headers=admin, json=other)).status_code == 200
        records = await server._apply_person_counts(str(PROJ), [], [dict(d) for d in db[HEALTH].docs])
        assert "Ask the architect: which width is door type D-2?" in records[0]["detail"] and "Ann A" in records[0]["detail"]
        (stored,) = db[sq.COLLECTION].docs
        assert stored["project_id"] == str(PROJ) and stored["type"] == "D-2" and stored["sizes"] == ["3'-2\"", '36"']
    _run(db, steps)


def test_the_architects_question_waits_and_a_chosen_size_can_be_changed():
    db = _db()
    admin = _as(db, "admin")

    async def steps(c):
        (q,) = _mine(await c.get(BASE, headers=admin))
        one = f"{BASE}/{q['group_id']}/{q['spot_id']}/answer"
        asked = await c.post(one, headers=admin, json={"verdict": "architect", "shown": q["shown"], "seen": q["seen"]})
        assert asked.status_code == 200 and asked.json()["answer"] == "not_sure" and asked.json()["picked"] == "architect", asked.text[:300]
        listed = (await c.get(BASE, headers=admin)).json()
        (waits,) = [x for x in listed["questions"] if x["kind"] == "size"]
        assert listed["state"] == "ready" and listed["summary"]["open"] == 1 and waits["waiting"] and not listed["answered_sizes"]
        assert "Door type D-2" in waits["architect_line"] and "Which width is right?" in waits["architect_line"]
        assert (await c.post(one, headers=admin, json={"verdict": "plan:1x36", "shown": waits["shown"], "seen": waits["seen"]})).status_code == 200
        listed = (await c.get(BASE, headers=admin)).json()
        (done,) = listed["answered_sizes"]
        assert listed["state"] == "done" and not listed["questions"] and done["picked"] == "plan:1x36"
        assert done["chosen"] == 'Door type D-2: 36", 4 doors. This is what the architect answered' and "Ann A" in done["chosen_by"]
        again = {"verdict": "schedule", "shown": done["shown"], "seen": done["seen"]}
        assert (await c.post(one, headers=admin, json=again)).status_code == 200
        assert (await c.get(BASE, headers=admin)).json()["answered_sizes"][0]["picked"] == "schedule"
    _run(db, steps)


def test_a_changed_sheet_asks_again():
    db = _db()
    admin = _as(db, "admin")

    async def steps(c):
        (q,) = _mine(await c.get(BASE, headers=admin))
        body = {"verdict": "plan:1x36", "shown": q["shown"], "seen": q["seen"]}
        assert (await c.post(f"{BASE}/{q['group_id']}/{q['spot_id']}/answer", headers=admin, json=body)).status_code == 200
        db[HEALTH].docs[0]["content"] = {"A-900": "s", "A-101": "another issue"}
        (again,) = _mine(await c.get(BASE, headers=admin))
        assert again["answer"] is None and again["shown"] != q["shown"]
        records = await server._apply_person_counts(str(PROJ), [], [dict(d) for d in db[HEALTH].docs])
        assert "Size to settle" in records[0]["detail"]
    _run(db, steps)


def test_the_size_that_was_tapped_is_the_size_that_is_kept_when_the_counts_swap():
    """The plan prints two sizes and the more frequent one stands first. A sheet nobody was shown changes and they swap
    places: a screen loaded before it still stores the size its button said, and that size stays chosen."""
    def two_sizes(first, second):
        it = _doubt("D-2", 4)
        one = it["by_width"][0]
        it["by_width"] = [dict(one, width_in=first, count=3, sheets={"A-101": 3}), dict(one, width_in=second, count=1, sheets={"A-101": 1})]
        return it
    db = _db(two_sizes(36.0, 34.0))
    admin = _as(db, "admin")

    async def steps(c):
        (q,) = _mine(await c.get(BASE, headers=admin))
        tapped = next(x for x in q["choices"] if x["text"] == '34"')
        db[HEALTH].docs[0]["by_width"] = two_sizes(34.0, 36.0)["by_width"]
        said = await c.post(f"{BASE}/{q['group_id']}/{q['spot_id']}/answer", headers=admin,
                            json={"verdict": tapped["value"], "shown": q["shown"], "seen": q["seen"]})
        assert said.status_code == 200, said.text[:300]
        (stored,) = db[sq.COLLECTION].docs
        assert stored["said"] == '34"' and stored["width_in"] == 34
        for first, second in ((36.0, 34.0), (34.0, 36.0)):
            db[HEALTH].docs[0]["by_width"] = two_sizes(first, second)["by_width"]
            (done,) = (await c.get(BASE, headers=admin)).json()["answered_sizes"]
            assert '34"' in done["chosen"] and '36"' not in done["chosen"]
        # a button by its place in the row, as the screen of the release before this one sends it, is refused and not guessed
        old = await c.post(f"{BASE}/{q['group_id']}/{q['spot_id']}/answer", headers=admin, json={"verdict": "plan1", "shown": q["shown"], "seen": said.json()["seen"]})
        assert old.status_code in (400, 409, 422) and db[sq.COLLECTION].docs[0]["said"] == '34"'
    _run(db, steps)


def test_at_most_three_door_questions_the_most_doors_first():
    db = _db(*[_doubt(f"D-{i}", i) for i in range(1, 6)])
    admin = _as(db, "admin")

    async def steps(c):
        assert [q["tag"] for q in _mine(await c.get(BASE, headers=admin))] == ["D-5", "D-4", "D-3"]
    _run(db, steps)


def test_who_may_see_and_answer():
    db = _db()
    gid = sq.every(str(PROJ), db[HEALTH].docs)[0]["group_id"]
    one = f"{BASE}/{gid}/{gid}"
    refused = {"superintendent": _as(db, "superintendent"), "cp": _as(db, "cp"), "another company": _as(db, "admin", company="co-other", project=False),
               "not on the job": _as(db, server.ROLE_PM, project=False)}

    async def steps(c):
        for who, h in refused.items():
            assert (await c.get(BASE, headers=h)).status_code in (403, 404), who
            assert (await c.get(f"{one}/crop", headers=h)).status_code in (403, 404), who
            assert (await c.post(f"{one}/answer", headers=h, json={"verdict": "schedule"})).status_code in (403, 404), who
        assert (await c.get(f"{one}/crop")).status_code in (401, 403)
        assert not db[sq.COLLECTION].docs
        r = await c.get(BASE, headers=_as(db, server.ROLE_PM))      # one role: the project manager and the site manager
        assert r.status_code == 200 and _mine(r)
    _run(db, steps)


def test_an_answer_rebuilds_the_stored_order_list():
    """The takeoff summary is kept against its inputs: a size answer is one of them."""
    db = _db()

    async def steps(c):
        before = await server._takeoff_summary_fingerprint(str(PROJ))
        db[sq.COLLECTION].docs.append({"_id": "sq-x", "project_id": str(PROJ), "choice": "plan"})
        assert await server._takeoff_summary_fingerprint(str(PROJ)) != before
    _run(db, steps)


def test_no_answer_yet_leaves_the_question_with_the_architect_and_another_size_can_be_given():
    db = _db()
    first, second = _as(db, "admin"), _as(db, "pm")
    db.users.docs[-1].update(name="Bob B", full_name="Bob B")

    async def steps(c):
        (q,) = _mine(await c.get(BASE, headers=first))
        one = f"{BASE}/{q['group_id']}/{q['spot_id']}/answer"

        async def say(who, verdict, x):
            return await c.post(one, headers=who, json={"verdict": verdict, "shown": x["shown"], "seen": x["seen"]})
        assert (await say(first, "other:33.5", q)).status_code == 422           # a size on neither sheet is only the architect's to give
        assert (await say(first, "architect", q)).status_code == 200
        (waits,) = _mine(await c.get(BASE, headers=second))
        assert [x["text"] for x in waits["choices"]][-2:] == ["Ask the architect again", "No answer yet"]
        kept = await say(second, "not_sure", waits)
        assert kept.status_code == 200 and kept.json()["picked"] == "architect" and kept.json()["seen"] == waits["seen"], kept.text[:300]
        (stored,) = db[sq.COLLECTION].docs
        assert stored["choice"] == "architect" and stored["answered_by_name"] == "Ann A"
        assert (await say(second, "other:9", waits)).status_code == 422
        gave = await say(second, "other:33.5", waits)
        assert gave.status_code == 200 and gave.json()["answer"] == "yes" and gave.json()["picked"] == "other:33.5", gave.text[:300]
        (stored,) = db[sq.COLLECTION].docs
        assert stored["said"] == "2'-9 1/2\"" and stored["asked_architect"]["answered_by_name"] == "Ann A" and stored["answered_by_name"] == "Bob B"
        (done,) = (await c.get(BASE, headers=first)).json()["answered_sizes"]
        assert "2'-9 1/2\"" in done["chosen"] and done["chosen"].endswith("This is what the architect answered") and done["from_architect"]
        (rec,) = await server._apply_person_counts(str(PROJ), [], [dict(d) for d in db[HEALTH].docs])
        assert "2'-9 1/2\"" in rec["detail"] and "architect" in rec["detail"] and "Bob B" in rec["detail"], rec["detail"]
    _run(db, steps)


def test_a_second_person_with_the_same_answer_is_told_that_it_is_saved():
    db = _db()
    first, second = _as(db, "admin"), _as(db, "pm")

    async def steps(c):
        (q,) = _mine(await c.get(BASE, headers=first))
        one, body = f"{BASE}/{q['group_id']}/{q['spot_id']}/answer", {"verdict": "schedule", "shown": q["shown"], "seen": q["seen"]}
        assert "words" not in (await c.post(one, headers=first, json=body)).json()
        same = await c.post(one, headers=second, json=body)
        assert same.status_code == 200 and same.json()["words"] == "Door type D-2: Ann A already chose 3'-2\". It is saved.", same.text[:300]
        assert len(db[sq.COLLECTION].docs) == 1
    _run(db, steps)


def test_the_closing_screen_is_told_which_types_nobody_was_asked_about():
    db = _db(*[_doubt(f"D-{n}", 10 - n) for n in range(1, 6)])
    admin = _as(db, "admin")

    async def steps(c):
        listed = (await c.get(BASE, headers=admin)).json()
        assert len([x for x in listed["questions"] if x["kind"] == "size"]) == 3
        assert listed["sizes_left_out"] == "2 more door types still have two sizes: D-4 and D-5. See the order list."
    _run(db, steps)


def test_a_size_comes_after_every_question_a_count_waits_for():
    """three door and window questions a set, all kinds together: a type's doors are counted whatever its size, so with one
    place left it goes to the width a count waits for, and the size is named on the order list"""
    from lib import plan_sheet_check as sc
    size = {"kind": sq.KIND, "group_id": "sq-1", "spot_id": "sq-1", "count": 40}
    width = [{"kind": "spot", "group_id": f"wq-{i}", "spot_id": f"wq-{i}", "count": i} for i in (1, 2, 3)]
    shown, _slots, left = sc.within_cap([size, *width], {}, lambda gid: "filed")
    assert [q["group_id"] for q in shown] == ["wq-1", "wq-2", "wq-3"] and left == [size]
    shown, _slots, left = sc.within_cap([size, *width[:2]], {}, lambda gid: "filed")
    assert [q["group_id"] for q in shown] == ["sq-1", "wq-1", "wq-2"] and not left
