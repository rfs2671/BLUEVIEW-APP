"""What a stored takeoff or 3D building is kept against, and when one is built ahead of anybody asking.

KEPT AGAINST WHAT IT IS MADE FROM, AND NOTHING ELSE. A Sync stamps every file row even when no file changed, so a store
kept against whole rows was thrown away each time somebody pressed it: the next open waited for the full build and got the
same bytes. The real sync runs here (its Dropbox is a stand-in), the fields it writes are taken from what it wrote, and
the fields a build is made from are taken from what the build asked the database for: neither is a list somebody kept.

BUILT AHEAD, BEHIND EVERYBODY ELSE: the few projects a person opened last, one at a time with a rest between, waiting for
people's requests and never while a drawing reading runs."""
import asyncio
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_plan_model3d_served_from_store as X  # noqa: E402  (its made-up building; it sets the environment)
from async_fake_mongo import AsyncFakeCollection  # noqa: E402
from lib import plan_takeoff_cache as TC  # noqa: E402

server, PID, OTHER = X.server, X.PID, X.OTHER


class _Answer:
    def __init__(self, status=200, data=None, content=b""):
        self.status_code, self._data, self.content = status, data, content

    def json(self):
        return self._data


def asked_of(collection, build):
    """The fields of one collection's rows `build` asks for or picks rows by."""
    asked = set()

    def paths(flt):
        for k, v in (flt or {}).items():
            if k in ("$or", "$and"):
                for x in v:
                    paths(x)
            else:
                asked.add(k)
    real = {n: getattr(AsyncFakeCollection, n) for n in ("find", "find_one", "count_documents")}

    def watched(name):
        def f(self_, flt=None, projection=None, **k):
            if self_.name == collection:
                paths(flt)
                got = {f for f, v in (projection or {}).items() if v}
                asked.update(got or ({"<whole row>"} if name != "count_documents" else ()))
            return real[name](self_, flt, projection, **k) if name != "count_documents" else real[name](self_, flt, **k)
        return f

    async def go():
        with patch.multiple(AsyncFakeCollection, **{n: watched(n) for n in real}):
            await build()
        return asked - {"_id", "project_id"}
    return go()


