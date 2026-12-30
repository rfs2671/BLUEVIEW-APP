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
        for name in ("_MODEL3D_BEFORE", "_MODEL3D_STORED", "_MODEL3D_BUILDING", "_MODEL3D_SOON", "_MODEL3D_RISERS_LOCK", "_MODEL3D_WARMED", "_MODEL3D_PLANS"):
            p = patch.object(server, name, {})
            p.start()
            self.addCleanup(p.stop)
        real = server._model3d_inputs

        async def inputs(pid):
            return dict(await real(pid), registrations=T.REGS, levels={"filed": T.LEVELS, "post_co": None})
        for name, v in (("MODEL3D_WAIT_S", 20.0), ("MODEL3D_FIRST_WAIT_S", 20.0), ("MODEL3D_SOON_S", 0.05), ("_model3d_inputs", inputs)):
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

    def test_a_build_that_fails_is_an_error_and_is_tried_again(self):
        async def go():
            await self.seed()

            async def broken(pid):
                raise RuntimeError("no")
            with patch.object(server, "_model3d_build", broken), self.assertRaises(RuntimeError):
                await self.open()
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
            self.assertEqual(server._MODEL3D_BROKEN, set())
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
