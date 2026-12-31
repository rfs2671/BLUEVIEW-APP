"""The 3D file and the takeoff are built once per change of their inputs, and sent small (server._model3d_served).

WHAT CHANGES THEM IS NOT A LIST SOMEBODY REMEMBERED: the first class watches which collections the real builds read and
demands that a new row in EACH of them makes the next call build again. A reader added to a build next month fails here
until the fingerprint knows it. Then: changes made in place, one build for everybody asking at once, and the file's
address, its caching and who may have it. Synthetic rows over the in-memory database; no drawing, no network."""
import asyncio
import logging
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
        for store in (server._MODEL3D_SERVED, TC.CACHE, server._SPOT_BLOCKERS, server._DECK_BUILT,
                      TC._LOCK_BY_KEY):                  # a lock somebody waited for belongs to that test's event loop:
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
            # one row each, and only what the counts are checked against in it (server._read_after_counts)
            one = {server.PLAN_READ_FILES: {"read_at": "2026-12-22T10:00:00", "sheets": [], "counted": []},
                   server.GLYPH_PASS_RUNS: {"result": "ok", "started_at": "2026-12-19T10:00:00"},
                   # what a reading keeps there; a sleeve screen that is opened writes other rows, which change no count
                   "plan_sleeve_drawings": {"record_type": "sleeve_input"},
                   # a riser that a person placed; his other answers about the sleeves change no part of the building
                   "plan_sleeve_answers": {"added": [{"id": "x", "set": "filed", "no": "E-1", "at": "2026-12-21"}]},
                   # a person's answer about how thick a floor's slab is
                   "plan_deck_height_answers": {"kind": "deck_floors", "floors": [{"key": "1ST FLOOR#1", "answer": "pick", "picked_slab_in": 8.0}]}}
            for coll in sorted(seen - {"projects"}):          # the project row: its settings, below
                before = self.builds[which]
                await ask()
                self.assertEqual(self.builds[which], before, f"{coll}: built again for nothing")
                if coll in one:
                    await self.db[coll].delete_many({"project_id": PID})
                await self.db[coll].insert_one({"project_id": PID, "created_at": "2026-12-21T10:00:00",
                                                "status": "answered", "answer": "yes", "kind": "made_up", **one.get(coll, {})})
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
                              ("document_page_index", {"_id": "pg1"}, {"sheet_number": "A-2"}),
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


