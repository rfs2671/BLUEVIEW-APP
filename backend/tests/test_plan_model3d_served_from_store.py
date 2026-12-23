"""The 3D file and the takeoff are built once per change of their inputs, and sent small (server._model3d_served).

WHAT CHANGES THEM IS NOT A LIST SOMEBODY REMEMBERED: the first class watches which collections the real builds read and
demands that a new row in EACH of them makes the next call build again. A reader added to a build next month fails here
until the fingerprint knows it. Then: changes made in place, one build for everybody asking at once, and the file's
address, its caching and who may have it. Synthetic rows over the in-memory database; no drawing, no network."""
import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://example.test")

import server  # noqa: E402
import test_plan_model3d as T  # noqa: E402  (the small made-up building)
from async_fake_mongo import AsyncFakeCollection, AsyncFakeDB  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_spot_questions as PSQ  # noqa: E402
from lib import plan_stairs as STAIRS  # noqa: E402
from lib import plan_takeoff_cache as TC  # noqa: E402

PID = "6aec95dc5f32370e00faac05"
OTHER = "6aec95dc5f32370e00faac06"


class _Harness(unittest.TestCase):
    """A project with one live file and one page, so a build walks past its early returns; every build counted."""

    def setUp(self):
        self.db = AsyncFakeDB()
        self.builds = {"model": 0, "takeoff": 0}
        real_model, real_takeoff = server._model3d_build, server._takeoff_for

        async def model(pid):
            self.builds["model"] += 1
            return await real_model(pid)

        async def takeoff(pid, queue=True):
            self.builds["takeoff"] += 1
            return await real_takeoff(pid, queue=queue)
        for name, value in (("db", self.db), ("_model3d_build", model), ("_takeoff_for", takeoff)):
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        for store in (server._MODEL3D_SERVED, TC.CACHE, server._SPOT_BLOCKERS, server._DECK_BUILT):
            store.clear()
            self.addCleanup(store.clear)

    async def seed(self):
        await self.db.projects.insert_one({"_id": server.to_query_id(PID), "name": "Made Up", "company_id": "co_a"})
        await self.db.project_files.insert_one({"_id": "f1", "project_id": PID, "name": "AR.pdf", "r2_key": "k"})
        await self.db.document_page_index.insert_one(
            {"_id": "pg1", "project_id": PID, "file_id": "f1", "page_number": 1, "sheet_number": "A-1",
             "sheet_title": "FIRST FLOOR PLAN", "superseded_by": None})
        W, S, K, _areas = T.rows()
        for coll, rows in (("plan_walls", W), ("plan_structural", S), ("plan_stacks", K)):
            for r in rows:
                await self.db[coll].insert_one(dict(r, project_id=PID, created_at="2026-12-20T10:00:00"))

    async def read_by(self, build):
        """The collections one build reads."""
        seen = set()
        real = {n: getattr(AsyncFakeCollection, n) for n in ("find", "find_one", "count_documents")}

        def watched(name):
            def f(self_, *a, **k):
                seen.add(self_.name)
                return real[name](self_, *a, **k)
            return f
        with patch.multiple(AsyncFakeCollection, **{n: watched(n) for n in real}):
            await build()
        return seen


