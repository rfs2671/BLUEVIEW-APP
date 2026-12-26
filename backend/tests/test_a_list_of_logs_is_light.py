"""A list of logs does not send every picture in them, and a light copy can
never erase one.

THE COST. A record holds its pictures inline (~42 KB a signature, ~32 KB a small
photo, ~200 KB a full one), and the list route sent whole records: 8 MB for a
job's 186 orientations, 6 MB of today's photos and signatures to print "Filed"
or "Draft" on the CP's home.

THE DANGER. The orientation screen SAVES a row it got from its list, and a save
replaces `data` whole. With the picture left out of the list, assigning a man's
trade -- or signing him with no signal and sending it later -- would erase his
signature from a compliance record. So half of this file is about the write.

REQUESTS, NOT UNIT CALLS: server.app over ASGI, real middleware and JWT, only
the database replaced. The shared fake ignores projections, and what is
projected is the subject here, so inclusion projections are applied below.
"""

import asyncio
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import async_fake_mongo as fake  # noqa: E402
import server  # noqa: E402

CO_A, CO_B, PROJ = ObjectId(), ObjectId(), ObjectId()
SIGNED, UNSIGNED, DAILY, PRESHIFT = (ObjectId() for _ in range(4))
MARK = "data:image/png;base64," + "M" * 42_000
THUMB, FULL = "T" * 32_000, "F" * 200_000
TODAY = server.eastern_today()
NOW = datetime.now(timezone.utc).isoformat()
#: What the signature pad gives: the drawing as strokes, and no `data`.
INK = {"affirmed": True, "affirmedAt": NOW, "timestamp": NOW, "affirmedLang": "en",
       "signerName": "Casey Smith", "paths": [[{"x": i, "y": 7} for i in range(180)]]}


def _pick(doc, projection):
    """Mongo's inclusion projection, dotted paths through dicts only."""
    if not projection or not all(projection.values()):
        return doc
    out = {"_id": doc["_id"]}
    for path in projection:
        src, dst, parts = doc, out, path.split(".")
        for p in parts[:-1]:
            src = src.get(p) if isinstance(src, dict) else None
            if not isinstance(src, dict):
                break
            dst = dst.setdefault(p, {})
        if isinstance(src, dict) and parts[-1] in src:
            dst[parts[-1]] = src[parts[-1]]
    return out


class _Collection(fake.AsyncFakeCollection):
    def find(self, flt=None, projection=None, **kw):
        cur = super().find(flt, projection, **kw)
        cur._docs = [_pick(d, projection) for d in cur._docs]
        return cur


def _orientation(_id, name, worker_id, mark, status="draft", trade=""):
    return {"_id": _id, "log_type": "subcontractor_orientation", "status": status,
            "data": {"worker_id": worker_id, "worker_name": name, "worker_trade": trade,
                     "checklist": {"hard_hats": True}, "worker_signature": mark}}