class _Whole(_Harness):
    """The made-up building with something for every reader to find."""

    def setUp(self):
        super().setUp()
        logging.disable(logging.CRITICAL)                # a hundred failed reads, each logged with its trace
        self.addCleanup(logging.disable, logging.NOTSET)

    async def seed(self):
        """The made-up building with something for each reader: a printed wall height, a second drawing track, a
        section's level marks, a door schedule, an answered question, a counted group and a confirmed floor to floor."""
        await super().seed()
        add = self.db.__getitem__
        now = "2026-12-20T10:00:00"
        await add("projects").update_one({"_id": server.to_query_id(PID)},
                                         {"$set": {"plan_settings": {"other": 1}}})
        await add("project_files").insert_one({"_id": "f2", "project_id": PID, "name": "AR 2.pdf", "r2_key": "k2",
                                               "drawing_track": "post_co"})
        for i, (fid, sheet, title) in enumerate((("f1", "A-300", "BUILDING SECTION"), ("f2", "A-1", "FIRST FLOOR PLAN"),
                                                 ("f1", "M-101", "FIRST FLOOR MECHANICAL PLAN")), 2):
            await add("document_page_index").insert_one({"_id": f"pg{i}", "project_id": PID, "file_id": fid,
                                                         "page_number": i, "sheet_number": sheet, "sheet_title": title,
                                                         "superseded_by": None})
        for r in T.REGS:
            await add(M.COLLECTION).insert_one(dict(r, project_id=PID, created_at=now))
        rec = dict(project_id=PID, created_at=now, file_id="f1", source="text", record_type="text",
                   sheet_title="BUILDING SECTION")
        await add(server.PLAN_RECORDS).insert_one(dict(rec, _id="n1", page_id="pg2", sheet_number="A-300", ordinal=1,
                                                       quote="TYPICAL WALL HEIGHT 7'-6\""))
        for i, q in enumerate(("FIRST FLOOR 100.0' 0'-0\"", "SECOND FLOOR 112.5' + 12'-6\"",
                               "THIRD FLOOR 125.0' + 25'-0\"", "ROOF 137.5' + 37'-6\""), 2):
            await add(server.PLAN_RECORDS).insert_one(dict(rec, _id=f"n{i}", page_id="pg2", sheet_number="A-300",
                                                           ordinal=i, quote=q))
        await add(server.PLAN_RECORDS).insert_one(dict(
            rec, _id="s1", page_id="pg4", sheet_number="M-101", record_type="schedule", tier="schedule_cell",
            payload={"name": "FAN SCHEDULE", "columns": ["TAG", "QTY"], "rows": [["EF-1", "2"]]}))
        for i, track in enumerate(("filed", "post_co")):
            await add(server.PLAN_RECORDS).insert_one(dict(rec, _id=f"g{i}", page_id="pg4", sheet_number="M-101",
                                                           record_type="glyph", payload={"track": track}))
        from lib.plan_openings import SCHEDULE_COLLECTION as OPENINGS
        await add(OPENINGS).insert_one({"_id": "o1", "project_id": PID, "created_at": now, "sheet_number": "A-300",
                                        "name": "DOOR SCHEDULE", "tier": "schedule_cell",
                                        "columns": ["TAG", "WIDTH", "HEIGHT"], "rows": [["D1", "36", "84"]],
                                        "payload": {"name": "DOOR SCHEDULE", "columns": ["TAG", "WIDTH", "HEIGHT"],
                                                    "rows": [["D1", "36", "84"]]}})
        await add("plan_set_questions").insert_one({"_id": "q1", "project_id": PID, "status": "answered",
                                                    "answer": "exclude", "page_ids": ["nowhere"], "code": "Q1"})
        await add(PSQ.COLLECTION).insert_one({"_id": "c1", "project_id": PID, "status": PSQ.READY, "tag": "D1",
                                              "track": "filed", "sheet_number": "A-1",
                                              "spots": [{"id": "a", "answer": "yes"}]})

    def clear(self):
        for store in (server._MODEL3D_SERVED, TC.CACHE, server._SPOT_BLOCKERS, server._DECK_BUILT):
            store.clear()


