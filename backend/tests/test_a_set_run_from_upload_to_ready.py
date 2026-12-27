"""One run of a set through the real app: what was sent, what starts by itself, what every person sees, and the
one notice at the end (lib.plan_set_run, server._set_run_step). Driven over ASGI with real sign-in tokens
against the interleaving fake Mongo; no service is called.
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from bson import ObjectId

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case, _world

from lib import plan_set_run as R

WHO = "co-a@t.test"
MB = 1_000_000


def _utc():
    return datetime.now(timezone.utc)


class _Run(_Case):

    def setUp(self):
        super().setUp()
        self.prepared, self.q_gate, self.usable, self.kept = [], None, None, None
        server._SET_RUN_PACES.clear()

    async def _prepare(self, pid):
        self.prepared.append(pid)
        return {}

    def drive(self, db, go, env=None):
        async def said(value):
            return value
        made = {"made": ["lists", "3D building", "problems to check"], "lacking": [], "counted": True}     # its reading stores no rows
        with patch.object(server, "_spot_prepare", self._prepare), patch.object(server, "_set_run_made", lambda pid: said(made)), \
                patch.object(server, "_spot_blockers", lambda pid: said({})), \
                patch.object(server, "_no_usable_pages", lambda pid: said(self.usable)), \
                patch.object(server, "_unkept_copy_refusal", lambda pid: said(self.kept)):
            return super().drive(db, go, env)

    async def say(self, c, pid, files, who=WHO, **kw):
        return await c.request(who, "POST", f"/api/projects/{pid}/plan-set-run/sending", json={"files": files, **kw})

    async def bar(self, c, pid, who=WHO):
        r = await c.request(who, "GET", f"/api/projects/{pid}/plan-set-run")
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["run"]

    async def file(self, db, pid, name, pages=3, status="queued", co="co-a"):
        """A file is saved and in the reading queue, as the upload route leaves it."""
        fid = str(ObjectId())
        db["plan_page_times"].docs.append({"_id": fid, "project_id": pid, "weight": [[2.0, 1.5]] * pages, "size": 5 * MB,
                                           "opened": {}, "going": {}, "times": {}, "at": _utc()})
        db["plan_index_jobs"].docs.append({"_id": fid, "project_id": pid, "company_id": co, "file_name": name,
                                           "status": status, "enqueued_at": _utc(), "attempts": 0, "not_before": None,
                                           "pages_done": 0, "pages_total": 0})
        await server._set_run_arrived(pid, name)
        return fid

    def read(self, db, fid):
        j = next(d for d in db["plan_index_jobs"].docs if d["_id"] == fid)
        n = len(next(d for d in db["plan_page_times"].docs if d["_id"] == fid)["weight"])
        j.update(status="done", pages_done=n, pages_total=n, finished_at=_utc())

    def run_doc(self, db, pid):
        return next(d for d in db["plan_set_runs"].docs if d["_id"] == pid)


class FromTheTapToTheLastResult(_Run):

    def test_the_whole_way(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            seen = []
            both = [{"name": "AR.pdf", "size": 5 * MB}, {"name": "ST.pdf", "size": 5 * MB}]
            r = await self.say(c, pid, both, read_after=True)
            self.assertEqual(r.status_code, 200, r.text)
            await H.tick()
            seen.append(await self.bar(c, pid))
            a = await self.file(db, pid, "AR.pdf")
            await H.tick()
            self.read(db, a)
            await H.tick()
            self.assertEqual(self.passes.started, [], "read before every file was here")
            seen.append(await self.bar(c, pid))
            b = await self.file(db, pid, "ST.pdf")
            await H.tick()
            seen.append(await self.bar(c, pid))
            self.assertEqual(self.passes.started, [])
            self.read(db, b)
            await H.tick()
            await H.tick()
            self.assertEqual(self.passes.started, [pid], "nobody has to tap again")
            seen.append(await self.bar(c, pid))
            self.passes.let_go(pid)
            await H.settle()
            await H.tick()
            await H.tick()
            self.assertEqual(self.prepared, [pid])
            await H.tick()
            seen.append(await self.bar(c, pid))
            for _ in range(3):
                await H.tick()
            return seen
        seen = self.drive(db, go)
        self.assertEqual([v["state"] for v in seen], ["working"] * 4 + ["done"], seen[-1])
        self.assertEqual(seen[0]["words"], "Sending the files")
        self.assertEqual(seen[0]["detail"], "0 of 2 files sent")
        for v in seen[:4]:
            self.assertIsNotNone(v["ready_from"])
            self.assertLess(v["ready_from"], v["ready_to"])
            self.assertFalse(v["asleep"])
        bars = [v["bar"] for v in seen]
        self.assertEqual(bars, sorted(bars))
        self.assertLess(bars[3], 1)
        self.assertEqual(bars[4], 1.0)
        self.assertEqual(seen[3]["words"], "Reading the floor plans")
        self.assertTrue(all(p["ready"] for p in seen[4]["parts"]))
        self.assertEqual(self.passes.started, [pid])
        self.assertEqual(self.prepared, [pid])
        told = db["notifications"].docs
        self.assertEqual([(n["kind"], n["title"]) for n in told], [("plan_set_ready", "Your drawings are ready")])

    def test_without_the_choice_nothing_is_read_and_it_ends_with_the_sheets(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}])
            fid = await self.file(db, pid, "AR.pdf")
            await H.tick()
            mid = await self.bar(c, pid)
            self.read(db, fid)
            await H.tick()
            await H.tick()
            return mid, await self.bar(c, pid)
        mid, end = self.drive(db, go)
        self.assertEqual([p["key"] for p in mid["parts"]], ["sheets"])
        self.assertEqual((end["state"], end["words"]), ("done", "Every sheet is read"))
        self.assertEqual(self.passes.started, [])
        self.assertEqual(self.prepared, [])

    def test_the_button_is_the_same_bar(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            await H.tick()
            mid = await self.bar(c, pid)
            self.passes.let_go(pid)
            await H.settle()
            for _ in range(4):
                await H.tick()
            return mid, await self.bar(c, pid)
        mid, end = self.drive(db, go)
        self.assertEqual(mid["state"], "working")
        self.assertEqual(mid["step"], "plans")
        self.assertEqual(end["state"], "done", end)
        self.assertEqual(self.passes.started, [pid], "the button read twice")


class WhenItDoesNotGoWell(_Run):

    def test_a_file_that_never_came_holds_the_reading_and_is_named(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}, {"name": "ST.pdf", "size": MB, "over": True}], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            await H.tick()
            await H.tick()
            waits = await self.bar(c, pid)
            self.assertEqual(self.passes.started, [])
            await self.run_for(c, "co-a", pid)          # "read the drawings that are here"
            return waits
        waits = self.drive(db, go)
        self.assertEqual((waits["state"], waits["words"]), ("waiting", "Waiting for 1 file"))
        self.assertIn("ST.pdf", waits["detail"])
        self.assertIsNone(waits["ready_from"], "no time is promised for what a person must do")
        self.assertEqual(self.passes.started, [pid])

    def test_a_phone_that_went_silent_does_not_hold_the_bar_for_ever(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}], read_after=True)
            up = self.run_doc(db, pid)["upload"]
            up["seen_at"] = _utc() - timedelta(minutes=5)
            await H.tick()
            waits = await self.bar(c, pid)
            up = self.run_doc(db, pid)["upload"]
            up["seen_at"] = _utc() - timedelta(hours=13)
            await H.tick()
            return waits, await self.bar(c, pid)
        waits, over = self.drive(db, go)
        self.assertEqual(waits["state"], "waiting")
        self.assertEqual((over["state"], over["words"]), ("stopped", "Some files were not sent"))

    def test_the_hours_between_two_uploads_are_no_work_done(self):
        """An upload that broke off at night, sent again in the morning: the bar stood at 55% with the first sheets being opened, for the
        line was taken to have carried those files all night (2026-12-27)."""
        bars = {}
        for hours in (0, 10):
            db, pids = _world()
            pid = pids["co-a"][0]

            async def go(c):
                both = [{"name": "AR.pdf", "size": 40 * MB}, {"name": "ST.pdf", "size": 40 * MB}]
                await self.say(c, pid, [{**f, "sent": 20 * MB} for f in both], read_after=True)
                up = self.run_doc(db, pid)["upload"]
                for k in ("since", "seen_at"):
                    up[k] = up[k] - timedelta(hours=hours)
                await self.say(c, pid, [{**f, "sent": f["size"]} for f in both], read_after=True)
                for f in both:
                    await self.file(db, pid, f["name"], pages=60)
                await H.tick()
                return await self.bar(c, pid)
            bars[hours] = self.drive(db, go)
        self.assertEqual(bars[10]["words"], bars[0]["words"])
        self.assertLess(bars[10]["bar"], .2, bars)
        self.assertAlmostEqual(bars[10]["bar"], bars[0]["bar"], delta=.02)

    def test_drawings_that_cannot_be_read_say_why(self):
        db, pids = _world()
        pid = pids["co-a"][0]
        self.usable = "None of these pages is a floor plan."

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            await H.tick()
            await H.tick()
            return await self.bar(c, pid)
        end = self.drive(db, go)
        self.assertEqual((end["state"], end["detail"]), ("stopped", self.usable))
        self.assertEqual(self.passes.started, [])
        self.assertEqual([n["kind"] for n in db["notifications"].docs], ["plan_set_stopped"])

    def test_a_restart_in_the_reading_keeps_the_bar_and_says_what_happened(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            for _ in range(3):
                await H.tick()
            before = await self.bar(c, pid)
            await H.die(db)
            self.run_doc(db, pid)["view"]["computed_at"] = (_utc() - timedelta(minutes=2)).isoformat()
            down = await self.bar(c, pid)
            H.age_leases(db)
            await H.tick()
            await H.tick()
            return before, down, await self.bar(c, pid)
        before, down, after = self.drive(db, go)
        self.assertFalse(before["asleep"])
        self.assertTrue(down["asleep"])
        self.assertEqual(down["bar"], before["bar"])
        self.assertFalse(after["asleep"])
        self.assertEqual(after["run_id"], before["run_id"])
        self.assertIn("read again", " ".join(n["words"] for n in after["notes"]))
        self.assertEqual(self.passes.started, [pid, pid])


class WhoSeesItAndWhoStartsIt(_Run):

    def test_a_second_person_sees_the_same_and_others_see_nothing(self):
        db, pids = _world(("co-a", "co-b"))
        pid = pids["co-a"][0]
        H.add_user(db, "two@t.test", "co-a")
        H.add_user(db, "cp@t.test", "co-a", role="cp")
        next(u for u in db.users.docs if u["email"] == "cp@t.test")["assigned_projects"] = [pid]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}])
            await H.tick()
            one, two = await self.bar(c, pid), await self.bar(c, pid, "two@t.test")
            codes = [(await c.request(w, "GET", f"/api/projects/{pid}/plan-set-run")).status_code for w in ("cp@t.test", "co-b@t.test")]
            codes += [(await self.say(c, pid, [], who=w)).status_code for w in ("cp@t.test", "co-b@t.test")]
            return one, two, codes
        one, two, codes = self.drive(db, go)
        for v in (one, two):
            v.pop("server_time")
        self.assertEqual(one, two)
        self.assertTrue(all(code in (403, 404) for code in codes), codes)

    def test_who_may_not_start_a_reading_cannot_ask_for_one_here(self):
        db, pids = _world()
        pid = pids["co-a"][0]
        H.add_user(db, "pm@t.test", "co-a", role="pm")
        next(u for u in db.users.docs if u["email"] == "pm@t.test")["assigned_projects"] = [pid]

        async def go(c):
            direct = (await c.request("pm@t.test", "POST", f"/api/projects/{pid}/plan-glyphs/run")).status_code
            r = await self.say(c, pid, [{"name": "AR.pdf", "size": MB}], who="pm@t.test", read_after=True)
            return direct, r.status_code
        direct, asked = self.drive(db, go)
        self.assertEqual((direct, asked), (403, 200))
        self.assertFalse(self.run_doc(db, pid)["read_after"])

    def test_a_cp_is_not_told_about_a_screen_he_cannot_open(self):
        db, pids = _world()
        pid = pids["co-a"][0]
        H.add_user(db, "cp@t.test", "co-a", role="cp")
        cp = next(u for u in db.users.docs if u["email"] == "cp@t.test")
        cp["assigned_projects"] = [pid]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": MB}])
            self.read(db, await self.file(db, pid, "AR.pdf"))
            await H.tick()
            await H.tick()
        self.drive(db, go)
        self.assertEqual(len(db["notifications"].docs), 1)
        self.assertNotEqual(str(db["notifications"].docs[0]["user_id"]), str(cp["_id"]))


class TheRecord(unittest.TestCase):

    def test_two_requests_open_one_run_and_one_of_two_ends_it(self):
        async def go():
            db = H.YieldingDB()
            a, b = await asyncio.gather(*[R.begin(db, "p", "co", by="u", source="upload") for _ in range(2)])
            self.assertEqual(a["run_id"], b["run_id"])
            now = await db[R.RUNS].find_one({"_id": "p"})
            old = min(a, b, key=lambda r: r["asks"])
            self.assertIsNone(await R.end(db, "p", old, "done", "x"), "something was asked of the run since it was read")
            ended = await asyncio.gather(*[R.end(db, "p", now, "done", "x") for _ in range(2)])
            self.assertEqual(sum(1 for e in ended if e), 1)
            c = await R.begin(db, "p", "co", by="u", source="upload")
            self.assertNotEqual(c["run_id"], a["run_id"])
            self.assertEqual((c["bar"], c["notes"]), (None, []))
        asyncio.run(go())

    def test_the_next_word_of_the_phone_does_not_unsend_a_file(self):
        async def go():
            db = H.YieldingDB()
            files = R.clean_files([{"name": "AR.pdf", "size": 9}])
            run = await R.begin(db, "p", "co", by="u", source="upload", files=files)
            await R.arrived(db, "p", "AR.pdf")
            run = await R.begin(db, "p", "co", by="u", source="upload", files=files)
            sit = await R.gather(db, "p", await db[R.RUNS].find_one({"_id": "p"}), _utc())
            self.assertEqual(sit["upload"], {"files": 1, "here": 1, "sending": False, "missing": []})
        asyncio.run(go())


if __name__ == "__main__":
    unittest.main()