def _seed():
    db = fake.AsyncFakeDB()
    logs = _Collection("logbooks")
    now = datetime.now(timezone.utc)
    rows = [
        _orientation(SIGNED, "Ana Ruiz", "w-1", MARK),
        _orientation(UNSIGNED, "Bo Lee", "w-2", None),
        {"_id": DAILY, "log_type": "daily_jobsite", "status": "draft", "data": {
            "weather": "Clear", "activities": [{"activity_id": "a1", "company": "Sub", "photos": [
                {"photo_id": "p1", "thumb_r2_key": "t/1", "thumb_base64": THUMB, "base64": FULL},
                {"photo_id": "p2", "original_r2_key": "o/2"}]}]}},
        {"_id": PRESHIFT, "log_type": "preshift_signin", "status": "submitted", "is_locked": True,
         "data": {"workers": [{"name": "Ana Ruiz", "worker_signature": MARK},
                              {"name": "Bo Lee", "worker_signature": None}]}},
    ]
    for r in rows:
        logs.docs.append({"project_id": str(PROJ), "company_id": str(CO_A), "date": TODAY,
                          "cp_signature": None, "is_deleted": False,
                          "created_at": now, "updated_at": now, **r})
    db.projects.docs.append({"_id": PROJ, "company_id": str(CO_A), "name": "Tower",
                             "status": "active", "is_deleted": False})
    for co in (CO_A, CO_B):
        db.companies.docs.append({"_id": co, "name": "GC", "is_deleted": False})
    for who, co, assigned in (("ours", CO_A, [str(PROJ)]), ("theirs", CO_B, [])):
        db.users.docs.append({"_id": ObjectId(), "email": f"{who}@light.test", "name": "Casey Smith",
                              "full_name": "Casey Smith", "role": "cp", "company_id": str(co),
                              "assigned_projects": assigned, "account_status": "approved",
                              "is_deleted": False})
    db.workers.docs.append({"_id": ObjectId("6b0000000000000000000001"), "name": "Ana Ruiz",
                            "signature": MARK, "is_deleted": False})
    db.checkins.docs.append({"_id": ObjectId(), "project_id": str(PROJ), "company_id": str(CO_A),
                             "worker_id": "6b0000000000000000000001", "worker_name": "Ana Ruiz",
                             "check_in_time": now, "status": "checked_in", "is_deleted": False})
    return db, logs


class _Db:
    """The fake db, with `logbooks` being the collection that projects."""

    def __init__(self, inner, logs):
        self._inner, self._logs = inner, logs

    def __getattr__(self, name):
        return self._logs if name == "logbooks" else getattr(self._inner, name)

    def __getitem__(self, name):
        return self._logs if name == "logbooks" else self._inner[name]


def call(*requests, who="ours", change=None):
    """Each (method, path, body) in order as `who`; (replies, stored logs).
    `change(rows by id)` edits what is stored before the first request."""
    inner, logs = _seed()
    if change:
        change({d["_id"]: d for d in logs.docs})

    async def go():
        user = next(u for u in inner.users.docs if u["email"].startswith(who))
        token = server.create_token(str(user["_id"]), user["email"], "cp")
        out = []
        with patch.object(server, "db", _Db(inner, logs)):
            transport = httpx.ASGITransport(app=server.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
                for method, path, body in requests:
                    out.append(await c.request(method, path, json=body,
                                               headers={"Authorization": f"Bearer {token}"}))
                await asyncio.sleep(0)
        return out
    replies = asyncio.run(go())
    return replies, {d["_id"]: d for d in logs.docs}


LIST = f"/api/logbooks/project/{PROJ}"


def get(path, **k):
    (r,), _ = call(("GET", path, None), **k)
    return r


class WhatAnInstalledAppAsksForIsUnchanged(unittest.TestCase):
    """No `view` is what every app already on a phone sends."""

    def test_the_list_still_carries_whole_records(self):
        items = {i["id"]: i for i in get(LIST).json()["items"]}
        _, logs = _seed()
        for doc in logs.docs:
            self.assertEqual(items[str(doc["_id"])]["data"], doc["data"])

    def test_one_record_is_still_whole(self):
        self.assertEqual(get(f"/api/logbooks/{SIGNED}").json()["data"]["worker_signature"], MARK)

    def test_the_roster_still_carries_the_marks(self):
        rows = get(LIST + "/checkins-today").json()
        self.assertEqual([r["worker_signature"] for r in rows], [MARK])
        self.assertNotIn("worker_signature_deferred", rows[0])


class TheHomeIsSentStatesAndNothingElse(unittest.TestCase):

    def test_no_content_and_no_pictures(self):
        r = get(LIST + f"?date={TODAY}&view=index")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["items"]), 4)
        self.assertLess(len(r.content), 4000)
        for item in r.json()["items"]:
            self.assertLessEqual(set(item.get("data") or {}), {"worker_id", "worker_name"})

    def test_it_lists_the_same_records_in_the_same_state(self):
        replies, _ = call(("GET", LIST, None), ("GET", LIST + "?view=index", None))
        whole, light = (r.json() for r in replies)
        keys = ("id", "log_type", "status", "is_locked", "date", "created_at")
        self.assertEqual([[i.get(k) for k in keys] for i in light["items"]],
                         [[i.get(k) for k in keys] for i in whole["items"]])
        self.assertEqual(light["total"], whole["total"])

    def test_a_misspelt_view_is_refused(self):
        self.assertEqual(get(LIST + "?view=indx").status_code, 400)
        self.assertEqual(get(f"/api/logbooks/{DAILY}?view=indx").status_code, 400)


