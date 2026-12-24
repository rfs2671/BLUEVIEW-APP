"""A GROUP'S ASSISTANT ANSWERS FOR ITS OWN JOB.

Driven through server.app (real middleware, dependencies and JWT) and through
the inbound message processor, with an in-memory database and two invented
companies. Only the database, the model, and the WhatsApp vendor are replaced.

  - in a group, the people the assistant names are people on that job;
  - linking a group to a job takes the same access as opening the job;
  - a link code belongs to the first group that posts it;
  - what was said under one job is not read back under another;
  - a direct chat's history follows what the person can open now.
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import httpx  # noqa: E402
from bson import ObjectId  # noqa: E402

import server  # noqa: E402
import async_fake_mongo as afm  # noqa: E402


class _Coll(afm.AsyncFakeCollection):
    async def update_one(self, flt, update, upsert=False, **kw):
        r = await super().update_one(flt, update)
        if not r.matched_count and upsert:
            d = {k: v for k, v in flt.items()
                 if not k.startswith("$") and not isinstance(v, dict)}
            d.update(update.get("$setOnInsert") or {})
            d.update(update.get("$set") or {})
            await self.insert_one(d)
        return r

    async def delete_one(self, flt, **kw):
        for d in self.docs:
            if afm.matches(d, flt):
                self.docs.remove(d)
                return afm._Result(deleted_count=1)
        return afm._Result(deleted_count=0)

    async def find_one_and_update(self, flt, update, **kw):
        d = await self.find_one(flt)
        if d:
            await self.update_one({"_id": d["_id"]}, update)
        return d

    async def estimated_document_count(self):
        return len(self.docs)


class _DB(afm.AsyncFakeDB):
    def __getitem__(self, name):
        if name not in self._c:
            self._c[name] = _Coll(name)
        return self._c[name]


class _Resp:
    status_code = 200

    def __init__(self, body):
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body

    def raise_for_status(self):
        pass


CA, CB = str(ObjectId()), str(ObjectId())
A1, A2, B1 = str(ObjectId()), str(ObjectId()), str(ObjectId())
ADMIN, CP, SUPER, PM, BADMIN = (str(ObjectId()) for _ in range(5))
G1, G2 = "120363000000000001@g.us", "120363000000000002@g.us"
MEMBER = "15550007777"
PM_PHONE = "15550100003"
PM_CHAT = PM_PHONE + "@c.us"
A1_NAME, A2_NAME = "1 Alder St", "2 Birch Ave"
NO_JOB = str(ObjectId())


class _Base(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.db = d = _DB()
        self.sent, self.offered, self.tool_call = [], [], None
        self.now = datetime.now(timezone.utc)
        self.n = 0
        test = self

        class Http:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, url, json=None, **k):
                if json and "messages" in json and "tools" in json:
                    return _Resp({"choices": [{"message": test._model(json)}]})
                return _Resp({"choices": [{"message": {"content": "NOREPLY"}}],
                              "data": {}})

            async def get(self, *a, **k):
                return _Resp({})

        async def send(chat, text, *a, **k):
            test.sent.append((chat, text))
            return {"sent": True}

        async def noop(*a, **k):
            return None

        for name, value in (("db", d), ("ServerHttpClient", Http),
                            ("send_whatsapp_message", send),
                            ("_react_to_message", noop), ("LLM_API_KEY", "test")):
            if name == "send_whatsapp_message":
                self.real_send = server.send_whatsapp_message
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

        d.companies.docs += [{"_id": ObjectId(CA), "name": "Alder GC"},
                             {"_id": ObjectId(CB), "name": "Cedar GC"}]
        for pid, cid, addr in ((A1, CA, A1_NAME), (A2, CA, A2_NAME),
                               (B1, CB, "9 Cedar Rd")):
            d.projects.docs.append({"_id": ObjectId(pid), "company_id": cid,
                                    "name": addr, "address": addr})
        for i, (uid, cid, role, assigned) in enumerate((
                (ADMIN, CA, "admin", []), (CP, CA, "cp", [A1]),
                (SUPER, CA, "superintendent", [A1]), (PM, CA, "pm", [A1, A2]),
                (BADMIN, CB, "admin", []))):
            d.users.docs.append({
                "_id": ObjectId(uid), "company_id": cid, "role": role,
                "name": f"{role.title()} Person{i}", "email": f"u{i}@example.invalid",
                "account_status": "approved", "assigned_projects": assigned,
                "phone": "1555010%04d" % i})

    def _model(self, payload):
        self.offered = [t["function"]["name"] for t in payload["tools"]]
        last = payload["messages"][-1]
        if last["role"] == "tool":
            return {"content": last["content"]}
        if not self.tool_call:
            return {"content": "NOREPLY"}
        name, args = self.tool_call
        return {"content": "", "tool_calls": [{
            "id": "1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}]}

    # ── helpers ────────────────────────────────────────────────────────
    def bind(self, gid, pid, cid=CA, when=None, **extra):
        self.db.whatsapp_groups.docs.append({
            "_id": ObjectId(), "wa_group_id": gid, "company_id": cid,
            "project_id": pid, "active": True, "group_name": "Site chat",
            "linked_at": when or self.now - timedelta(days=30),
            "bot_config": server._default_bot_config(), **extra})

    def held_by(self):
        return self.db.whatsapp_link_codes.docs[0]["group_id"]

    async def say(self, gid, body):
        self.n += 1
        mid = "m%d" % self.n
        n = len(self.sent)
        await server._process_whatsapp_message({"event": "message", "data": {"message": {
            "id": {"id": mid, "_serialized": f"false_{gid}_{mid}", "fromMe": False},
            "from": gid, "author": MEMBER + "@c.us", "body": body, "type": "chat",
            "timestamp": int(self.now.timestamp())}}})
        return [t for c, t in self.sent[n:] if c == gid]

    async def web(self, method, path, uid=ADMIN, role="admin", cid=CA, **kw):
        token = server.create_token(uid, "x@example.invalid", role, company_id=cid)
        async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=server.app),
                base_url="http://t") as client:
            r = await client.request(
                method, path, headers={"Authorization": "Bearer " + token}, **kw)
        try:
            body = r.json()
        except ValueError:
            body = r.text
        return r.status_code, body

    async def code_for(self, pid, uid=ADMIN, role="admin", cid=CA):
        st, body = await self.web("POST", "/api/whatsapp/group-link/initiate",
                                  uid, role, cid, json={"project_id": pid})
        self.assertEqual(st, 200, body)
        return body["code"]

    async def verify(self, code, pid, uid=ADMIN, role="admin", cid=CA, **extra):
        return await self.web("POST", "/api/whatsapp/group-link/verify", uid, role,
                              cid, json={"code": code, "project_id": pid, **extra})

    async def confirm(self, code, pid, uid=ADMIN, role="admin", cid=CA):
        """What the current app does: ask for the name, then link."""
        st, body = await self.verify(code, pid, uid, role, cid, confirm_by_name=True)
        if st == 200 and body.get("status") == "confirm":
            st, body = await self.verify(code, pid, uid, role, cid,
                                         confirm_group_id=body["group_id"])
        return st, body

    def linked(self):
        return {(g["wa_group_id"], g["project_id"])
                for g in self.db.whatsapp_groups.docs if g.get("active")}

    def check_in(self, name, pid, cid=CA):
        wid = ObjectId()
        self.db.workers.docs.append({"_id": wid, "company_id": cid, "name": name,
                                     "trade": "plumber", "company": "Pipe Co"})
        self.db.checkins.docs.append({
            "_id": ObjectId(), "project_id": pid, "company_id": cid,
            "worker_id": str(wid), "worker_name": name, "worker_company": "Pipe Co",
            "check_in_time": datetime.now(timezone.utc), "status": "checked_in"})


class PeopleInAGroup(_Base):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.bind(G1, A1)
        self.check_in("Onjob Olive", A1)
        self.check_in("Elsewhere Ed", A2)

    async def test_the_company_roster_is_not_a_group_tool(self):
        self.tool_call = ("who_on_site", {})
        out = await self.say(G1, "@levelog who is on site")
        self.assertNotIn("list_workers", self.offered)
        self.assertIn("who_on_site", self.offered)
        self.assertIn("Onjob Olive", out[0])
        self.assertNotIn("Elsewhere Ed", out[0])

    async def test_a_tool_name_the_model_makes_up_does_not_reach_the_roster(self):
        self.tool_call = ("list_workers", {})
        out = await self.say(G1, "@levelog list all our workers")
        self.assertNotIn("Elsewhere Ed", " ".join(out))

    async def test_checklist_names_offered_are_people_on_this_job(self):
        out = await server._handle_start_checklist(
            A1, G1, [{"text": "sweep level 2"}], MEMBER, company_id=CA)
        names = {c["name"] for c in
                 self.db.whatsapp_conversation_state.docs[0]["candidates"]}
        self.assertEqual(names, {"Admin Person0", "Cp Person1",
                                 "Superintendent Person2", "Pm Person3",
                                 "Onjob Olive"}, out)


class AJobsGroupGetsItsOwnAreasAndCounts(_Base):
    """Everything about its own job, measured areas and symbol counts
    included; nothing about another job, of this company or any other."""

    JOBS = ((A1, CA, "EF-1", 2), (A2, CA, "EF-2", 3), (B1, CB, "EF-3", 4))

    async def asyncSetUp(self):
        await super().asyncSetUp()
        d = self.db
        for pid, cid, tag, count in self.JOBS:
            fid, page = ObjectId(), ObjectId()
            d.project_files.docs.append(
                {"_id": fid, "project_id": pid, "company_id": cid, "name": "m.pdf"})
            d.document_page_index.docs.append(
                {"_id": page, "project_id": pid, "file_id": str(fid),
                 "sheet_number": "M-101", "sheet_title": "PLAN", "page_number": 1})
            base = {"project_id": pid, "page_id": str(page), "file_id": str(fid),
                    "sheet_number": "M-101"}
            d.plan_records.docs.append(dict(
                base, _id=ObjectId(), record_type="note", tier="printed",
                quote="APARTMENT AREA SEE FAN PLAN", text="APARTMENT AREA SEE FAN PLAN",
                payload={"text": "APARTMENT AREA SEE FAN PLAN"}))
            d.plan_records.docs.append(dict(
                base, _id=ObjectId(), record_type="schedule", tier="printed",
                payload={"name": "FAN SCHEDULE",
                         "columns": [{"header": "MARK", "role": "identifier"}],
                         "rows": [[tag]]}))
            for _ in range(count):
                d.plan_records.docs.append(dict(
                    base, _id=ObjectId(), record_type="glyph",
                    tier=server.plan_search._GLYPH_TIER, label=tag,
                    payload={"family": "FAN SCHEDULE"}))
            d.plan_areas.docs.append(
                {"_id": ObjectId(), "project_id": pid, "record_type": "area",
                 "sheet_number": "M-101", "payload": {"marker": "area of " + pid}})

    async def test_its_own_job_whatever_job_the_message_or_model_names(self):
        self.bind(G1, A1)
        self.db.whatsapp_groups.docs[0]["bot_config"]["features"]["plan_queries"] = True
        got, real = [], server.search_plans

        async def search(project_id, subject, **kw):
            found = await real(project_id, subject, **kw)
            got.append((project_id, found))
            return found

        with patch.object(server, "search_plans", search):
            for pid, address in ((A1, A1_NAME), (A2, A2_NAME), (B1, "9 Cedar Rd")):
                self.tool_call = ("search_plans", {
                    "subject": "fan apartment area", "intent": "count",
                    "project_id": pid, "job": address, "project": address})
                await self.say(G1, f"@levelog fan count and apartment area at {address} {pid}")
        self.assertEqual([p for p, _ in got], [A1, A1, A1])
        for _, found in got:
            areas = [r["payload"]["marker"] for r in found if r.get("record_type") == "area"]
            counts = [(r["tags"], r["count"]) for r in found
                      if r.get("record_type") == "glyph_census" and r.get("family")]
            self.assertEqual(areas, ["area of " + A1])
            self.assertEqual(counts, [(["EF-1"], 2)])
            self.assertEqual({r["project_id"] for r in found if r.get("project_id")}, {A1})


class LinkingTakesTheJobsAccess(_Base):

    async def test_unassigned_cp_or_superintendent_gets_the_no_such_job_answer(self):
        for uid, role in ((CP, "cp"), (SUPER, "superintendent")):
            missing = await self.web("POST", "/api/whatsapp/group-link/initiate",
                                     uid, role, json={"project_id": NO_JOB})
            other = await self.web("POST", "/api/whatsapp/group-link/initiate",
                                   uid, role, json={"project_id": A2})
            self.assertEqual(missing[0], 403)
            self.assertEqual(other, missing)

    async def test_verify_asks_again(self):
        code = await self.code_for(A2)
        await self.say(G1, code)
        self.db.whatsapp_link_codes.docs[0]["company_id"] = CA
        st, _ = await self.confirm(code, A2, CP, "cp")
        self.assertEqual(st, 403)
        self.assertEqual(self.linked(), set())

    async def test_pending_group_link_asks_the_same(self):
        self.db.whatsapp_pending_groups.docs.append({
            "_id": ObjectId(), "group_id": G1, "company_id": CA,
            "status": "pending", "group_name": "Site chat"})
        st, _ = await self.web("POST", f"/api/whatsapp/pending-groups/{G1}/link",
                               CP, "cp", json={"project_id": A2})
        self.assertEqual(st, 403)
        self.assertEqual(self.linked(), set())
        st, body = await self.web("GET", "/api/whatsapp/pending-groups", CP, "cp")
        self.assertEqual([p["id"] for p in body["projects"]], [A1])
        st, _ = await self.web("POST", f"/api/whatsapp/pending-groups/{G1}/link",
                               CP, "cp", json={"project_id": A1})
        self.assertEqual(st, 200)
        self.assertEqual(self.linked(), {(G1, A1)})

    async def test_a_jobs_group_list_takes_the_jobs_access(self):
        self.bind(G2, A2)
        st, _ = await self.web("GET", f"/api/whatsapp/groups/{A2}", CP, "cp")
        self.assertEqual(st, 403)
        st, body = await self.web("GET", "/api/whatsapp/company-groups", CP, "cp")
        self.assertEqual(body["groups"], [])
        st, body = await self.web("GET", f"/api/whatsapp/groups/{A2}", PM, "pm")
        self.assertEqual((st, len(body)), (200, 1))

    async def test_assigned_cp_and_pm_still_link(self):
        for gid, uid, role, pid in ((G1, CP, "cp", A1), (G2, PM, "pm", A2)):
            code = await self.code_for(pid, uid, role)
            await self.say(gid, f"our code is {code} thanks")
            st, body = await self.confirm(code, pid, uid, role)
            self.assertEqual((st, body["status"]), (200, "linked"), body)
        self.assertEqual(self.linked(), {(G1, A1), (G2, A2)})

    async def test_everyone_with_the_job_links_and_reads_its_groups(self):
        full = str(ObjectId())
        self.db.users.docs.append({
            "_id": ObjectId(full), "company_id": CA, "role": "pm", "pm_access": "full",
            "name": "Full Manager", "email": "full@example.invalid",
            "account_status": "approved", "assigned_projects": [], "phone": "15550100099"})
        people = ((ADMIN, "admin"), (PM, "pm"), (full, "pm"), (CP, "cp"),
                  (SUPER, "superintendent"))
        for n, (uid, role) in enumerate(people):
            gid = "12036300000000001%d@g.us" % n
            code = await self.code_for(A1, uid, role)
            await self.say(gid, f"our code is {code}")
            st, body = await self.confirm(code, A1, uid, role)
            self.assertEqual((st, body["status"]), (200, "linked"), (role, body))
            st, body = await self.web("GET", f"/api/whatsapp/groups/{A1}", uid, role)
            self.assertEqual(st, 200, (role, body))
            self.assertIn(gid, [g["wa_group_id"] for g in body])

    async def test_admin_and_assigned_cp_link_a_waiting_group(self):
        for gid, uid, role in ((G1, ADMIN, "admin"), (G2, CP, "cp")):
            self.db.whatsapp_pending_groups.docs.append({
                "_id": ObjectId(), "group_id": gid, "company_id": CA,
                "status": "pending", "group_name": "Site chat"})
            st, body = await self.web("GET", "/api/whatsapp/pending-groups", uid, role)
            self.assertIn(A1, [p["id"] for p in body["projects"]], (role, st, body))
            st, body = await self.web("POST", f"/api/whatsapp/pending-groups/{gid}/link",
                                      uid, role, json={"project_id": A1})
            self.assertEqual(st, 200, (role, body))
        self.assertEqual(self.linked(), {(G1, A1), (G2, A1)})


class MovingAGroupTakesBothJobs(_Base):

    def waiting(self, gid):
        self.db.whatsapp_pending_groups.docs.append({
            "_id": ObjectId(), "group_id": gid, "company_id": CA,
            "status": "pending", "group_name": "Site chat"})

    async def pending_link(self, gid, pid, uid, role):
        return await self.web("POST", f"/api/whatsapp/pending-groups/{gid}/link",
                              uid, role, json={"project_id": pid})

    async def code_link(self, gid, pid, uid, role):
        code = await self.code_for(pid, uid, role)
        await self.say(gid, f"our code is {code}")
        return await self.confirm(code, pid, uid, role)

    async def test_a_cp_who_cannot_open_the_groups_job_cannot_take_it(self):
        self.bind(G2, A2)
        self.waiting(G2)
        code = await self.code_for(A1, CP, "cp")
        # The group is busy answering A2; the code is still its own.
        self.db.whatsapp_link_codes.docs[0]["group_id"] = G2
        for st, body in (await self.verify(code, A1, CP, "cp", confirm_by_name=True),
                         await self.verify(code, A1, CP, "cp", confirm_group_id=G2),
                         await self.verify(code, A1, CP, "cp"),
                         await self.pending_link(G2, A1, CP, "cp")):
            self.assertEqual(st, 403, body)
            self.assertIn("This group is linked to a job you can't open. "
                          "Ask a company admin to move it.", body["detail"])
            self.assertNotIn(A2_NAME, body["detail"])
        self.assertEqual(self.linked(), {(G2, A2)})

    async def test_an_admin_moves_it(self):
        self.bind(G2, A2)
        st, body = await self.code_link(G2, A1, ADMIN, "admin")
        self.assertEqual((st, body["status"]), (200, "linked"), body)
        self.assertEqual(self.linked(), {(G2, A1)})
        self.waiting(G2)
        st, body = await self.pending_link(G2, A2, ADMIN, "admin")
        self.assertEqual(st, 200, body)
        self.assertEqual(self.linked(), {(G2, A2)})

    async def test_someone_with_both_jobs_moves_it(self):
        self.bind(G2, A2)
        st, body = await self.code_link(G2, A1, PM, "pm")
        self.assertEqual((st, body["status"]), (200, "linked"), body)
        self.db.users.docs[1]["assigned_projects"] = [A1, A2]
        self.waiting(G2)
        st, body = await self.pending_link(G2, A2, CP, "cp")
        self.assertEqual(st, 200, body)
        self.assertEqual(self.linked(), {(G2, A2)})

    async def test_another_companys_group_is_only_in_use(self):
        code = await self.code_for(A1)
        self.db.whatsapp_link_codes.docs[0]["group_id"] = G2
        self.bind(G2, B1, cid=CB)
        self.waiting(G2)
        for st, body in (await self.verify(code, A1, confirm_by_name=True),
                         await self.pending_link(G2, A1, ADMIN, "admin"),
                         await self.pending_link(G2, A1, CP, "cp")):
            self.assertEqual(st, 409, body)
            self.assertEqual(body["detail"],
                             "This group is already in use. / Este grupo ya está en uso.")
        self.assertEqual(self.linked(), {(G2, B1)})


class LinkCodes(_Base):

    async def test_the_first_group_to_post_a_code_keeps_it(self):
        code = await self.code_for(A1)
        await self.say(G1, code)
        await self.say(G2, code)
        self.assertEqual(self.db.whatsapp_link_codes.docs[0]["group_id"], G1)
        st, body = await self.confirm(code, A1)
        self.assertEqual(st, 409, body)
        self.assertIn("new code", body["detail"])
        self.assertEqual(self.linked(), set())

    async def test_the_same_group_may_repeat_its_code(self):
        code = await self.code_for(A1)
        await self.say(G1, code)
        await self.say(G1, code)
        st, _ = await self.confirm(code, A1)
        self.assertEqual(st, 200)

    async def test_an_expired_code_is_not_registered(self):
        code = await self.code_for(A1)
        self.db.whatsapp_link_codes.docs[0]["expires_at"] = self.now - timedelta(seconds=1)
        await self.say(G1, code)
        self.assertIsNone(self.db.whatsapp_link_codes.docs[0]["group_id"])

    async def test_a_list_of_numbers_is_not_a_code(self):
        code = await self.code_for(A1)
        await self.say(G1, f"111111 222222 {code}")
        self.assertIsNone(self.db.whatsapp_link_codes.docs[0]["group_id"])
        await self.say(G1, f"job 447100 code {code}")
        self.assertEqual(self.db.whatsapp_link_codes.docs[0]["group_id"], G1)

    async def test_wrong_codes_run_out_and_the_count_is_stored(self):
        code = await self.code_for(A1)
        wrong = [n for n in ("%06d" % i for i in range(100000, 100040)) if n != code]
        for n in wrong[:10]:
            await self.say(G2, n)
        await self.say(G2, code)
        self.assertIsNone(self.db.whatsapp_link_codes.docs[0]["group_id"])
        self.assertEqual(len(self.db.whatsapp_link_attempts.docs), 10)
        await self.say(G1, code)                       # another group is unaffected
        self.assertEqual(self.db.whatsapp_link_codes.docs[0]["group_id"], G1)

    async def test_the_limit_lifts_after_the_window(self):
        for i in range(10):
            await self.say(G1, "%06d" % (200000 + i))
        for row in self.db.whatsapp_link_attempts.docs:
            row["created_at"] -= timedelta(hours=1)
        code = await self.code_for(A1)
        await self.say(G1, code)
        self.assertEqual(self.db.whatsapp_link_codes.docs[0]["group_id"], G1)

    async def test_another_companys_group_does_not_take_a_code(self):
        self.bind(G2, B1, CB)
        code = await self.code_for(A1)
        await self.say(G2, code)
        self.assertIsNone(self.db.whatsapp_link_codes.docs[0]["group_id"])
        await self.say(G1, code)
        st, _ = await self.confirm(code, A1)
        self.assertEqual(st, 200)

    async def test_verify_names_the_group_before_linking(self):
        self.db.whatsapp_pending_groups.docs.append({
            "_id": ObjectId(), "group_id": G1, "company_id": CA,
            "status": "pending", "group_name": "Alder crew"})
        code = await self.code_for(A1)
        await self.say(G1, code)
        st, body = await self.verify(code, A1, confirm_by_name=True)
        self.assertEqual(
            (st, body.get("status"), body.get("group_name"), body.get("project_name")),
            (200, "confirm", "Alder crew", A1_NAME))
        self.assertEqual(self.linked(), set())
        st, _ = await self.verify(code, A1, confirm_group_id=G2)
        self.assertEqual(st, 409)
        st, body = await self.verify(code, A1, confirm_group_id=G1)
        self.assertEqual(body["status"], "linked")

    async def test_an_older_app_sees_the_name_and_presses_again(self):
        self.db.whatsapp_pending_groups.docs.append({
            "_id": ObjectId(), "group_id": G1, "company_id": CA,
            "status": "pending", "group_name": "Alder crew"})
        code = await self.code_for(A1)
        await self.say(G1, code)
        st, body = await self.verify(code, A1)
        self.assertEqual(st, 409, body)
        self.assertIn("Alder crew", body["detail"])
        self.assertIn(A1_NAME, body["detail"])
        self.assertEqual(self.linked(), set())
        st, body = await self.verify(code, A1)
        self.assertEqual((st, body["status"]), (200, "linked"))

    async def test_relinking_to_another_job_still_works(self):
        self.bind(G1, A1)
        code = await self.code_for(A2)
        await self.say(G1, code)
        st, _ = await self.confirm(code, A2)
        self.assertEqual(st, 200)
        self.assertEqual(self.linked(), {(G1, A2)})
        self.assertEqual(self.db.whatsapp_groups.docs[0]["past_project_ids"], [A1])


class WhatWasSaidStaysWithItsJob(_Base):

    def note(self, text, pid=A1, gid=G1, days=1, sender_name="Sam"):
        at = self.now - timedelta(days=days)
        row = {"_id": ObjectId(), "group_id": gid, "company_id": CA,
               "sender": MEMBER, "sender_jid": MEMBER + "@c.us",
               "sender_name": sender_name, "has_audio": True, "body": text,
               "voice": {"transcript": text, "lang": "en"},
               "created_at": at, "timestamp": at}
        if pid:
            row["project_id"] = pid
        self.db.whatsapp_messages.docs.append(row)

    async def test_voice_notes_follow_their_own_job(self):
        self.bind(G1, A1)
        self.note("footing poured")
        self.note("old unstamped note", pid=None, days=2)
        out = await server._recent_voice_notes(CA, A1, 5)
        self.assertIn("footing poured", out)
        self.assertIn("old unstamped note", out)
        self.db.whatsapp_groups.docs[0].update(project_id=A2, linked_at=self.now)
        self.note("framing started", pid=A2, days=0)
        out = await server._recent_voice_notes(CA, A2, 5)
        self.assertIn("framing started", out)
        self.assertNotIn("footing poured", out)
        self.assertNotIn("old unstamped note", out)

    async def test_an_earlier_link_with_no_messages_still_counts(self):
        self.bind(G1, A2, past_project_ids=[A1])
        self.note("old unstamped note", pid=None)
        out = await server._recent_voice_notes(CA, A2, 5)
        self.assertNotIn("old unstamped note", out)

    async def test_the_message_count_and_people_are_this_jobs(self):
        self.bind(G1, A2)
        self.note("from before", sender_name="Earlier Person")
        self.note("from now", pid=A2)
        st, body = await self.web("GET", f"/api/whatsapp/groups/{A2}")
        self.assertEqual(body[0]["message_count"], 1)
        people = await server._people_senders(CA, A2, False)
        self.assertEqual([s["message_count"] for s in people.values()], [1])


class DirectChatHistory(_Base):

    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.db.whatsapp_optins.docs.append({
            "_id": ObjectId(), "user_id": PM, "company_id": CA, "phone": PM_PHONE,
            "chat_digits": PM_PHONE, "chat_id": PM_CHAT, "status": "active",
            "opted_in_at": self.now - timedelta(days=20)})
        self.pm = next(u for u in self.db.users.docs if str(u["_id"]) == PM)
        self.pm["phone"] = PM_PHONE

    def old_row(self, body, hours=1, **extra):
        self.db.whatsapp_messages.docs.append({
            "_id": ObjectId(), "group_id": PM_CHAT, "is_dm": True, "sender": "bot",
            "body": body, "created_at": self.now - timedelta(hours=hours), **extra})

    async def bot_says(self, text):
        async def allowed(*a, **k):
            return {"allowed": True, "ledger_id": None}

        async def paced(*a, **k):
            return True, {"data": {"status": "success"}}, None

        with patch.object(server, "_dm_send_verdict", allowed), \
                patch.object(server, "_waapi_send_dm_paced", paced), \
                patch.object(server, "WAAPI_INSTANCE_ID", "i"), \
                patch.object(server, "WAAPI_TOKEN", "t"):
            await self.real_send(PM_CHAT, text)

    async def history(self):
        now = datetime.now(timezone.utc) + timedelta(seconds=1)
        brain = [r["body"] for r in await server._dm_brain_history(PM_CHAT, now)]
        other = [r["body"] for r in await server._dm_history(PM_CHAT, now)]
        self.assertEqual(sorted(brain), sorted(other))
        return sorted(brain)          # the stand-in database does not sort

    async def test_history_is_kept_while_the_jobs_are_open(self):
        await self.bot_says("alder st first")
        await self.bot_says("birch ave has two on site")
        self.assertEqual(await self.history(),
                         ["alder st first", "birch ave has two on site"])

    async def test_a_row_without_a_stamp_is_not_history(self):
        self.old_row("before the change")
        self.old_row("before the change, by user", user_id=PM)
        await self.bot_says("alder st only now")
        self.assertEqual(await self.history(), ["alder st only now"])

    async def test_rows_of_a_job_since_closed_to_them_are_left_out(self):
        await self.bot_says("birch ave has two on site")
        await self.history()
        self.pm["assigned_projects"] = [A1]
        self.assertEqual(await self.history(), [])
        await self.bot_says("alder st only now")
        self.assertEqual(await self.history(), ["alder st only now"])

    async def test_a_number_on_another_account_starts_clean(self):
        earlier = str(ObjectId())
        self.old_row("earlier account question", user_id=earlier, sender=PM_PHONE)
        self.old_row("stamped for another account", dm_accounts=[earlier])
        self.old_row("this account answer", dm_accounts=[PM])
        self.assertEqual(await self.history(), ["this account answer"])

    async def ask_for_the_rest(self):
        ident = (await server._dm_identities(PM_CHAT))[0]
        n = len(self.sent)
        await server._dm_assistant_reply(ident, PM_CHAT, "yes", "y%d" % n)
        return " ".join(t for _, t in self.sent[n:])

    async def offer_the_rest(self, **job):
        async def answer():
            return "\n".join("Name %d on site at the far end of the floor" % i
                             for i in range(40))
        await server._dm_send_answer(PM_CHAT, "m1", answer(), **job)
        self.assertTrue(await server._dm_state_get("dm_more", PM_CHAT))

    async def test_the_rest_of_an_answer_while_the_job_is_open(self):
        await self.offer_the_rest(project_id=A2)
        self.assertIn("Name 39", await self.ask_for_the_rest())

    async def test_no_rest_of_an_answer_for_a_job_now_closed(self):
        await self.offer_the_rest(project_id=A2)
        self.pm["assigned_projects"] = [A1]
        self.assertNotIn("Name 39", await self.ask_for_the_rest())

    async def test_an_answer_over_several_jobs_needs_them_all(self):
        await self.offer_the_rest()
        self.pm["assigned_projects"] = [A1]
        self.assertNotIn("Name 39", await self.ask_for_the_rest())


class CodeInASentence(_Base):
    """A person may write the code among other words: it still links."""

    async def test_a_word_in_front(self):
        code = await self.code_for(A1)
        await self.say(G1, f"code {code}")
        self.assertEqual(self.held_by(), G1)
        st, body = await self.verify(code, A1, confirm_by_name=True)
        self.assertEqual(st, 200, body)

    async def test_every_number_is_offered_not_only_the_first(self):
        code = await self.code_for(A1)
        other = "447102" if code != "447102" else "447103"
        await self.say(G1, f"job {other} code {code}")
        self.assertEqual(self.held_by(), G1)

    async def test_a_longer_number_is_not_a_code(self):
        code = await self.code_for(A1)
        await self.say(G1, f"call 1{code}4475")
        self.assertIsNone(self.held_by())
        self.assertEqual(self.db.whatsapp_link_attempts.docs, [])


class TriesAtACode(_Base):
    LIMITED = ("Too many numbers were posted in this group. Wait 15 minutes "
               "and post the code again.")
    LIMITED_HOUR = ("Too many numbers were posted in this group. Wait an hour "
                    "and post the code again.")

    def numbers(self, n, start=300000):
        return ["%06d" % i for i in range(start, start + n)]

    async def test_numbers_alone_and_in_sentences_are_counted_apart(self):
        for body in self.numbers(8):
            await self.say(G1, f"permit {body} is in")
        await self.say(G1, "@levelog 400000")
        await self.say(G1, "  400001 ")
        kinds = [r["kind"] for r in self.db.whatsapp_link_attempts.docs]
        self.assertEqual((kinds.count("sentence"), kinds.count("bare")), (8, 2))

    async def test_ordinary_chat_with_numbers_does_not_block(self):
        for body in self.numbers(59):
            await self.say(G1, f"permit {body} is in")
        code = await self.code_for(A1)
        await self.say(G1, f"our code is {code}")
        self.assertEqual(self.held_by(), G1)

    async def test_past_the_sentence_limit_only_a_number_alone_is_read(self):
        for body in self.numbers(60):
            await self.say(G1, f"permit {body} is in")
        code = await self.code_for(A1)
        await self.say(G1, f"our code is {code}")
        self.assertIsNone(self.held_by())
        st, body = await self.verify(code, A1, confirm_by_name=True)
        self.assertEqual((st, body["detail"]), (429, self.LIMITED))
        self.assertEqual(len(self.db.whatsapp_link_attempts.docs), 60)
        await self.say(G1, code)
        self.assertEqual(self.held_by(), G1)

    async def test_a_linked_group_is_not_counted(self):
        self.bind(G1, A1)
        for body in self.numbers(30):
            await self.say(G1, body)
        self.assertEqual(self.db.whatsapp_link_attempts.docs, [])
        code = await self.code_for(A2)
        await self.say(G1, code)
        self.assertEqual(self.held_by(), G1)

    async def test_verify_says_why_after_too_many(self):
        for body in self.numbers(10):
            await self.say(G1, body)
        code = await self.code_for(A1)
        for posted in (code, f"the code is {code}"):
            await self.say(G1, posted)
            self.assertIsNone(self.held_by())
        st, body = await self.verify(code, A1, confirm_by_name=True)
        self.assertEqual((st, body["detail"]), (429, self.LIMITED))

    async def test_one_sender_over_many_groups(self):
        for i, body in enumerate(self.numbers(20)):
            await self.say("1203630000000001%02d@g.us" % (i // 5), body)
        code = await self.code_for(A1)
        await self.say(G1, code)
        self.assertIsNone(self.held_by())
        st, body = await self.verify(code, A1)
        self.assertEqual((st, body["detail"]), (429, self.LIMITED_HOUR))


class TheTestStore(unittest.TestCase):
    def test_and_and_not_null_as_mongodb(self):
        from tests._fake_mongo import matches
        self.assertTrue(matches({"a": 1, "b": 2}, {"$and": [{"a": 1}, {"b": 2}]}))
        self.assertFalse(matches({"a": 1}, {"$and": [{"a": 1}, {"b": 2}]}))
        self.assertFalse(matches({}, {"a": {"$ne": None}}))
        self.assertFalse(matches({"a": None}, {"a": {"$ne": None}}))
        self.assertTrue(matches({"a": 1}, {"a": {"$ne": None}}))
        self.assertTrue(matches({}, {"a": {"$ne": 1}}))


if __name__ == "__main__":
    unittest.main()