class AFailedReadIsNeverKept(_Whole):
    """One dropped connection while a build runs gives an answer made without those rows. It may be served; it is never
    stored, or everybody would be shown it until an input changes. EVERY read of each build is failed in turn, so a read
    added later is covered without anybody listing it here."""

    def every_read_failed_in_turn(self, builder, ask):
        """`builder`: the function whose reads are failed. Each time: ask (served or refused), nothing is
        kept, and the next ask gives what a build with every read gives."""
        state = {"in": 0, "n": 0, "fail": None}
        real_build = getattr(server, builder)

        async def build(*a, **k):
            state["in"] += 1
            try:
                return await real_build(*a, **k)
            finally:
                state["in"] -= 1
        real = {n: getattr(AsyncFakeCollection, n) for n in ("find", "find_one", "count_documents")}

        def failing(name):
            def f(self_, *a, **k):
                if state["in"]:
                    state["n"] += 1
                    if state["n"] == state["fail"]:
                        state["hit"] = self_.name
                        raise ConnectionError("one dropped connection")
                return real[name](self_, *a, **k)
            return f

        async def go():
            await self.seed()
            await ask()                                  # the first build ever also writes down what it found out once
            self.clear()
            state["n"] = 0
            good = await ask()
            reads, served, wrong = state["n"], 0, []
            for i in range(1, reads + 1):
                self.clear()
                state.update(n=0, fail=i, hit=None)
                try:
                    first = await ask()
                except Exception:
                    first = None                         # refused: said, and nothing to keep
                self.assertIsNotNone(state["hit"], i)
                served += first is not None
                kept = [s for s in (server._MODEL3D_SERVED, TC.CACHE, server._SPOT_BLOCKERS) if s.get(PID)]
                state.update(n=0, fail=None)
                if kept or await ask() != good:
                    wrong.append((i, state["hit"]))
            return reads, served, wrong
        with patch.object(server, builder, build), \
                patch.multiple(AsyncFakeCollection, **{n: failing(n) for n in real}):
            return asyncio.run(go())

    def test_the_3d_model(self):
        async def ask():
            return (await server._model3d_served(PID))["summary"]
        reads, served, wrong = self.every_read_failed_in_turn("_model3d_build", ask)
        self.assertGreater(reads, 15)
        self.assertGreater(served, 3, "no read of the build is survived any more: this test proves nothing")
        self.assertEqual(wrong, [], "a model built without these reads was kept")

    def test_the_takeoff(self):
        reads, served, wrong = self.every_read_failed_in_turn(
            "_takeoff_summary_build", lambda: server._takeoff_summary_for(PID))
        self.assertGreater(reads, 30)
        self.assertGreater(served, 8, "no read of the build is survived any more: this test proves nothing")
        self.assertEqual(wrong, [], "a takeoff built without these reads was kept")

    def test_the_reasons_the_question_list_shows(self):
        """Kept apart from the takeoff, so they are asked for first here."""
        async def ask():
            real = server._blockers_of
            with patch.object(server, "_blockers_of", lambda t: {("filed", str(len(t.refused))): ["x"], **real(t)}):
                return await server._spot_blockers(PID)
        _reads, _served, wrong = self.every_read_failed_in_turn("_takeoff_summary_build", ask)
        self.assertEqual(wrong, [], "reasons read off a takeoff built without these reads were kept")

    def test_the_screen_is_not_told_the_drawings_print_no_height(self):
        """The reported case: the note IS on the sheet, the read of it failed once."""
        async def go():
            await self.seed()
            real = AsyncFakeCollection.find

            def find(self_, flt=None, *a, **k):
                if self_.name == server.PLAN_RECORDS and "WALL|PARTITION" in str(flt):
                    raise ConnectionError("one dropped connection")
                return real(self_, flt, *a, **k)
            with patch.object(AsyncFakeCollection, "find", find):
                first = await server._model3d_served(PID)
            return first, (await server._model3d_served(PID))["summary"]
        first, then = asyncio.run(go())
        for t in first["summary"]["tracks"]:
            self.assertNotIn("No sheet prints a wall height", "".join(t["heights_basis"]))
            self.assertIn("could not be read just now", t["heights_basis"])
            self.assertIn("could not read all of the drawings just now", str(t["not_drawn"]))
        self.assertFalse(first["whole"])
        for t in then["tracks"]:
            self.assertIn("as printed (A-300)", t["heights_basis"])
            self.assertNotIn("just now", "".join(str(t)))

    def test_every_place_that_swallows_a_failed_read_says_so(self):
        """Read off the source, for the branches the made-up project does not reach: from each build, every function it
        calls by name, and every `except` around an awaited read. It raises, or it calls _could_not_read."""
        import ast
        tree = ast.parse(Path(server.__file__).read_text(encoding="utf-8"))
        fns = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

        def called(node):
            return {getattr(c.func, "id", getattr(c.func, "attr", "")) for c in ast.walk(node) if isinstance(c, ast.Call)}
        seen, todo, found, silent = set(), ["_model3d_inputs", "_takeoff_summary_build"], 0, []
        while todo:
            name = todo.pop()
            # the queue's writes: not a read, and not in the kept build. Nor is putting a new version in place: it is
            # done whole or it raises SwitchStuck, and what it tries on the way out is no read of the build.
            if name in seen or name not in fns or name.startswith("_review_queue") or name == "_finish_marked":
                continue
            seen.add(name)
            todo += sorted(called(fns[name]))
            for t in [n for n in ast.walk(fns[name]) if isinstance(n, ast.Try)]:
                if not any(isinstance(x, (ast.Await, ast.AsyncFor)) for b in t.body for x in ast.walk(b)):
                    continue
                for h in t.handlers:
                    found += 1
                    if not isinstance(h.body[-1], ast.Raise) and "_could_not_read" not in called(h):
                        silent.append(f"{name}:{h.lineno}")
        self.assertGreater(found, 15)
        self.assertEqual(silent, [])

    def test_an_error_the_same_rows_would_give_again_is_kept(self):
        """Not a failed read: building it again on every open would be slow for the same answer."""
        async def go():
            await self.seed()
            with patch.object(M, "printed_wall_heights", side_effect=ValueError("a note nobody can read")):
                await server._model3d_served(PID)
                await server._model3d_served(PID)
        asyncio.run(go())
        self.assertEqual(self.builds["model"], 1)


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
        self.assertIn("await _warm_takeoff_summary(pid)\n            await _warm_model3d(pid)", body)

    def test_a_persons_count_does_not_make_the_building_wait_and_a_wall_answer_reaches_it_once(self):
        """The model reads no count and no slab. It says a wall's type as the takeoff does, so an answer about a wall
        builds it again, one time."""
        from lib import plan_deck_height as DH, plan_wall_confirm as WC

        async def go():
            await self.seed()
            await server._model3d_served(PID)
            for coll, builds in ((PSQ.COLLECTION, 1), (DH.COLLECTION, 1), (WC.COLLECTION, 2)):
                await self.db[coll].insert_one({"project_id": PID, "status": "answered", "answer": "yes"})
                await server._model3d_served(PID)
                await server._model3d_served(PID)
                self.assertEqual(self.builds["model"], builds, coll)
        asyncio.run(go())

    def test_a_build_asks_for_its_rows_together(self):
        """One after the other, each read waits for the one before it: a first open pays the distance to the database
        forty times over."""
        from async_fake_mongo import _Cursor
        real, now, most = _Cursor.to_list, [0], {}

        async def to_list(self_, *a, **k):
            now[0] += 1
            most["n"] = max(most.get("n", 0), now[0])
            await asyncio.sleep(0)
            now[0] -= 1
            return await real(self_, *a, **k)

        async def go():
            await self.seed()
            for name, build in (("model", server._model3d_build), ("takeoff", server._takeoff_for)):
                most["n"] = 0
                await (build(PID) if name == "model" else build(PID, queue=False))
                self.assertGreaterEqual(most["n"], 8, name)
        with patch.object(_Cursor, "to_list", to_list):
            asyncio.run(go())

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

    def test_a_building_made_while_a_read_failed_is_not_kept_by_the_browser_either(self):
        whole = server._model3d_inputs

        async def short(pid):
            server._could_not_read("made up", ConnectionError("one dropped connection"))
            return await whole(pid)
        with patch.object(server, "_model3d_inputs", short):
            u = self.url()
            self.assertEqual(self.c.get(u).headers["cache-control"], "private, no-cache")
        self.assertEqual(self.url(), u)                      # the same bytes this time, and now for good
        self.assertIn("immutable", self.c.get(u).headers["cache-control"])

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

    def test_the_same_bytes_keep_the_same_address_when_an_input_changes_and_the_building_does_not(self):
        before = self.url()
        asyncio.run(self.db.plan_settings.insert_one({"project_id": PID, "a_setting_the_building_does_not_use": 1}))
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