class ASyncThatChangesNothingBuildsNothing(X._Whole):
    async def seed(self):
        await super().seed()
        for fid, name, h in (("f1", "AR.pdf", "h1"), ("f2", "AR 2.pdf", "h2")):
            await self.db.project_files.update_one({"_id": fid}, {"$set": {
                "company_id": "co_a", "dropbox_path": "/job/" + name.lower(), "dropbox_content_hash": h,
                "r2_key": f"co_a/{PID}/{name}", "cache_version": 1, "created_at": "2026-12-01"}})

    async def ask(self):
        await server._model3d_served(PID)
        await server._takeoff_summary_for(PID)
        await server._spot_blockers(PID)

    async def sync(self, hashes):
        """The app's own sync, over a stand-in Dropbox. The fields it wrote on the file rows."""
        entries = [{".tag": "file", "name": n, "path_lower": "/job/" + n.lower(), "content_hash": h, "size": 9,
                    "server_modified": "2026-12-23T10:00:00Z"} for n, h in hashes.items()]

        async def dropbox(_company, _verb, url, **_k):
            return _Answer(content=b"%PDF") if "download" in url else _Answer(data={"entries": entries, "has_more": False})
        wrote, real = set(), AsyncFakeCollection.update_one

        async def update_one(self_, flt, update, *a, **k):
            if self_.name == "project_files":
                wrote.update(update.get("$set") or {})
            return await real(self_, flt, update, *a, **k)
        with patch.object(server, "dropbox_api_call", dropbox), patch.object(server, "_r2_client", object()), \
                patch.object(server, "_upload_to_r2", lambda *_a: "https://files.test/new"), \
                patch.object(server, "QWEN_API_KEY", ""), patch.object(AsyncFakeCollection, "update_one", update_one):
            await server._sync_project_to_r2(PID, "co_a", "/job")
        run = self.db.dropbox_sync_runs.docs[-1]
        self.assertEqual((run["status"], run["synced"], run["failed"]), ("complete", len(hashes), 0))
        return wrote

    def test_pressing_sync_three_times(self):
        async def go():
            await self.seed()
            await self.ask()
            deck = await server._deck_fingerprint(PID)
            for _ in range(3):
                self.assertEqual(await self.sync({"AR.pdf": "h1", "AR 2.pdf": "h2"}), {"last_synced_at", "copy_failed"})
                await self.ask()
                self.assertEqual(self.builds, {"model": 1, "takeoff": 1})
                self.assertEqual(await server._deck_fingerprint(PID), deck, "the wall height questions are read again")
        asyncio.run(go())

    def test_no_field_the_sync_writes_builds_anything_unless_the_build_is_made_from_it(self):
        async def go():
            await self.seed()
            made_from = await asked_of("project_files", lambda: server._takeoff_summary_build(PID))
            wrote = await self.sync({"AR.pdf": "a new file", "AR 2.pdf": "h2"})
            self.assertLessEqual({"last_synced_at", "updated_at", "dropbox_content_hash", "size", "modified", "r2_url",
                                  "cache_version", "source"}, wrote)
            await self.ask()
            built = dict(self.builds)
            tried = 0
            # and what the app itself stamps on a file: pages counted, zoom pictures made, the same track set again
            for f in sorted(wrote - made_from - {"project_id"}) + ["page_count", "tiles.state", "drawing_track_set_at",
                                                                   "index_status.at"]:
                for value in ("changed", "changed again"):
                    await self.db.project_files.update_one({"_id": "f1"}, {"$set": {f: value}})
                    await self.ask()
                    self.assertEqual(self.builds, built, f)
                tried += 1
            self.assertGreater(tried, 11)
        asyncio.run(go())

    def test_a_changed_file_is_built_when_its_pages_are_read_again(self):
        """The drawing the build is made from is what was READ. Until the new file is, the answer is the same one."""
        async def go():
            await self.seed()
            await self.ask()
            built = dict(self.builds)
            await self.sync({"AR.pdf": "a new file", "AR 2.pdf": "h2"})
            await self.ask()
            self.assertEqual(self.builds, built)
            rows = [dict(r) for r in self.db[server.PLAN_RECORDS].docs if r["file_id"] == "f1"]
            await self.db[server.PLAN_RECORDS].delete_many({"project_id": PID, "file_id": "f1"})
            for r in rows:
                await self.db[server.PLAN_RECORDS].insert_one(dict(r, created_at="2026-12-23T11:00:00"))
            await self.ask()
            self.assertEqual(self.builds, {k: n + 1 for k, n in built.items()})
        asyncio.run(go())


