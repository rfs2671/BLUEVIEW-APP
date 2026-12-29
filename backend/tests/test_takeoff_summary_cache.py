"""GET .../takeoff-summary is cached per project against a fingerprint of EVERY input _takeoff_for reads.

A second call must not rebuild; a change to each input must. The build is counted by wrapping server._takeoff_for
(the one place the takeoff is built), over the async fake database."""
import asyncio
import os
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://example.test")

import server  # noqa: E402
from async_fake_mongo import AsyncFakeDB  # noqa: E402
from lib import plan_takeoff_cache as TC  # noqa: E402
from lib.plan_areas import COLLECTION as AREAS  # noqa: E402
from lib.plan_legend_symbols import COLLECTION as LEGEND  # noqa: E402
from lib.plan_light_fixtures import COLLECTION as LIGHTS  # noqa: E402
from lib.plan_set_health import COLLECTION as HEALTH  # noqa: E402
from lib.plan_sleeve_store import COLLECTION as SLEEVES, R_INPUT as SLEEVE_INPUT  # noqa: E402
from lib.plan_stacks import COLLECTION as STACKS  # noqa: E402
from lib.plan_structural import COLLECTION as STRUCT  # noqa: E402
from lib.plan_walls import COLLECTION as WALLS  # noqa: E402
from lib import plan_set_questions as PSQ  # noqa: E402

PID = "6aec95dc5f32370e00faac05"


class _Harness(unittest.TestCase):
    def setUp(self):
        self.old_db, self.old_for = server.db, server._takeoff_for
        server.db = AsyncFakeDB()
        TC.CACHE.clear()
        self.builds = 0
        real = self.old_for

        async def counting(project_id, queue=True):
            self.builds += 1
            return await real(project_id, queue=queue)
        server._takeoff_for = counting

    def tearDown(self):
        server.db, server._takeoff_for = self.old_db, self.old_for
        TC.CACHE.clear()

    def run_async(self, coro):
        return asyncio.run(coro)


class TheSummaryIsNotRebuiltForNothing(_Harness):
    def test_a_second_call_does_not_rebuild_and_gives_the_same_answer(self):
        async def go():
            a = await server._takeoff_summary_for(PID)
            b = await server._takeoff_summary_for(PID)
            return a, b
        a, b = self.run_async(go())
        self.assertEqual(self.builds, 1)
        self.assertEqual(a, b)
        self.assertEqual(set(a), {"checked", "checked_by_person", "not_checked", "to_check", "left_out", "by_trade", "room_areas", "finishes"})

    def test_the_warm_up_at_the_end_of_a_pass_makes_the_first_open_a_hit(self):
        async def go():
            await server._warm_takeoff_summary(PID)
            await server._takeoff_summary_for(PID)
        self.run_async(go())
        self.assertEqual(self.builds, 1)

    def test_a_returned_summary_cannot_be_edited_into_the_cache(self):
        async def go():
            a = await server._takeoff_summary_for(PID)
            a["checked"] = 999
            return await server._takeoff_summary_for(PID)
        self.assertNotEqual(self.run_async(go())["checked"], 999)

    def test_cold_against_warm(self):
        async def go():
            t0 = time.perf_counter()
            await server._takeoff_summary_for(PID)
            t1 = time.perf_counter()
            for _ in range(20):
                await server._takeoff_summary_for(PID)
            return t1 - t0, (time.perf_counter() - t1) / 20
        cold, warm = self.run_async(go())
        print(f"\n  takeoff-summary over an EMPTY fake db: cold build {cold * 1000:.1f} ms, warm hit {warm * 1000:.2f} ms")
        self.assertEqual(self.builds, 1)