class EveryCollectionTheBuildReadsRebuildsIt(_Harness):
    def _census(self, build, ask, which, at_least):
        async def go():
            await self.seed()
            seen = await self.read_by(build)
            self.assertLessEqual(at_least, seen, "the build no longer reads what this test thinks it reads")
            await ask()
            for coll in sorted(seen - {"projects"}):          # the project row: its settings, below
                before = self.builds[which]
                await ask()
                self.assertEqual(self.builds[which], before, f"{coll}: built again for nothing")
                await self.db[coll].insert_one({"project_id": PID, "created_at": "2026-12-21T10:00:00",
                                                "status": "answered", "answer": "yes", "kind": "made_up"})
                await ask()
                self.assertEqual(self.builds[which], before + 1, f"a new row in {coll} did not rebuild it")
                await self.db[coll].insert_one({"project_id": OTHER, "created_at": "2026-12-22T10:00:00"})
                await ask()
                self.assertEqual(self.builds[which], before + 1, f"another project's row in {coll} rebuilt this one")
        asyncio.run(go())

    def test_the_3d_model(self):
        self._census(lambda: server._model3d_build(PID), lambda: server._model3d_served(PID), "model",
                     {"plan_walls", "plan_structural", "plan_stacks", "plan_areas", STAIRS.COLLECTION, M.COLLECTION,
                      server.PLAN_RECORDS, "document_page_index", "project_files", "plan_settings"})

    def test_the_takeoff_and_the_question_list_that_rests_on_it(self):
        self._census(lambda: server._takeoff_for(PID, queue=False), lambda: server._takeoff_summary_for(PID), "takeoff",
                     {"plan_walls", "plan_structural", "plan_stacks", "plan_areas", server.PLAN_RECORDS,
                      "document_page_index", "project_files", "plan_deck_height_answers"})

    def test_a_persons_answers_that_only_a_set_with_schedules_reads(self):
        """This small project prints no schedule, so its build stops before these two: each is an input all the same."""
        from lib import plan_wall_confirm as WC

        async def go():
            await self.seed()
            for coll, first, then in ((PSQ.COLLECTION, {"_id": "g", "status": PSQ.READY, "spots": [{"id": "a"}]},
                                       {"spots": [{"id": "a", "answer": "yes"}]}),
                                      (WC.COLLECTION, {"_id": "w", "question_id": "q", "answer": "no"}, {"answer": "yes"})):
                for change in (lambda: self.db[coll].insert_one(dict(first, project_id=PID)),
                               lambda: self.db[coll].update_one({"_id": first["_id"]}, {"$set": then})):
                    await server._takeoff_summary_for(PID)
                    before = self.builds["takeoff"]
                    await change()
                    await server._takeoff_summary_for(PID)
                    self.assertEqual(self.builds["takeoff"], before + 1, coll)
        asyncio.run(go())


class AChangeMadeInPlaceRebuildsTheModel(_Harness):
    def _changed(self, change, label):
        async def go():
            if not self.db.projects.docs:
                await self.seed()
            await server._model3d_served(PID)
            before = self.builds["model"]
            await server._model3d_served(PID)
            self.assertEqual(self.builds["model"], before, f"{label}: built again for nothing")
            await change()
            await server._model3d_served(PID)
            self.assertEqual(self.builds["model"], before + 1, f"{label}: still the old building")
        asyncio.run(go())

    def test_a_page_a_file_and_the_projects_settings(self):
        oid = server.to_query_id(PID)
        for coll, flt, to in (("document_page_index", {"_id": "pg1"}, {"superseded_by": "pg2"}),
                              ("document_page_index", {"_id": "pg1"}, {"sheet_title": "SECOND FLOOR PLAN"}),
                              ("project_files", {"_id": "f1"}, {"drawing_track": "post_co"}),
                              ("project_files", {"_id": "f1"}, {"is_deleted": True}),
                              ("projects", {"_id": oid}, {"plan_settings": {"floor_to_floor_in": 120}})):
            with self.subTest(change=to):
                self._changed(lambda: self.db[coll].update_one(flt, {"$set": to}), f"{coll} {to}")

    def test_a_reading_that_stores_the_same_number_of_new_rows(self):
        async def again():
            rows = list(self.db.plan_walls.docs)
            await self.db.plan_walls.delete_many({"project_id": PID})
            for r in rows:
                await self.db.plan_walls.insert_one(dict(r, _id=r["_id"] + "b", created_at="2026-12-21T09:00:00"))
        self._changed(again, "a second reading")

    def test_the_stairs_switch_and_a_new_version_of_the_app(self):
        async def off():
            os.environ["STAIRS_ENABLED"] = "0"

        async def deploy():
            os.environ["RAILWAY_GIT_COMMIT_SHA"] = "another"
        with patch.dict(os.environ, {"STAIRS_ENABLED": "1", "RAILWAY_GIT_COMMIT_SHA": "one"}):
            self._changed(off, "stairs switched off")
            self._changed(deploy, "a new version")

    def test_a_change_during_the_build_is_not_taken_for_built(self):
        async def go():
            await self.seed()
            building = server._model3d_build

            async def slow(pid):
                out = await building(pid)
                await self.db.plan_walls.insert_one({"project_id": PID, "created_at": "2026-12-23T10:00:00"})
                return out
            with patch.object(server, "_model3d_build", slow):
                await server._model3d_served(PID)
            await server._model3d_served(PID)
            self.assertEqual(self.builds["model"], 2)
        asyncio.run(go())


