"""WHO OPENS THE 3D BUILDING WHILE A NEWER ONE IS BEING MADE gets the one from before, whole, and is told so. A person's answer has the building made again
before anybody opens it; what comes out of the sleeve drawing is in a building from its first opening on; and a new server still has the last building.
Made-up rows, the in-memory database."""
import asyncio
import os
import sys
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

from test_plan_model3d_served_from_store import PID, T, TC, TheFileOnTheWire, _Harness, server  # noqa: E402


class _Fresh(_Harness):
    def setUp(self):
        super().setUp()
        for name in ("_MODEL3D_BEFORE", "_MODEL3D_STORED", "_MODEL3D_BUILDING", "_MODEL3D_SOON", "_MODEL3D_RISERS_LOCK", "_MODEL3D_WARMED", "_MODEL3D_PLANS", "_MODEL3D_BROKEN"):
            p = patch.object(server, name, {})
            p.start()
            self.addCleanup(p.stop)
        real = server._model3d_inputs

        async def inputs(pid):
            return dict(await real(pid), registrations=T.REGS, levels={"filed": T.LEVELS, "post_co": None})
        for name, v in (("MODEL3D_WAIT_S", 20.0), ("MODEL3D_FIRST_WAIT_S", 20.0), ("MODEL3D_SOON_S", 0.05), ("MODEL3D_REST_S", 0.0), ("_model3d_inputs", inputs)):
            p = patch.object(server, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.slow = None
        now = server._model3d_build

        async def build(pid):
            if self.slow:
                await self.slow.wait()
            return await now(pid)
        p = patch.object(server, "_model3d_build", build)
        p.start()
        self.addCleanup(p.stop)

    def hold(self):
        """From now on a build stands still until `slow` is set, and nobody is held for long."""
        self.slow = asyncio.Event()
        server.MODEL3D_WAIT_S = server.MODEL3D_FIRST_WAIT_S = 0.1

    async def finished(self):
        self.slow.set()
        while server._MODEL3D_BUILDING:
            await asyncio.sleep(0.01)
        server.MODEL3D_WAIT_S = server.MODEL3D_FIRST_WAIT_S = 20.0

    async def open(self):
        return await server.get_project_plan_model3d(PID, current_user={"id": "u1", "role": "admin", "company_id": "co_a"})

    async def new_wall(self, n=9):
        row = T.wall(n, "FLOOR_1", (300, 300, 600, 310), "filed")
        await self.db.plan_walls.insert_one(dict(row, project_id=PID, created_at="2026-12-22T10:00:00"))

    async def answered(self):
        await server._store_answer(self.db["plan_wall_answers"], "a1", 0, {"project_id": PID, "status": "answered", "answer": "yes"})


class TheOneFromBefore(_Fresh):
    def test_is_shown_whole_and_said_to_be_that_until_the_newer_one_is_there(self):
        async def go():
            await self.seed()
            first = await self.open()
            self.assertEqual((first["status"], first.get("preparing"), first.get("reason")), ("ready", None, None))
            await self.new_wall()
            self.hold()
            got = await asyncio.gather(self.open(), self.open())
            for m in got:
                self.assertTrue(m["preparing"])
                self.assertIn("from before", m["reason"])
                self.assertEqual(m["tracks"][0]["url"], first["tracks"][0]["url"])
            await self.finished()
            m = await self.open()
            self.assertNotIn("preparing", m)
            self.assertNotEqual(m["tracks"][0]["url"], first["tracks"][0]["url"])
            self.assertEqual(self.builds["model"], 2)                     # one each, however many asked
        asyncio.run(go())

    def test_a_new_server_has_the_last_building_to_show(self):
        async def go():
            await self.seed()
            first = await self.open()
            await server._model3d_warm(PID)
            for memory in (server._MODEL3D_SERVED, server._MODEL3D_BEFORE, server._MODEL3D_PLANS, TC._LOCK_BY_KEY):
                memory.clear()
            self.assertEqual(await self.open(), first)                    # nothing changed: it is sent as it is and not made again
            self.assertEqual(self.builds["model"], 1)
            for memory in (server._MODEL3D_SERVED, server._MODEL3D_BEFORE, server._MODEL3D_PLANS, TC._LOCK_BY_KEY):
                memory.clear()
            await self.new_wall()
            self.hold()
            m = await self.open()
            self.assertTrue(m["preparing"])
            self.assertEqual(m["tracks"][0]["url"], first["tracks"][0]["url"])
            kept = await server._model3d_before(PID)
            self.assertEqual(kept["files"]["filed"]["etag"], first["tracks"][0]["url"].split("v=")[1])
            self.assertEqual(sorted(server._MODEL3D_PLANS[PID]), sorted(kept["plans"]))
            await self.finished()
        asyncio.run(go())

    def test_with_none_from_before_it_is_said_to_be_on_its_way_and_nothing_is_missing_in_silence(self):
        async def go():
            await self.seed()
            self.hold()
            m = await self.open()
            self.assertEqual((m["status"], m["preparing"], m["tracks"]), ("not_ready", True, []))
            self.assertIn("being prepared", m["reason"])
            await self.finished()
            self.assertEqual((await self.open())["status"], "ready")
            self.assertEqual(self.builds["model"], 1)
        asyncio.run(go())

    def test_a_first_build_that_fails_is_said_and_is_tried_again(self):
        async def go():
            await self.seed()

            async def broken(pid):
                raise RuntimeError("no")
            with patch.object(server, "_model3d_build", broken):
                m = await self.open()
            self.assertEqual((m["status"], m["tracks"]), ("not_ready", []))
            self.assertIn("could not be made", m["reason"])
            await asyncio.sleep(0)
            self.assertEqual((await self.open())["status"], "ready")
        asyncio.run(go())


    def test_one_that_failed_is_not_promised_in_a_minute(self):
        async def go():
            await self.seed()
            await self.open()
            await self.new_wall()

            async def broken(pid):
                await self.slow.wait()
                raise RuntimeError("no")
            self.hold()
            with patch.object(server, "_model3d_build", broken):
                self.assertIn("being prepared", (await self.open())["reason"])
                self.slow.set()
                while server._MODEL3D_BUILDING:
                    await asyncio.sleep(0.01)
                self.hold()
                self.assertIn("could not be made", (await self.open())["reason"])
                self.slow.set()
                while server._MODEL3D_BUILDING:
                    await asyncio.sleep(0.01)
            await self.finished()
            self.assertIsNone((await self.open()).get("reason"))
            self.assertEqual(server._MODEL3D_BROKEN, {})
        asyncio.run(go())

    def test_one_that_fails_at_once_sends_the_one_from_before_and_is_not_made_at_every_opening(self):
        async def go():
            await self.seed()
            first = await self.open()
            await self.new_wall()
            tried = []

            async def broken(pid):
                tried.append(1)
                raise MemoryError()
            with patch.object(server, "_model3d_build", broken):
                for _ in range(8):
                    m = await self.open()
                    self.assertEqual((m["status"], m["tracks"][0]["url"]), ("ready", first["tracks"][0]["url"]))
                    self.assertIn("could not be made", m["reason"])
                self.assertEqual(len(tried), server.MODEL3D_TRIES)
                with patch.object(server, "MODEL3D_REST_S", 60.0):
                    await self.new_wall(10)                       # other drawings: that is another building
                    await self.open()
                    await self.open()
                self.assertEqual(len(tried), server.MODEL3D_TRIES + 1)
            await self.new_wall(11)
            self.assertNotIn("preparing", await self.open())
        asyncio.run(go())

    def test_the_sheets_that_could_not_be_read_are_named_with_it(self):
        from lib import plan_set_health as PH

        async def not_read(pid):
            return [{"sheet": "A-9"}]

        async def go():
            await self.seed()
            with patch.object(server, "_sheets_not_read_kept", not_read), patch.object(PH, "add_to_model", lambda out, sheets: dict(out, named=[s["sheet"] for s in sheets])):
                self.assertEqual((await self.open())["named"], ["A-9"])
                await self.new_wall()
                self.hold()
                m = await self.open()
                self.assertEqual((m["preparing"], m["named"]), (True, ["A-9"]))
                await self.finished()
        asyncio.run(go())


class TheStoredOne(_Fresh):
    def forget(self):
        for memory in (server._MODEL3D_SERVED, server._MODEL3D_BEFORE, server._MODEL3D_PLANS, server._MODEL3D_STORED, TC._LOCK_BY_KEY):
            memory.clear()

    async def row(self):
        return await self.db[server.MODEL3D_KEPT].find_one({"_id": PID})

    def test_goes_when_the_drawings_give_no_building_any_more(self):
        async def go():
            await self.seed()
            await self.open()
            await server._model3d_warm(PID)
            self.assertTrue(await self.row())
            for name in ("plan_walls", "plan_structural", "plan_stacks"):
                await self.db[name].delete_many({"project_id": PID})
            self.assertEqual((await self.open())["status"], "not_ready")
            await server._model3d_warm(PID)
            self.assertIsNone(await self.row())
            self.forget()
            await self.new_wall()
            self.hold()
            self.assertEqual((await self.open())["tracks"], [])
            await self.finished()
        asyncio.run(go())

    def test_is_never_an_older_one_over_a_newer(self):
        async def go():
            await self.seed()
            await self.open()
            old = server._MODEL3D_SERVED[PID]
            await self.new_wall()
            await self.open()
            new = server._MODEL3D_SERVED[PID]
            await server._model3d_keep(PID, new[1])
            server._MODEL3D_SERVED[PID] = old                       # another server that finished late
            server._MODEL3D_STORED.clear()
            await server._model3d_keep(PID, old[1])
            self.assertEqual((await self.row())["of"], new[0])
            from datetime import datetime, timedelta, timezone      # the next version of the app stored one: this one leaves it
            await self.db[server.MODEL3D_KEPT].update_one({"_id": PID}, {"$set": {"release": "next", "since": datetime.now(timezone.utc) + timedelta(hours=1), "of": "x"}})
            server._MODEL3D_SERVED[PID] = new
            await server._model3d_keep(PID, new[1])
            self.assertEqual((await self.row())["of"], "x")
        asyncio.run(go())

    def test_is_the_file_of_a_building_that_fell_out_of_memory(self):
        async def go():
            await self.seed()
            told = (await self.open())["tracks"][0]["url"].split("v=")[1]
            await server._model3d_warm(PID)
            await self.new_wall()
            self.forget()
            from starlette.requests import Request
            r = await server.get_project_plan_model3d_glb(PID, "filed", Request({"type": "http", "headers": []}), v=told, current_user={"id": "u1", "role": "admin", "company_id": "co_a"})
            self.assertIn(told, r.headers["etag"])
        asyncio.run(go())

    def test_belongs_to_its_project_and_few_are_held_in_memory(self):
        self.assertIn(server.MODEL3D_KEPT, server._PROJECT_OWNED_COLLECTIONS)
        self.assertLessEqual(server._MODEL3D_SERVED_MAX + server._MODEL3D_BEFORE_MAX, 8)
        for i in range(9):
            server._model3d_remember(f"p{i}", {"plans": {}, "files": {}, "summary": {}})
        self.assertLessEqual(len(server._MODEL3D_BEFORE), server._MODEL3D_BEFORE_MAX)


class TheKeyOfTheSleeveDrawing(_Fresh):
    def test_is_moved_by_walls_and_doors_and_by_nothing_the_3d_keeps_for_itself(self):
        from lib import plan_model3d as M3

        async def go():
            await self.seed()
            was = await server._sleeve_arch_read(PID)
            for kind in (M3.RECORD_RISERS, "model3d_lines"):
                await self.db[M3.COLLECTION].insert_one({"project_id": PID, "record_type": kind, "created_at": "2026-12-28T10:00:00"})
            self.assertEqual(await server._sleeve_arch_read(PID), was)
            await self.db[M3.COLLECTION].insert_one({"project_id": PID, "record_type": M3.RECORD_DOORS, "created_at": "2026-12-28T11:00:00"})
            now = await server._sleeve_arch_read(PID)
            self.assertNotEqual(now, was)
            await self.db.plan_walls.delete_many({"project_id": PID})
            await self.db.plan_walls.insert_one({"project_id": PID, "payload": {"kind": "wall"}, "created_at": "2026-12-28T12:00:00"})
            self.assertNotEqual(await server._sleeve_arch_read(PID), now)
        asyncio.run(go())


class AnAnswer(_Fresh):
    def test_has_the_building_made_again_before_anybody_opens_it_and_once_for_many(self):
        async def go():
            await self.seed()
            await self.open()
            await self.new_wall()
            with patch.object(server, "_nobody_is_waiting", lambda q=0.0: True):
                for n in range(4):
                    await server._store_answer(self.db["plan_wall_answers"], f"a{n}", 0, {"project_id": PID, "status": "answered", "answer": "yes"})
                for _ in range(300):
                    await asyncio.sleep(0.01)
                    if self.builds["model"] == 2 and not server._MODEL3D_SOON:
                        break
                await asyncio.sleep(0.15)
            self.assertEqual(self.builds["model"], 2)
            self.assertNotIn("preparing", await self.open())
            self.assertEqual(self.builds["model"], 2)
        asyncio.run(go())

    def test_builds_nothing_while_a_reading_runs(self):
        async def go():
            await self.seed()

            async def reading():
                return True
            with patch.object(server, "_drawings_being_read", reading):
                await self.answered()
                await asyncio.sleep(0.2)
            self.assertEqual(self.builds["model"], 0)
        asyncio.run(go())


class TheRisersOfTheSleeveDrawing(_Fresh):
    def test_are_taken_out_before_the_first_building_is_shown(self):
        async def go():
            await self.seed()
            order = []

            async def risers(pid):
                order.append("risers")
                return True
            real = server._model3d_build

            async def build(pid):
                order.append("building")
                return await real(pid)
            with patch.object(server, "_model3d_make_risers", risers), patch.object(server, "_model3d_build", build):
                await self.open()
            self.assertEqual(order[:2], ["risers", "building"])
        asyncio.run(go())

    def _two_versions(self, rest_s, openings):
        """Two versions of the app side by side, opened by turns, while the risers cannot be taken out: (rows written, {version: the marks its building was kept against, in order})."""
        from lib import plan_model3d as M3, plan_model3d_systems as SY, plan_sleeve_store as SL
        wrote, marks = [], {"one": [], "two": []}

        async def go():
            await self.seed()
            await self.db[SL.COLLECTION].insert_one({"project_id": PID, "record_type": SL.R_INPUT, "track": "filed", "data": b"broken", "created_at": "2026-12-20T10:00:00"})
            for _ in range(openings):
                for sha in marks:
                    with patch.object(server, "_code_sha", lambda sha=sha: sha), patch.object(SY, "RISERS_REST_S", rest_s):
                        wrote.append(await server._model3d_make_risers(PID))
                        of = await server._model3d_fingerprint(PID)
                        if marks[sha][-1:] != [of]:
                            marks[sha].append(of)
            rows = await self.db[M3.COLLECTION].find({"project_id": PID, "record_type": M3.RECORD_RISERS}).to_list(9)
            self.assertEqual(len(rows), 1)
            for sha in marks:
                with patch.object(server, "_code_sha", lambda sha=sha: sha):
                    self.why = (await server._model3d_risers(PID))[1]["filed"]
        asyncio.run(go())
        return sum(wrote), marks

    def test_that_fail_are_not_tried_without_end_by_two_versions_of_the_app(self):
        n, marks = self._two_versions(300, 12)                      # nobody's rest is over: one try each
        self.assertEqual(n, 2)
        self.assertEqual({k: len(v) for k, v in marks.items()}, {"one": 1, "two": 1})

    def test_that_fail_every_time_are_given_up_by_each_version_for_itself(self):
        from lib import plan_model3d_systems as SY
        n, marks = self._two_versions(0, 12)
        self.assertEqual(n, 2 * SY.RISERS_TRIES)
        self.assertEqual({k: len(v) for k, v in marks.items()}, {"one": 2, "two": 2})        # "tries again by itself", then "tried several times"
        self.assertEqual(self.why, SY.RISERS_FAILED)

    def test_a_row_of_an_earlier_version_still_says_how_often_it_tried(self):
        from datetime import datetime, timezone
        from lib import plan_model3d_systems as SY
        now = datetime(2026, 12, 30, tzinfo=timezone.utc)
        old = {"failed": True, "tries": 3, "release": "one", "created_at": datetime(2026, 12, 29)}
        self.assertFalse(SY.try_again(old, "one", now))
        self.assertTrue(SY.try_again(old, "two", now))
        self.assertEqual(SY.one_more(old, "two", now), [["one", 3, old["created_at"]], ["two", 1, now]])


class TheFile(TheFileOnTheWire):
    def test_a_screen_told_of_the_one_from_before_gets_that_very_file(self):
        old = self.url()
        first = self.c.get(old).content
        self.more = [T.wall(9, "FLOOR_1", (300, 300, 600, 310))]
        asyncio.run(self.db.plan_walls.insert_one({"project_id": PID, "created_at": "2026-12-22T10:00:00"}))
        asyncio.run(server._model3d_served(PID))                     # made meanwhile, and nobody was told of it yet
        self.assertEqual(self.c.get(old).content, first)


for _name in [n for n in dir(TheFileOnTheWire) if n.startswith("test_")]:       # (they run where they stand)
    setattr(TheFile, _name, None)
del TheFileOnTheWire, _Harness

if __name__ == "__main__":
    unittest.main()