class AStoreIsKeptAgainstWhatItIsMadeFrom(X._Whole):
    BUILDS = {"model": (lambda: server._model3d_build(PID), lambda: server._model3d_served(PID)),
              "takeoff": (lambda: server._takeoff_summary_build(PID), lambda: server._takeoff_summary_for(PID))}

    async def seed(self):
        """And a slab note: only then does the takeoff ask whether a page's words are the sheet's own (text_source)."""
        await super().seed()
        await self.db[server.PLAN_RECORDS].insert_one({
            "_id": "slab", "project_id": PID, "created_at": "2026-12-20T10:00:00", "file_id": "f1", "source": "text",
            "record_type": "text", "page_id": "pg2", "sheet_number": "A-300", "ordinal": 20,
            "quote": "TYPICAL SLAB THICKNESS 8\""})

    def _each_field(self, collection, which, values):
        """Every field the build asks for makes it build again; every other field of the row does not, and the server's
        own list names no field the build has no use for."""
        listed = {"project_files": {"model": server._LIVE_FILE_FIELDS, "takeoff": server._TAKEOFF_FILE_FIELDS},
                  "document_page_index": {"model": server._MODEL_PAGE_FIELDS,
                                          "takeoff": server._TAKEOFF_PAGE_FIELDS}}[collection][which]
        build, ask = self.BUILDS[which]
        # a new version of the file being put in place: the build finishes that first (server._finish_switches)
        values = {"switching": {"old": {}, "read_hash": "h9", "read_at": None, "read_version_at": None,
                                "read_r2_key": None}, **values}

        async def go():
            await self.seed()
            made_from = await asked_of(collection, build)
            self.assertNotIn("<whole row>", made_from, "name the fields: a whole row is changed by things nobody reads")
            self.assertEqual(sorted(made_from), sorted(listed))
            row = {"_id": self.db[collection].docs[0]["_id"]}
            await ask()
            for f in sorted(made_from | set(values) - {"switching"}):
                if f == "file_id":
                    continue                                    # which file a page belongs to never changes
                await ask()                                     # settled again after the one before
                before = self.builds[which]
                await self.db[collection].update_one(row, {"$set": {f: values.get(f, "changed")}})
                await ask()
                self.assertEqual(self.builds[which] - before, int(f in made_from), f)
        asyncio.run(go())

    def test_a_file_and_the_building(self):
        self._each_field("project_files", "model", {"last_synced_at": "x", "updated_at": "x", "name": "x"})

    def test_a_file_and_the_takeoff(self):
        self._each_field("project_files", "takeoff", {"last_synced_at": "x", "updated_at": "x", "r2_url": "x"})

    def test_a_page_and_the_building(self):
        self._each_field("document_page_index", "model", {"summary": "x", "sheet_title": "x", "indexed_at": "x"})

    def test_a_page_and_the_takeoff(self):
        """The page's words are the one exception: they are not fetched on every open; indexed_at, which every
        reading of a page writes with them, stands for them."""
        real = asked_of

        async def asked(collection, build):
            got = await real(collection, build)
            words = set(server._PAGE_WORDS)
            return (got - words) | ({"indexed_at"} if got & words else set())
        with patch(__name__ + ".asked_of", asked):
            self._each_field("document_page_index", "takeoff", {
                "summary": "x", "page_jpeg_r2_key": "x", "embedding": "x", "title_read": {"status": "changed"}})

    def test_a_collection_the_building_does_not_read(self):
        """The census in test_plan_model3d_served_from_store holds the other way round: everything read rebuilds it."""
        async def go():
            await self.seed()
            # a set whose drawing layers do not name its walls: the building reads the people's wall answers too
            await self.db["plan_walls"].insert_one({"project_id": PID, "created_at": "2026-12-20T10:00:00",
                                                    "payload": {"kind": "oracle_proof", "track": "filed"}})
            asked = {}
            for which, (build, ask) in self.BUILDS.items():
                asked[which] = await self.read_by(build)
                await ask()
            only_takeoff = asked["takeoff"] - asked["model"] - {"projects"}
            self.assertGreaterEqual(len(only_takeoff), 6)
            built = dict(self.builds)
            for coll in sorted(only_takeoff):
                await self.db[coll].insert_one({"project_id": PID, "created_at": "2026-12-23T10:00:00", "status": "answered"})
                await server._model3d_served(PID)
                self.assertEqual(self.builds, built, coll)
        asyncio.run(go())

    def test_a_reading_that_starts_or_ends_with_no_new_rows(self):
        async def go():
            await self.seed()
            await self.BUILDS["model"][1]()
            await self.BUILDS["takeoff"][1]()
            built = dict(self.builds)
            for doc in ({"result": "running", "started_at": "1"}, {"result": "failed", "ended_at": "2"}):
                await self.db[server.GLYPH_PASS_RUNS].delete_many({"project_id": PID})
                await self.db[server.GLYPH_PASS_RUNS].insert_one(dict(doc, project_id=PID))
                await self.BUILDS["model"][1]()
                await self.BUILDS["takeoff"][1]()
                self.assertEqual(self.builds, built, doc)
        asyncio.run(go())