class TheListIsWholeRecordsWithoutPictures(unittest.TestCase):

    def setUp(self):
        self.r = get(LIST + "?view=text")
        self.items = {i["id"]: i for i in self.r.json()["items"]}

    def test_not_one_picture_is_sent(self):
        for blob in (MARK, THUMB, FULL):
            self.assertNotIn(blob, self.r.text)

    def test_nor_the_competent_persons_drawing(self):
        """Never drawn in a list, and ~9 KB for each signed man."""
        def signed(rows):
            rows[SIGNED].update(cp_signature=dict(INK), status="submitted")
            rows[UNSIGNED].update(cp_signature={"affirmed": True})
        for path in (LIST + "?view=text&log_type=subcontractor_orientation", f"/api/logbooks/{SIGNED}?view=text"):
            body = get(path, change=signed).json()
            rows = {i["id"]: i["cp_signature"] for i in body.get("items", [body])}
            self.assertEqual(rows[str(SIGNED)], {**{k: v for k, v in INK.items() if k != "paths"}, "paths_deferred": True})
            if len(rows) > 1:
                self.assertEqual(rows[str(UNSIGNED)], {"affirmed": True})
        self.assertEqual(get(f"/api/logbooks/{SIGNED}", change=signed).json()["cp_signature"], INK)

    def test_a_man_who_signed_is_told_apart_from_one_who_did_not(self):
        signed = self.items[str(SIGNED)]["data"]
        self.assertTrue(signed["worker_signature_deferred"])
        unsigned = self.items[str(UNSIGNED)]["data"]
        self.assertIsNone(unsigned["worker_signature"])
        self.assertNotIn("worker_signature_deferred", unsigned)
        ana, bo = self.items[str(PRESHIFT)]["data"]["workers"]
        self.assertTrue(ana["worker_signature_deferred"])
        self.assertNotIn("worker_signature_deferred", bo)

    def test_every_word_is_still_there(self):
        _, logs = _seed()
        for doc in logs.docs:
            want, got = doc["data"], self.items[str(doc["_id"])]["data"]
            for key in want:
                if key not in ("worker_signature", "activities", "workers"):
                    self.assertEqual(got[key], want[key])
        photos = self.items[str(DAILY)]["data"]["activities"][0]["photos"]
        self.assertEqual(photos, [
            {"photo_id": "p1", "thumb_r2_key": "t/1",
             "thumb_base64_deferred": True, "base64_deferred": True},
            {"photo_id": "p2", "original_r2_key": "o/2"}])

    def test_one_record_the_same_way(self):
        self.assertEqual(get(f"/api/logbooks/{DAILY}?view=text").json()["data"],
                         self.items[str(DAILY)]["data"])


class ALightReadOpensNoDoor(unittest.TestCase):

    def test_another_company_gets_nothing(self):
        for path in (LIST + "?view=index", LIST + "?view=text",
                     f"/api/logbooks/{SIGNED}?view=text"):
            r = get(path, who="theirs")
            self.assertIn(r.status_code, (403, 404), path)
            self.assertNotIn("Ana", r.text)