class OneBuildForEverybody(_Harness):
    def test_the_card_and_the_questions_asked_together_build_the_takeoff_once(self):
        async def go():
            await self.seed()
            summary, blockers = await asyncio.gather(server._takeoff_summary_for(PID), server._spot_blockers(PID))
            self.assertEqual(self.builds["takeoff"], 1)
            self.assertNotIn(server._BLOCKERS_KEY, summary)
            # and a person's answer changes the takeoff but never these reasons: the list does not wait for a rebuild
            await self.db[PSQ.COLLECTION].insert_one({"_id": "g", "project_id": PID, "status": PSQ.READY, "tag": "D1",
                                                      "sheet_number": "A-1", "spots": []})
            self.assertEqual(await server._spot_blockers(PID), blockers)
            self.assertEqual(self.builds["takeoff"], 1)
        asyncio.run(go())

    def test_the_reasons_are_the_ones_read_off_the_takeoff(self):
        class L:
            def __init__(self, tag, reason, set_label=server.plan_search._FILED_LABEL, scope=None):
                from lib import plan_takeoff_export as tx
                self.trade, self.scope, self.tag = tx.DOORS_WINDOWS, scope or tx.BUILDING, tag
                self.reason, self.set_label = reason, set_label
        why = "sheets that could carry these symbols could not be read: A-103"
        takeoff = type("T", (), {"refused": [L("Type D1", why), L("D1", "something else"), L("D2", why, "Owner"),
                                             L("D3", why, scope="floor")]})()
        self.assertEqual(server._blockers_of(takeoff), {("filed", "D1"): ["A-103"], ("post_co", "D2"): ["A-103"]})

    def test_three_people_opening_the_building_at_once_build_it_once(self):
        async def go():
            await self.seed()
            got = await asyncio.gather(*(server._model3d_served(PID) for _ in range(3)))
            self.assertEqual(self.builds["model"], 1)
            self.assertTrue(got[0] is got[1] is got[2])
        asyncio.run(go())

    def test_a_finished_reading_warms_the_model_and_a_failing_build_never_breaks_the_reading(self):
        async def go():
            await self.seed()
            await server._warm_model3d(PID)
            await server._model3d_served(PID)
            self.assertEqual(self.builds["model"], 1)

            async def broken(pid):
                raise RuntimeError("no")
            server._MODEL3D_SERVED.clear()
            with patch.object(server, "_model3d_build", broken):
                await server._warm_model3d(PID)
        asyncio.run(go())
        body = Path(server.__file__).read_text(encoding="utf-8")
        self.assertIn("await _warm_takeoff_summary(pid)\n                await _warm_model3d(pid)", body)

    def test_the_store_of_files_stays_small(self):
        async def go():
            for i in range(server._MODEL3D_SERVED_MAX + 5):
                await server._model3d_served(f"{i:024x}")
        asyncio.run(go())
        self.assertLessEqual(len(server._MODEL3D_SERVED), server._MODEL3D_SERVED_MAX)


