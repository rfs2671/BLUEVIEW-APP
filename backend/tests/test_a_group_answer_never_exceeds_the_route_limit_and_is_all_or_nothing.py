"""Codex review of #1136, findings 3 and 4.

4. The list may only offer a group question the answer route accepts (2 to 60 members): 65 places that look the same
   are two questions, not one the route refuses with 422.
3. A group answer that cannot be written to EVERY group is written to none: when a later group's compare-and-set
   fails, the earlier groups are put back, over the real server.app (real JWT and middleware, fake db).
Synthetic fixtures only."""
import asyncio
import copy
import sys
from pathlib import Path
from unittest.mock import patch

import httpx
from bson import ObjectId

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_spot_questions as Q  # noqa: E402
import test_questions_ask_once as T  # noqa: E402

CO, PROJ = "co-grp", ObjectId()


def _many(n):
    base = T._group(3, tag="D36", places=((900.0, 300.0),), looks=[Q.look_of(T._detail(0, 0), 0, 0)])
    gs = []
    for i in range(n):
        g = copy.deepcopy(base)
        g["_id"] = f"g{i:03d}"
        g["sheet_number"] = f"A-{200 + i}.00"
        g["spots"] = [dict(sp, id=f"s{i:03d}") for sp in g["spots"]]
        g["project_id"] = str(PROJ)
        gs.append(g)
    return gs


def test_65_places_that_look_alike_are_never_one_question_over_the_limit():
    gs = _many(65)
    clusters = Q.spot_clusters(gs)
    assert clusters and all(2 <= len(c) <= 60 for c in clusters), [len(c) for c in clusters]
    assert sum(len(c) for c in clusters) == 65, "a place was lost in the split"


def test_a_group_of_exactly_61_splits_into_two_real_groups():
    assert [len(c) for c in Q.split_to_limit(list(range(61)))] == [31, 30]
    assert [len(c) for c in Q.split_to_limit(list(range(60)))] == [60]


def _post(db, members, role="admin"):
    uid = ObjectId()
    db.users.docs.append({"_id": uid, "email": "a@grp.test", "name": "a", "full_name": "A", "company_id": CO,
                          "assigned_projects": [str(PROJ)], "account_status": "approved", "is_deleted": False,
                          "password": "x", "role": role})
    db.projects.docs.append({"_id": PROJ, "company_id": CO, "name": "T", "status": "active", "is_deleted": False})
    tok = server.create_token(str(uid), "a@grp.test", role, company_id=CO)

    async def noop(*a, **k):
        return None

    async def go():
        with patch.object(server, "db", db), patch.object(server, "audit_log", noop):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                return await c.post(f"/api/projects/{PROJ}/spot-questions/answer-many",
                                    json={"shown": Q.shown_hash(*(Q.posted_kind({d["_id"]: d for d in db[Q.COLLECTION].docs}, members, many=True)
                                                        or ("same:plain", []))),
                                          "members": [dict(m, verdict="tag") for m in members]},
                                    headers={"Authorization": f"Bearer {tok}"})
    return asyncio.run(go())


class _RacingCollection:
    """The real fake collection, except that just before the write to `victim` another request changes it."""
    def __init__(self, inner, victim):
        self._i, self._v = inner, victim

    def __getattr__(self, name):
        return getattr(self._i, name)

    async def update_one(self, flt, upd, *a, **k):
        if flt.get("_id") == self._v and "$set" in upd and "spots" in upd["$set"]:
            for d in self._i.docs:
                if d["_id"] == self._v:
                    self._n = getattr(self, "_n", 0) + 1       # somebody keeps writing: every try finds a newer stamp
                    d["updated_at"] = f"changed-by-someone-else-{self._n}"
        return await self._i.update_one(flt, upd, *a, **k)


def test_a_later_group_failing_leaves_no_group_changed():
    db = AsyncFakeDB()
    gs = _many(2)
    for g in gs:
        db[Q.COLLECTION].docs.append(copy.deepcopy(g))
    db._c[Q.COLLECTION] = _RacingCollection(db[Q.COLLECTION], gs[1]["_id"])
    members = [{"group_id": g["_id"], "spot_id": g["spots"][0]["id"]} for g in gs]
    r = _post(db, members)
    assert r.status_code == 409, r.text[:200]
    first = next(d for d in db._c[Q.COLLECTION].docs if d["_id"] == gs[0]["_id"])
    assert first["spots"][0]["answer"] is None, "a failed answer was partly saved"
    assert first["updated_at"] == gs[0]["updated_at"]


def test_when_every_write_succeeds_every_group_is_answered():
    db = AsyncFakeDB()
    gs = _many(2)
    for g in gs:
        db[Q.COLLECTION].docs.append(copy.deepcopy(g))
    members = [{"group_id": g["_id"], "spot_id": g["spots"][0]["id"]} for g in gs]
    r = _post(db, members)
    assert r.status_code == 200, r.text[:200]
    assert all(d["spots"][0]["answer"] == "yes" for d in db[Q.COLLECTION].docs)
