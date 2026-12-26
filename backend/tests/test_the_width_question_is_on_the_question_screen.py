"""The "about W" doors are asked through the question screen's own routes: listed, pictured, answered, and the answer
reaches the evidence the takeoff reads. Through the real app (middleware, real JWT, the routes' own dependencies);
only the database, the PDF fetch and the page renderer are replaced.
Run alone: python -m pytest tests/test_the_width_question_is_on_the_question_screen.py"""
from __future__ import annotations

import asyncio
import io
import os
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
from PIL import Image  # noqa: E402

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_width_questions as wq  # noqa: E402
from lib.plan_set_health import COLLECTION as HEALTH  # noqa: E402

CO, PROJ = "co-width", ObjectId()


def _png() -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (30, 20), (250, 204, 21)).save(b, "PNG")
    return b.getvalue()


class _Page:
    def close(self):
        pass


def _db():
    db = AsyncFakeDB()
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "T", "status": "active", "is_deleted": False})
    db[HEALTH].docs.append({
        "_id": "h1", "project_id": str(PROJ), "record_type": "set_health", "kind": wq.ITEMS, "class": "untagged",
        "kind_of": "door", "sheet": "A-101", "track": "filed", "count": 2, "counted": False, "confirm_width_in": 36,
        "leaves": 1, "subject": 'about 36" doors, from the drawing', "detail": "d",
        "places": [[10.0, 10.0, 50.0, 30.0], [110.0, 10.0, 150.0, 30.0]]})
    return db


def _as(db, role):
    uid = ObjectId()
    db.users.docs.append({"_id": uid, "email": f"{uid}@w.test", "name": "a", "full_name": "Ann A", "company_id": CO,
                          "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False,
                          "password": "x", "role": role})
    return {"Authorization": "Bearer " + server.create_token(str(uid), f"{uid}@w.test", role, company_id=CO)}