class TheFileOnTheWire(_Harness):
    """Through the app: small, kept by the browser under an address that names its bytes, and only for who may see it."""

    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        self.role = "admin"

        async def user():
            return {"_id": "u1", "id": "u1", "role": self.role, "company_id": "co_a", "account_status": "approved",
                    "full_name": "T", "assigned_projects": []}

        async def inputs(pid):
            W, S, K, A = T.rows()
            W = W if pid == PID else W[:-1]
            return {"walls": W + self.more, "structure": S, "stacks": K, "areas": A, "registrations": T.REGS,
                    "levels": {"filed": T.LEVELS, "post_co": None}, "wall_heights": {}}
        self.more = []
        server.app.dependency_overrides[server.get_current_user] = user
        self.addCleanup(server.app.dependency_overrides.clear)
        for name, value in (("_model3d_inputs", inputs), ("_assert_project_access", lambda pid, u: T._ok())):
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.c = TestClient(server.app)

    def url(self, pid=PID):
        return self.c.get(f"/api/projects/{pid}/plan-model3d").json()["tracks"][0]["url"]

    def test_the_address_names_the_bytes_and_is_kept_for_good(self):
        u = self.url()
        r = self.c.get(u)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["cache-control"], "private, max-age=31536000, immutable")
        self.assertIn("authorization", r.headers["vary"].lower())
        self.assertIn("accept-encoding", r.headers["vary"].lower())
        self.assertEqual(self.builds["model"], 1)            # the answer and the file: one build
        self.assertEqual(self.url(), u)
        again = self.c.get(u, headers={"If-None-Match": r.headers["etag"]})
        self.assertEqual((again.status_code, again.content), (304, b""))
        self.assertEqual(self.builds["model"], 1)

    def test_it_travels_packed_and_plain_for_a_reader_that_cannot_unpack(self):
        u = self.url()
        packed = self.c.get(u, headers={"Accept-Encoding": "gzip, br"})
        plain = self.c.get(u, headers={"Accept-Encoding": "identity"})
        never = self.c.get(u, headers={"Accept-Encoding": "gzip;q=0, identity"})
        self.assertEqual(packed.headers["content-encoding"], "gzip")
        self.assertNotIn("content-encoding", plain.headers)
        self.assertNotIn("content-encoding", never.headers)
        self.assertEqual(packed.content, plain.content)      # the client has unpacked it
        self.assertEqual(plain.content, never.content)
        self.assertLess(int(packed.headers["content-length"]) * 4, len(plain.content))
        M.read_glb(plain.content)

    def test_an_address_from_before_a_new_reading_gets_todays_building_and_is_not_kept(self):
        old = self.url()
        first = self.c.get(old).content
        self.more = [T.wall(9, "FLOOR_1", (300, 300, 600, 310))]
        asyncio.run(self.db.plan_walls.insert_one({"project_id": PID, "created_at": "2026-12-22T10:00:00"}))
        new = self.url()
        self.assertNotEqual(new, old)
        r = self.c.get(old)
        self.assertNotEqual(r.content, first)
        self.assertEqual(r.content, self.c.get(new).content)
        self.assertEqual(r.headers["cache-control"], "private, no-cache")
        self.assertEqual(self.c.get(old.split("?")[0]).headers["cache-control"], "private, no-cache")

    def test_the_same_bytes_keep_the_same_address_when_an_unrelated_input_changes(self):
        before = self.url()
        asyncio.run(self.db.plan_set_questions.insert_one({"project_id": PID, "status": "open"}))
        self.assertEqual(self.url(), before)
        self.assertEqual(self.builds["model"], 2)

    def test_the_address_opens_nothing_for_anybody_else(self):
        u = self.url()
        self.c.get(u)
        self.assertNotEqual(self.c.get(u.replace(PID, OTHER)).content, self.c.get(u).content)     # its own building
        for role in ("superintendent", "cp"):
            self.role = role
            self.assertEqual(self.c.get(u).status_code, 403, role)
            self.assertEqual(self.c.get(u, headers={"If-None-Match": f'W/"{u.split("=")[1]}"'}).status_code, 403, role)


if __name__ == "__main__":
    unittest.main()