class EachInputRebuilds(_Harness):
    """Every input of the build, changed once: the next call rebuilds, and the one after is a hit again."""

    def _changed(self, mutate, label):
        async def go():
            await server._takeoff_summary_for(PID)
            before = self.builds
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, before, f"{label}: no change, no rebuild")
            await mutate(server.db)
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, before + 1, f"{label}: the change did not rebuild")
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, before + 1, f"{label}: rebuilt twice for one change")
        self.run_async(go())

    def test_rows_in_each_collection_the_build_reads(self):
        for coll in (server.PLAN_RECORDS, WALLS, STACKS, STRUCT, AREAS, LEGEND, LIGHTS, HEALTH):
            with self.subTest(collection=coll):
                async def add(db, coll=coll):
                    await db[coll].insert_one({"project_id": PID, "created_at": "2026-12-16T10:00:00"})
                TC.CACHE.clear()
                self._changed(add, coll)

    def test_the_kept_sleeve_reading_the_pipe_risers_are_read_from(self):
        async def add(db):
            await db[SLEEVES].insert_one({"project_id": PID, "record_type": SLEEVE_INPUT, "created_at": "2026-12-28T10:00:00"})
        self._changed(add, SLEEVES)

    def test_the_hole_numbers_a_sleeve_screen_writes_rebuild_nothing(self):
        async def go():
            await server._takeoff_summary_for(PID)
            before = self.builds
            await server.db[SLEEVES].insert_one({"project_id": PID, "record_type": "sleeve_numbers", "given": []})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, before)
        self.run_async(go())

    def test_a_pass_that_replaces_the_rows_with_the_same_number(self):
        async def seed_and_replace(db):
            await db[WALLS].delete_many({"project_id": PID})
            await db[WALLS].insert_one({"project_id": PID, "created_at": "2026-12-16T11:00:00"})

        async def go():
            await server.db[WALLS].insert_one({"project_id": PID, "created_at": "2026-12-16T10:00:00"})
            await server._takeoff_summary_for(PID)
            before = self.builds
            await seed_and_replace(server.db)
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, before + 1)
        self.run_async(go())

    def test_a_page_of_the_index_changing_in_place(self):
        async def go():
            await server.db.document_page_index.insert_one(
                {"_id": "pg1", "project_id": PID, "file_id": "f1", "page_number": 1, "sheet_number": "A-101", "superseded_by": None})
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db.document_page_index.update_one({"_id": "pg1"}, {"$set": {"superseded_by": "pg2"}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 1)
            await server.db.document_page_index.update_one({"_id": "pg1"}, {"$set": {"sheet_number": "A-102"}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 2)
        self.run_async(go())

    def test_a_project_file_changing_in_place(self):
        async def go():
            await server.db.project_files.insert_one({"_id": "f1", "project_id": PID, "name": "AR.pdf", "drawing_track": "filed"})
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db.project_files.update_one({"_id": "f1"}, {"$set": {"drawing_track": "post_co"}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 1)
            await server.db.project_files.update_one({"_id": "f1"}, {"$set": {"is_deleted": True}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 2)
        self.run_async(go())

    def test_an_answered_set_question_changing(self):
        async def go():
            await server.db[PSQ.COLLECTION].insert_one({"_id": "q1", "project_id": PID, "status": PSQ.OPEN})
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db[PSQ.COLLECTION].update_one({"_id": "q1"}, {"$set": {"status": PSQ.ANSWERED, "answer": PSQ.REPLACES}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 1)
        self.run_async(go())

    def test_the_projects_plan_settings_changing(self):
        async def go():
            oid = server.to_query_id(PID)
            await server.db.projects.insert_one({"_id": oid, "name": "Bailey", "plan_settings": {"floor_to_floor_in": 120}})
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db.projects.update_one({"_id": oid}, {"$set": {"plan_settings": {"floor_to_floor_in": 132}}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 1)
        self.run_async(go())

    def test_the_record_of_a_reading_is_not_an_input_its_rows_are(self):
        """No build reads the record: a reading that only began, or failed, leaves the same takeoff."""
        async def go():
            await server.db[server.GLYPH_PASS_RUNS].insert_one({"project_id": PID, "result": "ok", "ended_at": "2026-12-16T10:00:00"})
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db[server.GLYPH_PASS_RUNS].update_one({"project_id": PID}, {"$set": {"ended_at": "2026-12-16T12:00:00"}})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n)
            await server.db[WALLS].insert_one({"project_id": PID, "created_at": "2026-12-16T12:00:00"})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n + 1)
        self.run_async(go())

    def test_another_projects_rows_do_not_rebuild_this_one(self):
        async def go():
            await server._takeoff_summary_for(PID)
            n = self.builds
            await server.db[WALLS].insert_one({"project_id": "someone-else", "created_at": "2026-12-16T10:00:00"})
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, n)
        self.run_async(go())

    def test_an_input_that_changes_during_a_build_is_not_served_as_current(self):
        async def go():
            counting = server._takeoff_for

            async def slow(project_id, queue=True):
                out = await counting(project_id, queue=queue)
                await server.db[WALLS].insert_one({"project_id": PID, "created_at": "2026-12-16T13:00:00"})
                return out
            server._takeoff_for = slow
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, 1)
            server._takeoff_for = counting
            await server._takeoff_summary_for(PID)       # the stored answer was built from the OLD fingerprint
            self.assertEqual(self.builds, 2)
        self.run_async(go())

    def test_the_route_is_served_from_the_cache(self):
        async def go():
            await server.get_project_takeoff_summary(PID, current_user={"role": "admin"})
            await server.get_project_takeoff_summary(PID, current_user={"role": "admin"})
        self.run_async(go())
        self.assertEqual(self.builds, 1)


if __name__ == "__main__":
    unittest.main()