class BuiltAheadBehindEverybodyElse(X._Harness):
    THIRD, FOURTH, FIFTH = ("6aec95dc5f32370e00faac%02d" % n for n in (11, 12, 13))

    def setUp(self):
        super().setUp()
        self.at = []                                            # (project, when its 3D building or takeoff was begun)
        real_m, real_t = server._model3d_build, server._takeoff_for

        async def model(pid):
            self.at.append((pid, time.monotonic()))
            return await real_m(pid)

        async def takeoff(pid, queue=True):
            self.at.append((pid, time.monotonic()))
            return await real_t(pid, queue=queue)
        for name, value in (("_model3d_build", model), ("_takeoff_for", takeoff), ("PLAN_WARM_AFTER_S", 0),
                            ("PLAN_WARM_PAUSE_S", 0), ("PLAN_WARM_QUIET_S", 0), ("PLAN_WARM_LOOK_S", 0.01),
                            ("PLAN_WARM_GIVE_UP_S", 60), ("_SERVING", {"now": 0, "last": 0.0}), ("_PLANS_OPENED", {})):
            p = patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)
        server._GLYPH_PASS_RUNNING.clear()

    async def projects(self, opened, result="ok"):
        for pid, days, extra in opened:
            at = {} if days is None else {"plans_opened_at": datetime.now(timezone.utc) - timedelta(days=days)}
            await self.db.projects.insert_one({"_id": server.to_query_id(pid), "name": "Another", **at, **extra})
            if result:
                await self.db[server.GLYPH_PASS_RUNS].insert_one({"project_id": pid, "result": result, "ended_at": "1"})

    def built(self):
        return list(dict.fromkeys(p for p, _t in self.at))

    async def for_a_moment(self, seconds=0.2):
        """Start it, and see what it built after a moment."""
        t = asyncio.create_task(server._warm_plans_after_a_deploy())
        await asyncio.sleep(seconds)
        return t

    def test_only_the_newest_few_a_person_opened_lately(self):
        async def go():
            gone, unopened, unread = ("6aec95dc5f32370e00faac%02d" % n for n in (21, 22, 23))
            await self.projects([(OTHER, 3, {}), (PID, 1, {}), (self.THIRD, 2, {}), (self.FOURTH, 4, {}),
                                 (self.FIFTH, 60, {}), (gone, 0, {"is_deleted": True}), (unopened, None, {})])
            await self.projects([(unread, 0, {})], result=None)
            await server._warm_plans_after_a_deploy()
            self.assertEqual(server.PLAN_WARM_PROJECTS, 3)
            self.assertEqual(self.built(), [PID, self.THIRD, OTHER])        # the one opened last first
            self.assertEqual(list(server._MODEL3D_SERVED), [PID, self.THIRD, OTHER])
            built = dict(self.builds)
            await server._model3d_served(PID)
            await server._takeoff_summary_for(PID)
            self.assertEqual(self.builds, built, "the first open waits all the same")
            with patch.object(server, "PLAN_WARM_PROJECTS", 9):
                server._MODEL3D_SERVED.clear()
                await server._warm_plans_after_a_deploy()
            self.assertNotIn(self.FIFTH, server._MODEL3D_SERVED, "nobody opened it for two months")
        asyncio.run(go())

    def test_opening_is_a_person_asking_and_is_written_down_once(self):
        async def go():
            await self.projects([(PID, None, {}), (OTHER, None, {})])
            await server._warm_model3d(PID)
            await server._warm_takeoff_summary(PID)
            self.assertNotIn("plans_opened_at", self.db.projects.docs[0], "nobody opened it: the server did")
            await server.get_project_plan_model3d(PID, current_user={"role": "demo"})
            self.assertNotIn("plans_opened_at", self.db.projects.docs[0], "a demo account writes nothing")
            for pid, route in ((PID, server.get_project_plan_model3d), (OTHER, server.get_project_takeoff_summary)):
                await route(pid, current_user={"role": "admin"})
                await route(pid, current_user={"role": "admin"})
            self.assertEqual(len(self.db.projects.writes), 4)               # two projects made, two openings
            for p in self.db.projects.docs:
                self.assertLess((datetime.now(timezone.utc) - p["plans_opened_at"]).total_seconds(), 60)

            async def refused(*_a, **_k):
                raise ConnectionError("no")
            server._PLANS_OPENED.clear()
            with patch.object(self.db.projects, "update_one", refused):     # a note nobody waits for
                self.assertIn("tracks", await server.get_project_plan_model3d(PID, current_user={"role": "admin"}))
        asyncio.run(go())

    def test_it_rests_between_two_projects(self):
        async def go():
            await self.projects([(PID, 1, {}), (OTHER, 2, {}), (self.THIRD, 3, {})])
            with patch.object(server, "PLAN_WARM_PAUSE_S", 0.3):
                await server._warm_plans_after_a_deploy()
            first = {p: t for p, t in reversed(self.at)}
            last = dict(self.at)
            self.assertGreaterEqual(first[OTHER] - last[PID], 0.28)
            self.assertGreaterEqual(first[self.THIRD] - last[OTHER], 0.28)
        asyncio.run(go())
        with open(server.__file__, encoding="utf-8") as f:
            self.assertRegex(f.read(), r"\nPLAN_WARM_PAUSE_S = [1-9]\d")

    def test_it_waits_while_somebody_is_being_answered_and_for_a_quiet_moment_after(self):
        async def go():
            await self.projects([(PID, 1, {})])
            server._SERVING["now"] = 1
            with patch.object(server, "PLAN_WARM_QUIET_S", 0.3):
                t = await self.for_a_moment()
                self.assertEqual(self.at, [])
                server._SERVING.update(now=0, last=time.monotonic())
                done = time.monotonic()
                await t
            self.assertGreaterEqual(self.at[0][1] - done, 0.28)
            self.assertIn(PID, server._MODEL3D_SERVED)
        asyncio.run(go())

    def test_a_request_is_counted_while_it_is_answered_and_a_health_check_is_nobody(self):
        import httpx

        async def go():
            seen = {}
            real = server.guard_hangup

            async def watched(request, call):
                seen[request.url.path] = server._SERVING["now"]
                return await real(request, call)
            with patch.object(server, "guard_hangup", watched):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as c:
                    await c.get("/api/nothing-here")
                    last = server._SERVING["last"]
                    await c.get("/api/version")
                    await c.get("/api/health")
            self.assertEqual(seen, {"/api/nothing-here": 1, "/api/version": 0, "/api/health": 0})
            self.assertEqual((server._SERVING["now"], server._SERVING["last"]), (0, last))
            self.assertGreater(last, 0)
        asyncio.run(go())

    def test_a_build_under_way_lets_people_go_first_but_never_the_person_waiting_for_it(self):
        async def go():
            await self.seed()
            del self.db.projects.docs[0]
            await self.projects([(PID, 1, {})])
            began, go_on = asyncio.Event(), asyncio.Event()
            real = server._takeoff_for

            async def slow(pid, queue=True):
                began.set()
                await go_on.wait()
                return await real(pid, queue=queue)
            with patch.object(server, "_takeoff_for", slow):
                t = asyncio.create_task(server._warm_plans_after_a_deploy())
                await began.wait()
                server._SERVING["now"] = 1                       # somebody opens another screen
                go_on.set()
                await asyncio.sleep(0.3)
                self.assertNotIn(PID, TC.CACHE, "it went on in front of that person")
                got = await asyncio.wait_for(server._takeoff_summary_for(PID), 30)  # and now wants this very list
                self.assertIn("checked", got)
                self.assertEqual(self.builds["takeoff"], 1, "built twice")
                server._SERVING["now"] = 0
                await t
            # a person's own build never waits for anybody
            TC.CACHE.clear()
            server._SERVING["now"] = 5
            await asyncio.wait_for(server._takeoff_summary_for(PID), 30)
        asyncio.run(go())

    def _never_while(self, begin, end):
        async def go():
            await self.projects([(PID, 1, {})])
            await begin()
            begun, real = [], server._warm_takeoff_summary

            async def watched(pid):
                begun.append(pid)
                await real(pid)
            with patch.object(server, "_warm_takeoff_summary", watched):
                t = await self.for_a_moment()
                self.assertEqual(begun, [], "begun, if only to be dropped again")
                self.assertFalse(t.done())
                await end()
                await asyncio.wait_for(t, 30)
            self.assertIn(PID, server._MODEL3D_SERVED)
        asyncio.run(go())

    def test_never_while_a_reading_runs_here(self):
        async def begin():
            server._GLYPH_PASS_RUNNING.add(OTHER)

        async def end():
            server._GLYPH_PASS_RUNNING.discard(OTHER)
        self._never_while(begin, end)

    def test_never_while_the_server_before_this_one_still_reads(self):
        runs = lambda: self.db[server.GLYPH_PASS_RUNS]          # noqa: E731

        async def begin():
            await runs().insert_one({"_id": "r", "project_id": OTHER, "result": "running",
                                     "heartbeat_at": datetime.now(timezone.utc)})

        async def end():                                        # no beat for an hour: that one died
            await runs().update_one({"_id": "r"}, {"$set": {"heartbeat_at": datetime.now(timezone.utc) - timedelta(hours=1)}})
        self._never_while(begin, end)

    def _never_while_a_file_is(self, status):
        async def begin():
            await self.db[server.PLAN_INDEX_JOBS].insert_one({"_id": "j", "project_id": OTHER, "status": status})

        async def end():
            await self.db[server.PLAN_INDEX_JOBS].update_one({"_id": "j"}, {"$set": {"status": "done"}})
        self._never_while(begin, end)

    def test_never_while_a_file_is_read(self):
        self._never_while_a_file_is("running")

    def test_never_while_a_file_waits_to_be_read(self):
        self._never_while_a_file_is("queued")

    def test_when_it_cannot_tell_it_does_not_build_and_it_gives_up(self):
        async def go():
            await self.projects([(PID, 1, {})])

            async def refused(*_a, **_k):
                raise ConnectionError("no")
            with patch.object(self.db[server.PLAN_INDEX_JOBS], "find_one", refused), \
                    patch.object(server, "PLAN_WARM_GIVE_UP_S", 0.2):
                await asyncio.wait_for(server._warm_plans_after_a_deploy(), 30)
            self.assertEqual(self.at, [])
            with patch.object(server, "db", None):
                await server._warm_plans_after_a_deploy()        # and it never raises
        asyncio.run(go())

    def test_a_reading_that_starts_in_the_middle_ends_the_build(self):
        async def go():
            await self.projects([(PID, 1, {})])
            began, state = asyncio.Event(), {"n": 0}
            real = server._takeoff_for

            async def slow(pid, queue=True):
                state["n"] += 1
                began.set()
                if state["n"] == 1:
                    await asyncio.sleep(60)
                return await real(pid, queue=queue)
            with patch.object(server, "_takeoff_for", slow):
                t = asyncio.create_task(server._warm_plans_after_a_deploy())
                await began.wait()
                server._GLYPH_PASS_RUNNING.add(PID)
                await asyncio.sleep(0.2)
                self.assertFalse(TC._lock_for(TC.CACHE, PID).locked(), "it is still building")
                self.assertEqual((state["n"], dict(TC.CACHE)), (1, {}))
                server._GLYPH_PASS_RUNNING.discard(PID)
                await asyncio.wait_for(t, 30)                    # and takes it up again after the reading
            self.assertIn(PID, TC.CACHE)
        asyncio.run(go())

    def test_a_build_somebody_waits_for_is_that_persons_and_goes_on(self):
        async def go():
            await self.projects([(PID, 1, {})])
            began, go_on, begun = asyncio.Event(), asyncio.Event(), []
            real = server._takeoff_for

            async def slow(pid, queue=True):
                began.set()
                begun.append(pid)
                await go_on.wait()
                return await real(pid, queue=queue)
            with patch.object(server, "_takeoff_for", slow):
                t = asyncio.create_task(server._warm_plans_after_a_deploy())
                await began.wait()
                person = asyncio.create_task(server._takeoff_summary_for(PID))
                while not TC.somebody_waits(PID):
                    await asyncio.sleep(0)
                server._GLYPH_PASS_RUNNING.add(PID)
                await asyncio.sleep(0.2)
                go_on.set()
                await asyncio.wait_for(person, 30)
                self.assertEqual(begun, [PID], "dropped under the person who waited for it, and begun again")
                server._GLYPH_PASS_RUNNING.discard(PID)
                await asyncio.wait_for(t, 30)
        asyncio.run(go())

    def test_the_server_starts_it(self):
        with open(server.__file__, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("asyncio.create_task(_warm_plans_after_a_deploy())", body[body.index("async def startup_event"):])


if __name__ == "__main__":
    unittest.main()