class ALightCopyNeverErasesASignature(unittest.TestCase):

    def light_row(self, **k):
        items = get(LIST + "?log_type=subcontractor_orientation&view=text", **k).json()["items"]
        return next(i for i in items if i["id"] == str(SIGNED))["data"]

    def signed_later(self, data):
        """What the phone sends once it has signal again: no record id."""
        return ("POST", "/api/logbooks", {
            "project_id": str(PROJ), "log_type": "subcontractor_orientation", "date": TODAY,
            "data": {**data, "worker_trade": "Carpentry"},
            "cp_signature": {"affirmed": True, "affirmedAt": datetime.now(timezone.utc).isoformat(),
                             "signerName": "Casey Smith"},
            "cp_name": "Casey Smith", "status": "submitted"})

    def test_assigning_a_trade_keeps_his_signature(self):
        data = {**self.light_row(), "worker_trade": "Carpentry"}
        (r,), stored = call(("PUT", f"/api/logbooks/{SIGNED}", {"data": data, "status": "draft"}))
        self.assertEqual(r.status_code, 200, r.text)
        got = stored[SIGNED]["data"]
        self.assertEqual(got["worker_trade"], "Carpentry")
        self.assertEqual(got["worker_signature"], MARK)
        self.assertNotIn("worker_signature_deferred", got)

    def test_signing_with_no_signal_and_sending_it_later_keeps_it(self):
        """The queued draft has no server id, so it goes out as a POST and the
        server finds the man's record by his worker id."""
        (r,), stored = call(self.signed_later(self.light_row()))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(stored), 4, "the man must not get a second record")
        self.assertEqual(stored[SIGNED]["status"], "submitted")
        self.assertEqual(stored[SIGNED]["data"]["worker_signature"], MARK)
        self.assertNotIn("worker_signature_deferred", stored[SIGNED]["data"])

    def late(self, **data):
        """Typed on another phone with no signal, sent later with no signature."""
        return ("POST", "/api/logbooks", {
            "project_id": str(PROJ), "log_type": "subcontractor_orientation", "date": TODAY,
            "data": {**self.light_row(), **data}, "cp_signature": None, "status": "draft"})

    @staticmethod
    def signed(rows):
        rows[SIGNED].update(cp_signature=dict(INK), cp_name="Casey Smith")
        rows[SIGNED]["data"]["worker_trade"] = "Paint"

    def test_a_late_trade_keeps_the_competent_persons_mark_but_not_his_word(self):
        """The mark was made over another trade: it stays on the record, and
        nobody files the new one under it. The same rule as a PUT."""
        submit = ("PUT", f"/api/logbooks/{SIGNED}", {"status": "submitted"})
        (r, filed), stored = call(self.late(worker_trade="Carpentry"), submit, change=self.signed)
        self.assertEqual(r.status_code, 200, r.text)
        row = stored[SIGNED]
        self.assertEqual((row["cp_name"], row["data"]["worker_trade"]), ("Casey Smith", "Carpentry"))
        self.assertEqual(row["cp_signature"]["paths"], INK["paths"])
        self.assertIs(row["cp_signature"]["affirmed"], False)
        self.assertEqual(row["cp_signature"]["affirmation_cleared_reason"], "data_changed_after_signature")
        self.assertEqual((filed.status_code, filed.json()["detail"]["code"]), (400, "SUBMIT_MISSING_CP_SIGNATURE"))
        self.assertEqual(row["status"], "draft")

        put = ("PUT", f"/api/logbooks/{SIGNED}", {"status": "draft", "data": {**self.light_row(), "worker_trade": "Carpentry"}})
        _, by_put = call(put, change=self.signed)
        strip = lambda sig: {k: v for k, v in sig.items() if k != "affirmation_cleared_at"}
        self.assertEqual(strip(by_put[SIGNED]["cp_signature"]), strip(row["cp_signature"]))

    def test_a_late_save_that_changes_nothing_leaves_the_mark_as_it_is(self):
        (r,), stored = call(self.late(worker_trade="Paint"), change=self.signed)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(stored[SIGNED]["cp_signature"], INK)

    def test_a_new_signature_still_replaces_the_old_one(self):
        new = MARK + "NEW"
        data = {**self.light_row(), "worker_signature": new}
        _, stored = call(("PUT", f"/api/logbooks/{SIGNED}", {"data": data, "status": "draft"}))
        self.assertEqual(stored[SIGNED]["data"]["worker_signature"], new)

    def new_record(self, stored):
        row, = [d for k, d in stored.items() if k not in (SIGNED, UNSIGNED, DAILY, PRESHIFT)]
        return row

    def test_his_record_was_deleted_while_the_phone_had_no_signal(self):
        """The save makes a NEW record, and his signature is on it."""
        def deleted(rows):
            rows[SIGNED]["is_deleted"] = True
        (r,), stored = call(self.signed_later(self.light_row()), change=deleted)
        self.assertEqual(r.status_code, 200, r.text)
        new = self.new_record(stored)
        self.assertEqual((new["status"], new["data"]["worker_signature"]), ("submitted", MARK))
        self.assertNotIn("worker_signature_deferred", new["data"])

    def test_a_record_with_no_worker_id(self):
        def odd(rows):
            del rows[SIGNED]["data"]["worker_id"]
        (r,), stored = call(self.signed_later(self.light_row(change=odd)), change=odd)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.new_record(stored)["data"]["worker_signature"], MARK)

    def refused(self, request, change=None):
        """409, and every stored record is as it was."""
        _, before = call(change=change)
        (r,), after = call(request, change=change)
        self.assertEqual((r.status_code, r.json()["detail"]), (409, {"code": "LIGHT_COPY_NOT_SAVED"}))
        strip = lambda rows: {k: {f: v for f, v in d.items() if not f.endswith("_at")} for k, d in rows.items()}
        self.assertEqual(strip(after), strip(before))

    def test_a_signature_that_cannot_be_found_is_never_dropped_in_silence(self):
        light = self.light_row()

        def gone(rows):
            rows[SIGNED].update(is_deleted=True)
            rows[SIGNED]["data"]["worker_signature"] = None
        self.refused(self.signed_later(light), change=gone)
        self.refused(("PUT", f"/api/logbooks/{UNSIGNED}", {"status": "draft", "data": {
            "worker_id": "w-2", "worker_name": "Bo Lee", "worker_signature_deferred": True}}))

    def test_one_mans_signature_never_goes_under_another_name(self):
        flag = self.light_row()["worker_signature_deferred"]
        self.refused(("PUT", f"/api/logbooks/{UNSIGNED}", {"status": "draft", "data": {
            "worker_id": "w-2", "worker_name": "Bo Lee", "worker_signature_deferred": flag}}))

    def test_nor_from_another_job_or_company(self):
        light = self.light_row()
        for field in ("project_id", "company_id"):
            def elsewhere(rows):
                rows[SIGNED].update(is_deleted=True, **{field: str(CO_B)})
            self.refused(self.signed_later(light), change=elsewhere)

    def test_the_same_save_sent_twice_is_answered_twice(self):
        """The first answer was lost on the way. The second try hears what the
        first would have heard, and the record is not touched."""
        data = {**self.light_row(), "worker_trade": "Carpentry"}
        body = {"data": data, "cp_signature": INK, "cp_name": "Casey Smith", "status": "submitted"}
        post = ("POST", "/api/logbooks", {
            "project_id": str(PROJ), "log_type": "subcontractor_orientation", "date": TODAY, **body})
        put = ("PUT", f"/api/logbooks/{SIGNED}", body)
        for first in (post, put):
            _, once = call(first)
            replies, stored = call(first, post, put)
            self.assertEqual([r.status_code for r in replies], [200] * 3, replies[-1].text)
            self.assertEqual({r.json()["id"] for r in replies}, {str(SIGNED)})
            self.assertEqual(len(stored), 4)
            strip = lambda d: {k: v for k, v in d.items() if not k.endswith("_at") and k not in ("cp_signature", "signed_by", "finalized_by")}
            self.assertEqual(strip(stored[SIGNED]), strip(once[SIGNED]))
            self.assertEqual({r.json()["cp_signature"]["affirmed_received_at"] for r in replies},
                             {stored[SIGNED]["cp_signature"]["affirmed_received_at"]})

    def test_anything_else_sent_to_a_filed_record_is_still_refused(self):
        data = {**self.light_row(), "worker_trade": "Carpentry"}
        body = {"data": data, "cp_signature": INK, "cp_name": "Casey Smith", "status": "submitted"}
        first = ("PUT", f"/api/logbooks/{SIGNED}", body)
        for other in ({"data": {**data, "worker_trade": "Steel"}}, {"cp_name": "Pat Jones"}, {"status": "draft"},
                      {"cp_signature": {**INK, "affirmedAt": "2026-01-01T00:00:00Z"}},
                      {"cp_signature": {**INK, "affirmed": False}}, {"cp_signature": None}):
            again = {**body, **other}
            replies, stored = call(first, ("PUT", f"/api/logbooks/{SIGNED}", again), ("POST", "/api/logbooks", {
                "project_id": str(PROJ), "log_type": "subcontractor_orientation", "date": TODAY, **again}))
            self.assertNotIn(200, [r.status_code for r in replies[1:]], other)
            self.assertEqual(stored[SIGNED]["data"]["worker_trade"], "Carpentry")

    def test_a_competent_persons_drawing_left_out_is_never_lost(self):
        """A light copy of his mark sent back: the drawing is put back, and on
        a record that does not hold it the save is refused."""
        r = get(LIST + "?log_type=subcontractor_orientation&view=text", change=self.signed)
        light = next(i for i in r.json()["items"] if i["id"] == str(SIGNED))["cp_signature"]
        self.assertNotIn("paths", light)
        for where, status in ((SIGNED, 200), (UNSIGNED, 409)):
            (r,), stored = call(("PUT", f"/api/logbooks/{where}", {"cp_signature": light, "status": "draft"}), change=self.signed)
            self.assertEqual(r.status_code, status, r.text)
            self.assertEqual((stored[SIGNED]["cp_signature"]["paths"], stored[UNSIGNED]["cp_signature"]), (INK["paths"], None))
            self.assertNotIn("paths_deferred", stored[SIGNED]["cp_signature"])

    def test_a_filed_record_still_says_it_is_filed(self):
        """The app acts on these two answers; the light copy must not hide them."""
        for state, status in (({"status": "submitted", "is_locked": True}, 423), ({"status": "submitted"}, 409)):
            def filed(rows):
                rows[SIGNED].update(state)
                rows[SIGNED]["data"]["worker_signature"] = None
            data = self.light_row()
            for request in (self.signed_later(data),
                            ("PUT", f"/api/logbooks/{SIGNED}", {"data": data, "status": "submitted"})):
                (r,), _ = call(request, change=filed)
                self.assertEqual(r.status_code, status, r.text)
                if status == 409:
                    self.assertEqual(r.json()["detail"]["code"], "FILED_LOG_DATA_IMMUTABLE")

    def test_a_light_copy_of_photos_is_refused_and_nothing_is_lost(self):
        light = get(f"/api/logbooks/{DAILY}?view=text").json()["data"]
        (r,), stored = call(("PUT", f"/api/logbooks/{DAILY}", {"data": light, "status": "draft"}))
        self.assertEqual((r.status_code, r.json()["detail"]), (409, {"code": "LIGHT_COPY_NOT_SAVED"}))
        self.assertEqual(stored[DAILY]["data"]["activities"][0]["photos"][0]["base64"], FULL)

    def test_an_ordinary_save_is_untouched(self):
        whole = get(f"/api/logbooks/{DAILY}").json()["data"]
        (r,), stored = call(("PUT", f"/api/logbooks/{DAILY}",
                             {"data": {**whole, "weather": "Rain"}, "status": "draft"}))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(stored[DAILY]["data"]["weather"], "Rain")
        self.assertEqual(stored[DAILY]["data"]["activities"][0]["photos"][0]["base64"], FULL)


class TheRosterWithoutMarks(unittest.TestCase):

    def test_the_mark_is_left_out_and_said_to_be(self):
        r = get(LIST + "/checkins-today?envelope=1&signatures=0")
        row, = r.json()["workers"]
        self.assertEqual((row["worker_name"], row["worker_signature"]), ("Ana Ruiz", None))
        self.assertTrue(row["worker_signature_deferred"])
        self.assertNotIn(MARK, r.text)


if __name__ == "__main__":
    unittest.main()