def _run(db, steps):
    async def current(_pid):
        return [], {("filed", "A-101"): {"page_number": 1, "file_id": "f1", "file_hash": "h"}}, {}

    async def pdf(*a, **k):
        return "unused.pdf"

    async def nothing(*a, **k):
        return [], False

    async def go():
        with patch.object(server, "db", db), patch.object(server, "_spot_current_items", current), \
                patch.object(server, "_spot_pdf", pdf), patch.object(server, "_sheet_checks_now", nothing), \
                patch("lib.plan_page.open_page", lambda *a, **k: _Page()), \
                patch.object(wq, "render_place", lambda pg, box, **kw: _png()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await steps(c)
    return asyncio.run(go())


def test_a_width_is_listed_pictured_answered_and_counted():
    db = _db()
    admin = _as(db, "admin")
    base = f"/api/projects/{PROJ}/spot-questions"

    async def steps(c):
        listed = await c.get(base, headers=admin)
        assert listed.status_code == 200, listed.text[:300]
        (q,) = [x for x in listed.json()["questions"] if x["group_id"].startswith(wq.PREFIX)]
        assert q["count"] == 2 and listed.json()["state"] == "ready" and q["of"] == 1
        pic = await c.get(f"{base}/{q['group_id']}/{q['spot_id']}/crop", headers=admin)
        assert pic.status_code == 200 and pic.json()["image"].startswith("data:image/png;base64,"), pic.text[:300]
        url = f"{base}/{q['group_id']}/{q['spot_id']}/answer"
        stale = await c.post(url, headers=admin, json={"verdict": q["verdicts"]["yes"], "shown": "x", "seen": q["seen"]})
        assert stale.status_code == 409
        body = {"verdict": q["verdicts"]["yes"], "shown": q["shown"], "seen": q["seen"]}
        said = await c.post(url, headers=admin, json=body)
        assert said.status_code == 200 and said.json()["answer"] == "yes", said.text[:300]
        again = await c.post(url, headers=admin, json=body)           # the screen loaded before that answer
        assert again.status_code == 409
        after = await c.get(base, headers=admin)
        assert not [x for x in after.json()["questions"] if x["group_id"] == q["group_id"]]
        records = await server._apply_person_counts(str(PROJ), [], [dict(d) for d in db[HEALTH].docs])
        (item,) = [r for r in records if r.get("kind") == wq.ITEMS]
        assert item["counted"] and item["subject"] == '36" doors' and item["count"] == 2
        assert "Ann A" in item["detail"]
    _run(db, steps)


def test_a_superintendent_neither_sees_the_picture_nor_answers():
    db = _db()
    sup = _as(db, "superintendent")
    gid = wq.every(str(PROJ), db[HEALTH].docs)[0]["group_id"]
    base = f"/api/projects/{PROJ}/spot-questions/{gid}/{gid}"

    async def steps(c):
        assert (await c.get(f"{base}/crop", headers=sup)).status_code == 403
        assert (await c.post(f"{base}/answer", headers=sup, json={"verdict": "width_is_right"})).status_code == 403
    _run(db, steps)


def test_widths_and_the_other_door_questions_are_three_a_set_together():
    """four widths and a tag nobody could place: at most three questions in all, the rest are said not to be asked, and an
    answer never brings up a new one"""
    from lib import plan_spot_questions as psq
    db = _db()
    first = db[HEALTH].docs[0]
    for i, w in enumerate((30, 28, 24), 2):
        db[HEALTH].docs.append(dict(first, _id=f"h{i}", confirm_width_in=w, count=1, subject=f'about {w}" doors, from the drawing',
                                    places=[[10.0, 60.0 * i, 50.0, 60.0 * i + 20]]))
    admin = _as(db, "admin")
    page = {"file_hash": "h", "file_id": "f1", "file_name": "a.pdf", "page_number": 1, "sheet_title": "1ST FLOOR PLAN"}
    item = {"kind": psq.KIND, "sheet": "A-101", "subject": "D9", "track": "filed", "detail": "(1 tag symbol(s) read, 2 printed outside tables"}
    db[HEALTH].docs.append({**item, "_id": "r1", "project_id": str(PROJ)})
    db[psq.COLLECTION].docs.append(psq.build_group(str(PROJ), item, page, "DOOR", {
        "read": [{"x": 10, "y": 10, "box": [5, 5, 15, 15], "shape": "circle"}], "unseated": [(50, 50)]}, company_id=CO,
        now=server.datetime.now(server.timezone.utc)))
    base = f"/api/projects/{PROJ}/spot-questions"

    async def steps(c):
        def of(d):
            return [q for q in d["questions"] if q.get("answer") not in ("yes", "no")]
        d = (await c.get(base, headers=admin)).json()
        qs = of(d)
        # the tag, the widest-spread width, and the third is kept for the one look at the floor that follows the tag's place
        assert len(qs) == 2 and [q["tag"] for q in qs] == ["D9", '36"'], [(q["kind"], q["tag"]) for q in qs]
        shown = {q["group_id"] for q in qs}
        wide = [q for q in qs if q["group_id"].startswith(wq.PREFIX)]
        assert wide and wide[0]["count"] == 2, "the width with the most doors is asked first"
        left = [n for n in d["summary"]["not_asked"] if n["tag"].endswith('"')]
        # (a set never makes more than three width questions: the fourth width is a named line of the takeoff)
        assert len(left) == wq.MAX_PER_SET - len(wide), d["summary"]["not_asked"]
        q = wide[0]
        r = await c.post(f"{base}/{q['group_id']}/{q['spot_id']}/answer", headers=admin,
                         json={"verdict": q["verdicts"]["yes"], "shown": q["shown"], "seen": q["seen"]})
        assert r.status_code == 200, r.text[:300]
        after = {x["group_id"] for x in of((await c.get(base, headers=admin)).json())}
        assert after == shown - {q["group_id"]}
    _run(db, steps)
