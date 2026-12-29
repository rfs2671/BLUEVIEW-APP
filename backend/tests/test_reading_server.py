"""A second server that only reads drawings (lib.reading_server), off until PLAN_READING is set.

The real app over ASGI and the real queue against the fake database that interleaves (plan_run_harness): many readers for
few readings, readers that die, companies that take turns, and what each of the three settings starts.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
import copy
import os
import subprocess
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
import plan_run_harness as H
from plan_run_harness import server
from test_plan_runs_queue import _Case, _world

from lib import page_clock, plan_extract, plan_set_run, reading_server as R, run_queue as Q

BACKEND = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def setting(value=None, ready=True, **more):
    """PLAN_READING, and a reader that has its keys, its storage and pdftoppm (`ready`; False: as this machine is)."""
    with patch.dict(os.environ, {R.SETTING: value or "", **{k: str(v) for k, v in more.items()}}):
        if value != "reader" or not ready:
            yield
        else:
            with patch.object(server, "_plan_index_ready", lambda: (True, "")):
                yield


async def yes(_job):
    return True


async def here(db, *names, places=1):
    for n in names:
        await R.say_here(db, n)
        await db[R.READERS].update_one({"_id": n}, {"$set": {"places": places}})


async def take(db, owner, kind="read"):
    """What server._run_dispatch does for one place."""
    slot = await Q.claim_slot(db, owner, kind)
    if not slot:
        return None
    job = await Q.claim_next(db, owner, slot, kind, yes)
    if not job:
        await Q.free_slot(db, slot, owner)
    return job


def run(go):
    R._IN_USE.clear()
    return asyncio.run(go())


class TheSetting(unittest.TestCase):

    def test_three_values_and_unset_is_as_it_was(self):
        for said, want in ((None, "web"), ("", "web"), ("  ", "web"), ("web", "web"), ("off", "off"), (" Reader ", "reader")):
            with setting(said):
                self.assertEqual(R.mode(), want, said)

    def test_a_word_that_is_not_known_does_not_start(self):
        """A misspelt "reader" was a second whole web app, with its reminders and messages."""
        with setting("raeder"), self.assertRaises(R.NotKnown) as got:
            R.mode()
        for word in ("PLAN_READING", "raeder", "web, off or reader"):
            self.assertIn(word, str(got.exception))
        env = {**os.environ, R.SETTING: "raeder", "QWEN_API_KEY": "", "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, '.')\nimport server\nprint('STARTED')"],
                             cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)
        self.assertNotEqual(out.returncode, 0)
        self.assertNotIn("STARTED", out.stdout)
        self.assertIn("web, off or reader", out.stderr.strip().splitlines()[-1], "the last line of the log says what to do")

    def test_it_is_read_in_one_place(self):
        for path in [BACKEND / "server.py", *(BACKEND / "lib").glob("*.py")]:
            if path.name != "reading_server.py":
                self.assertNotIn('"PLAN_READING"', path.read_text(encoding="utf-8"), path.name)


# ── what each server starts ─────────────────────────────────────────────────

#: every job of the web app's own clock (scheduler.add_job in server.startup_event). A new one belongs here, and a reader
#: must not start it: it starts none
SCHEDULED = {
    "report_email_scheduler", "v2_logbook_nightly_tick", "dob_nightly_scan", "bis_complaint_watch", "dob_approval_watcher",
    "dob_311_fast_poll", "nightly_compliance_check", "whatsapp_daily_summary", "whatsapp_checklist_extraction",
    "card_read_canary", "card_audit_expiration_check", "card_audit_fraud_detection", "eligibility_shadow_sweep",
    "peer_stats_refresh", "prediction_resolution_sweep", "prediction_cleanup", "notifications_cleanup", "soft_delete_purge",
    "renewal_digest_daily", "pr15a_nightly_panel_build", "pr15b_nightly_panel_refit", "pr15b_validation_audit_sweep",
    "phase1w3_weekly_baseline_aggregator", "phase1w13_weekly_causal_lift", "weekly_phase_inference", "digest_dispatcher",
    "whatsapp_dm_held_sweep", "waapi_instance_monitor", "whatsapp_gc_alerts", "whatsapp_attention", "whatsapp_chase_shadow",
    "project_memory_index", "whatsapp_retention", "whatsapp_morning_brief", "upcoming_chat", "upcoming_city",
    "upcoming_notify", "project_reports", "shabbos_queue", "dot_sync", "dot_stipulations", "dot_nov_links",
    "dot_embargo_alerts", "photo_index", "photo_pipeline", "sheet_tiles_sweep", "whatsapp_attention_weekly",
    "punch_draft_reminders",
}
#: ...and what it starts beside the clock
STARTED = {"_probe_vision_model_at_boot", "_plan_index_worker", "_sheet_tile_worker", "_load_plan_libraries_at_start",
           "_warm_plans_after_a_deploy", "_run_loop"}
#: ...of which the drawings' own are the reader's
DRAWINGS = {"_plan_index_worker", "_sheet_tile_worker", "_run_loop"}


def _web_start():
    tree = ast.parse((BACKEND / "server.py").read_text(encoding="utf-8"))
    return next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "startup_event")


class WhatTheWebServerStarts(unittest.TestCase):

    def test_the_list_is_whole(self):
        jobs, tasks = set(), set()
        for n in ast.walk(_web_start()):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
                if n.func.attr == "add_job":
                    jobs.add(next(k.value.value for k in n.keywords if k.arg == "id"))
                elif n.func.attr in ("create_task", "ensure_future"):
                    tasks |= {c.func.id for c in ast.walk(n) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        self.assertEqual(jobs, SCHEDULED)
        self.assertEqual(tasks, STARTED)

    def _started(self, said):
        """The start of the web app up to its first migration, which comes after everything that is started for drawings."""
        class Enough(Exception):
            pass
        names = []

        def stand_in(name):
            async def it():
                names.append(name)
            return it

        async def enough():
            raise Enough()

        async def watch(_self):
            names.append("OffWatch")

        async def go():
            with self.assertRaises(Enough):
                await server.startup_event()
            await H.settle()
        with contextlib.ExitStack() as st:
            st.enter_context(setting(said))
            st.enter_context(patch.object(server, "db", H.YieldingDB()))
            for name in STARTED:
                st.enter_context(patch.object(server, name, stand_in(name)))
            st.enter_context(patch.object(R.OffWatch, "loop", watch))
            st.enter_context(patch.object(server, "_get_r2_client", lambda: None))
            st.enter_context(patch.object(server, "_check_poppler", lambda: (True, "test")))
            st.enter_context(patch.object(server, "ensure_plan_run_indexes", stand_in("indexes")))
            st.enter_context(patch.object(server, "run_user_email_index_migration", enough))
            for name in ("_PLAN_INDEX_WORKER_TASK", "_SHEET_TILE_WORKER_TASK", "_RUN_LOOP_TASK", "_PLAN_LIBRARIES_TASK",
                         "_PLAN_WARM_TASK", "_r2_client", "POPPLER_OK", "POPPLER_DETAIL", "SCREENSHOT_ENABLED"):
                st.enter_context(patch.object(server, name, getattr(server, name)))
            asyncio.run(go())
        return sorted(names)

    def test_unset_it_reads_as_before(self):
        self.assertEqual(self._started(None), sorted(STARTED | {"indexes"}))

    def test_off_it_starts_everything_but_the_reading(self):
        self.assertEqual(self._started("off"), sorted((STARTED - DRAWINGS) | {"indexes", "OffWatch"}))


class WhatTheReaderStarts(unittest.TestCase):

    def test_nothing_but_the_reading(self):
        """The reader's whole life, with everything of the web app's own start made to blow up."""
        began, never = [], []

        def stand_in(name):
            async def it(*_a):
                began.append(name)
                await asyncio.Event().wait()
            return it

        def blow(name):
            def it(*_a, **_k):
                never.append(name)
                raise AssertionError(f"a reader started {name}")
            return it
        db = H.YieldingDB()
        with contextlib.ExitStack() as st:
            st.enter_context(setting("reader"))
            st.enter_context(patch.object(server, "db", db))
            st.enter_context(patch.object(server, "client", SimpleNamespace(close=lambda: began.append("closed"))))
            for name in ("_plan_index_worker", "_sheet_tile_worker", "_run_loop", "_load_plan_libraries_at_start"):
                st.enter_context(patch.object(server, name, stand_in(name)))
            st.enter_context(patch.object(R, "beat_loop", stand_in("_reader_beat")))
            for name in ("startup_event", "_probe_vision_model_at_boot", "_warm_plans_after_a_deploy", "ensure_plan_run_indexes",
                         "run_whatsapp_startup_migrations", "run_user_email_index_migration", "_ensure_index_resilient",
                         "_verify_resend_domain_at_startup"):
                st.enter_context(patch.object(server, name, blow(name)))
            for name in ("add_job", "start"):
                st.enter_context(patch.object(server.scheduler, name, blow(f"scheduler.{name}")))
            st.enter_context(patch.object(server, "_get_r2_client", lambda: None))
            st.enter_context(patch.object(server, "_check_poppler", lambda: (True, "test")))
            for name in ("_PLAN_INDEX_WORKER_TASK", "_SHEET_TILE_WORKER_TASK", "_RUN_LOOP_TASK", "_PLAN_LIBRARIES_TASK",
                         "_r2_client", "POPPLER_OK", "POPPLER_DETAIL"):
                st.enter_context(patch.object(server, name, getattr(server, name)))
            app = R.make_app(server)

            async def go():
                me = asyncio.current_task()
                async with app.router.lifespan_context(app):
                    await H.settle()
                    names = {t.get_name() for t in asyncio.all_tasks() if t is not me}
                    rows = [r["_id"] for r in db[R.READERS].docs]
                    async with H.httpx.AsyncClient(transport=H.httpx.ASGITransport(app=app), base_url="http://t") as c:
                        got = [(await c.get(p)).status_code for p in (R.HEALTH, "/api/health", "/health", "/api/projects", "/api/version", "/docs")]
                        said, web = (await c.get(R.HEALTH)).json(), (await c.get("/api/health")).json()
                left = [t for t in asyncio.all_tasks() if t is not me]
                return names, rows, got, said, web, left
            names, rows, got, said, web, left = asyncio.run(go())
        self.assertEqual(names, set(R.READER_TASKS), "exactly the reader's own tasks run")
        self.assertEqual(sorted(began), sorted([*R.READER_TASKS, "closed"]))
        self.assertEqual(never, [])
        self.assertEqual(rows, [server._RUN_OWNER])
        self.assertEqual(db[R.READERS].docs, [], "it says that it left")
        self.assertEqual(got, [200, 503, 503, 404, 404, 404], "the address the web service is checked on says no: a web service "
                         "that was made a reader by mistake is not put in the place of the one that works")
        self.assertIn(R.HEALTH, web["message"])
        self.assertEqual((said["mode"], said["reading"], said["places"]), ("reader", 0, 1))
        self.assertEqual(left, [])

    def test_the_same_command_serves_the_reader(self):
        """`uvicorn server:app`, with nothing but the setting changed, in a process of its own."""
        code = ("import sys; sys.path.insert(0, '.')\nimport server\n"
                "print('ROUTES', sorted(r.path for r in server.app.routes))\nprint('OWNER', server._RUN_OWNER[:7])\n"
                "print('CLOCK', server.scheduler.running, len(server.scheduler.get_jobs()))\n")
        env = {**os.environ, R.SETTING: "reader", "QWEN_API_KEY": "", "PYTHONUTF8": "1"}
        out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)
        self.assertIn("ROUTES ['/api/health', '/health', '/reader/health']", out.stdout, out.stderr[-2000:])
        self.assertIn("OWNER reader:", out.stdout)
        self.assertIn("CLOCK False 0", out.stdout)


class AReaderThatCannotRead(unittest.TestCase):
    """No storage, no key of the paid service, no pdftoppm: it must not stand in the way of one that can."""

    def test_it_takes_nothing_says_so_and_is_not_counted(self):
        took = []

        async def ran(job, _slot):
            took.append(job["_id"])

        async def tile(*_a):
            took.append("tile")

        async def go():
            db = H.YieldingDB()
            with contextlib.ExitStack() as st:
                for name, value in (("db", db), ("_RUN_OWNER", "reader:bad"), ("_run_job", ran), ("QWEN_API_KEY", ""),
                                    ("_r2_client", object()), ("POPPLER_OK", False), ("POPPLER_DETAIL", "secret/path")):
                    st.enter_context(patch.object(server, name, value))
                st.enter_context(patch.object(server.sheet_pipeline, "claim", tile))
                await R.beat_once(server)
                await Q.reserve(db, "read", "p1", company_id="co")
                await server._run_dispatch()
                await server._run_tick()
                tiles = asyncio.create_task(server._sheet_tile_worker())
                await H.settle()
                tiles.cancel()
                server._GLYPH_PASS_RUNNING.clear()
                server._RUN_LOCAL.clear()
                return db, R.health(server), await R.there(db), await R.places(db)
        with setting("reader", ready=False):
            db, (code, body), there, places = run(go)
        self.assertEqual(took, [])
        self.assertEqual((there, places), ([], 0), "the web server says that nobody reads, and the operators are told")
        self.assertEqual(code, 503)
        self.assertIn("QWEN_API_KEY not set", body["cannot_read"])
        self.assertNotIn("secret", str(body))
        self.assertEqual([d["_id"] for d in db[R.LOCKS].docs], [], "nor does it hold what another one needs")


# ── the queue ───────────────────────────────────────────────────────────────

class ManyReaders(unittest.TestCase):

    def test_a_race_of_twelve_for_five(self):
        async def go():
            db = H.YieldingDB()
            for i in range(5):
                await Q.reserve(db, "read", f"p{i}", company_id=f"co-{i}")
            names = [f"reader:{i}" for i in range(12)]
            await here(db, *names)
            got = []
            for _ in range(3):
                got += [j for j in await asyncio.gather(*[take(db, n) for n in names]) if j]
            return db, got
        with setting("reader"):
            db, got = run(go)
        self.assertEqual(sorted(j["project_id"] for j in got), [f"p{i}" for i in range(5)], "each taken once")
        self.assertEqual(len({j["owner"] for j in got}), 5, "by five readers")
        self.assertEqual([j["starts"] for j in db[Q.QUEUE].docs], [1] * 5)

    def test_the_claim_is_one_write_even_without_taking_turns(self):
        """Two that choose at the same moment: the hold that keeps them apart ran out, or one is a web server that reads."""
        async def go():
            db = H.YieldingDB()
            for i in range(4):
                await Q.reserve(db, "read", f"p{i}", company_id="co")
            return [j for j in await asyncio.gather(*[
                Q._claim_next(db, f"reader:{i}", "read:0", "read", yes) for i in range(20)]) if j]
        got = run(go)
        self.assertEqual(sorted(j["project_id"] for j in got), ["p0", "p1", "p2", "p3"])

    def test_one_reading_a_project(self):
        async def go():
            db = H.YieldingDB()
            first = await asyncio.gather(*[Q.reserve(db, "read", "p", company_id="co") for _ in range(6)])
            await here(db, "reader:a", "reader:b", "reader:c")
            a = [j for j in await asyncio.gather(*[take(db, f"reader:{n}") for n in "abc"]) if j]
            return first, a, await Q.reserve(db, "read", "p", company_id="co")
        with setting("reader"):
            first, a, again = run(go)
        self.assertEqual((sum(first), len(a), again), (1, 1, False))

    def test_a_reader_takes_as_many_as_it_is_told_and_its_memory_allows(self):
        async def go():
            db = H.YieldingDB()
            for i in range(5):
                await Q.reserve(db, "read", f"p{i}", company_id=f"co-{i}")
            return [bool(await take(db, "reader:a")) for _ in range(4)]
        with setting("reader"):
            self.assertEqual(run(go), [True, False, False, False], "one, when nothing is said")
        with setting("reader", PLAN_RUN_CONCURRENCY=3), patch.object(R, "_room_for_one_more", lambda: True):
            self.assertEqual(run(go), [True, True, True, False])
        with setting("reader", PLAN_RUN_CONCURRENCY=3), patch.object(R, "_room_for_one_more", lambda: False):
            self.assertEqual(run(go), [True, False, False, False], "no memory for a second one")


class ReadersThatDie(unittest.TestCase):

    def _die(self, owner, times):
        """`times` deaths in a row: (what reap said each time, the job)."""
        async def go():
            db, said = H.YieldingDB(), []
            await Q.reserve(db, "read", "p", company_id="co")
            for i in range(times):
                R._IN_USE.clear()
                job = await take(db, owner)
                early = await Q.reap(db, ())
                self.assertEqual(early, ([], []), "a live hold was taken over")
                self.assertIsNotNone(job, i)
                H.age_leases(db)
                again, gave_up = await Q.reap(db, ())
                said.append((len(again), len(gave_up)))
                H.age_leases(db)
            return said, db[Q.QUEUE].docs[0]
        return run(go)

    def test_its_reading_is_taken_again_and_not_held_against_the_drawings(self):
        with setting("reader"):
            said, job = self._die("reader:a", 5)
        self.assertEqual(said, [(1, 0)] * 5)
        self.assertEqual((job["status"], job["crashes"], job["lost"]), ("queued", 0, 5))

    def test_but_not_for_ever(self):
        with setting("reader"):
            said, job = self._die("reader:a", 6)
        self.assertEqual(said[-1], (0, 1))
        self.assertEqual(job["status"], "stopped")

    def test_from_the_second_time_on_it_lets_the_others_go_first(self):
        async def go():
            db, waits = H.YieldingDB(), []
            await Q.reserve(db, "read", "p", company_id="co")
            for _ in range(3):
                R._IN_USE.clear()
                await take(db, "reader:a")
                H.age_leases(db)
                await Q.reap(db, ())
                at = db[Q.QUEUE].docs[0].get("not_before")
                waits.append(round((at - datetime.now(timezone.utc)).total_seconds(), -1) if at else 0)
                H.age_leases(db)
            return waits
        with setting("reader"):
            self.assertEqual(run(go), [0, 300, 600])

    def test_a_web_server_that_dies_counts_as_it_did(self):
        with setting(None):
            said, job = self._die("77:web", 3)
        self.assertEqual(said, [(1, 0), (1, 0), (0, 1)])
        self.assertEqual((job["status"], job["crashes"], job["lost"]), ("stopped", 3, 0))

    def test_a_reader_holds_longer_than_a_web_server(self):
        async def go():
            db = H.YieldingDB()
            await Q.reserve(db, "read", "p", company_id="co")
            job = await take(db, "x")
            return (job["lease_until"] - datetime.now(timezone.utc)).total_seconds()
        with setting("reader"):
            self.assertAlmostEqual(run(go), 300, delta=5)
        with setting(None):
            self.assertAlmostEqual(run(go), 120, delta=5)


class CompaniesTakeTurns(unittest.TestCase):

    def test_five_projects_of_one_company_do_not_hold_the_others(self):
        async def go():
            db, order = H.YieldingDB(), []
            names = [f"reader:{i}" for i in range(3)]
            await here(db, *names)
            for i in range(5):
                await Q.reserve(db, "read", f"a{i}", company_id="co-a")
            for n in names:                             # nobody else is there yet
                order.append((await take(db, n) or {}).get("project_id"))
            await Q.reserve(db, "read", "b0", company_id="co-b")
            await Q.reserve(db, "read", "c0", company_id="co-c")
            free = names[order.index(None)]
            order.append((await take(db, free))["project_id"])
            a0 = next(j for j in db[Q.QUEUE].docs if j["project_id"] == "a0")
            await Q.finish(db, a0["_id"], a0["owner"], "done")
            await Q.free_slot(db, "read:0", a0["owner"])
            order.append((await take(db, a0["owner"]))["project_id"])
            return order
        with setting("reader"):
            self.assertEqual(run(go), ["a0", "a1", None, "b0", "c0"],
                             "one place is kept for whoever comes next, and the companies take turns")

    def test_one_reader_alone_is_not_kept_free(self):
        async def go():
            db = H.YieldingDB()
            await here(db, "reader:a")
            await Q.reserve(db, "read", "a0", company_id="co-a")
            return await take(db, "reader:a")
        with setting("reader"):
            self.assertIsNotNone(run(go))


class OldAndNewSideBySide(unittest.TestCase):
    """A release replaces the servers one after the other: for some minutes a web server that reads and a reader both take
    from the queue."""

    def test_nothing_is_taken_twice_and_neither_takes_the_others_back(self):
        async def go():
            db = H.YieldingDB()
            for i in range(6):
                await Q.reserve(db, "read", f"p{i}", company_id=f"co-{i}")
            with setting(None):
                web = await take(db, "7:web")
            with setting("reader"):
                mine = await take(db, "reader:a")
                kept = await Q.reap(db, ())
            with setting(None):
                kept2 = await Q.reap(db, ())
                more = await take(db, "7:web")
            return db, web, mine, kept, kept2, more
        db, web, mine, kept, kept2, more = run(go)
        self.assertNotEqual(web["project_id"], mine["project_id"])
        self.assertEqual((kept, kept2), (([], []), ([], [])))
        self.assertIsNone(more, "the web server still reads one at a time")
        self.assertEqual(sum(j["status"] == "running" for j in db[Q.QUEUE].docs), 2)

    def test_a_dead_reader_is_told_apart_by_a_web_server_too(self):
        async def go():
            db = H.YieldingDB()
            await Q.reserve(db, "read", "p", company_id="co")
            with setting("reader"):
                await take(db, "reader:a")
            H.age_leases(db)
            with setting(None):
                await Q.reap(db, ())
            return db[Q.QUEUE].docs[0]
        job = run(go)
        self.assertEqual((job["status"], job["crashes"], job["lost"]), ("queued", 0, 1))


# ── the sheets ──────────────────────────────────────────────────────────────

class Sheets(unittest.TestCase):

    async def _files(self, db, *rows):
        t = datetime.now(timezone.utc) - timedelta(minutes=5)
        for i, (fid, pid, co) in enumerate(rows):
            db[server.PLAN_INDEX_JOBS].docs.append({
                "_id": fid, "project_id": pid, "company_id": co, "status": "queued", "not_before": None, "attempts": 0,
                "enqueued_at": t + timedelta(seconds=i), "source": "reindex"})

    def _go(self, said, fn):
        db = H.YieldingDB()

        async def main():
            with patch.object(server, "db", db), setting(said):
                return await fn(db)
        return db, run(main)

    def test_two_readers_never_read_one_project_at_a_time(self):
        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"), ("f2", "p1", "co-a"), ("f3", "p2", "co-a"))
            got = await asyncio.gather(*[server._claim_plan_index_job(f"reader:{i}") for i in range(8)])
            got = [j for j in got if j]
            one = next(j for j in got if j["project_id"] == "p1")
            await db[server.PLAN_INDEX_JOBS].update_one({"_id": one["_id"]}, {"$set": {"status": "done"}})
            before = await server._claim_plan_index_job("reader:9")
            await R.leave_project(db, "p1", one["worker"])
            return got, before, await server._claim_plan_index_job("reader:9")
        _db, (got, before, after) = self._go("reader", fn)
        self.assertEqual(sorted(j["project_id"] for j in got), ["p1", "p2"])
        self.assertIsNone(before, "still held")
        self.assertEqual(after["project_id"], "p1")

    def test_a_look_asks_for_a_project_once_and_not_once_a_file(self):
        async def fn(db):
            await self._files(db, *[(f"f{i}", "p1", "co-a") for i in range(60)], *[(f"g{i}", "p2", "co-a") for i in range(3)])
            first = await server._claim_plan_index_job("reader:1")
            asked, real = [], R.take_project

            async def take_project(_db, pid, worker):
                asked.append(pid)
                return await real(_db, pid, worker)
            with patch.object(R, "take_project", take_project):
                second = await server._claim_plan_index_job("reader:2")
            return first["project_id"], asked, second["project_id"]
        _db, got = self._go("reader", fn)
        self.assertEqual(got, ("p1", ["p1", "p2"], "p2"))

    def test_a_file_gives_way_only_to_one_that_can_be_taken(self):
        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"), ("f2", "p2", "co-b"), ("f3", "p2", "co-b"))
            a, b = await server._claim_plan_index_job("reader:1"), await server._claim_plan_index_job("reader:2")
            held = await server._another_company_waits("co-a"), await server._gives_way("f1", 0), await server._gives_way("f2", 0)
            await R.leave_project(db, "p2", "reader:2")
            return a["_id"], b["_id"], held, await server._another_company_waits("co-a")
        _db, got = self._go("reader", fn)
        self.assertEqual(got, ("f1", "f2", (False, False, True), True))

    def test_nor_while_a_web_server_has_a_file_of_it(self):
        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"), ("f2", "p1", "co-a"))
            with setting(None):
                web = await server._claim_plan_index_job("web-1")
            return web, await server._claim_plan_index_job("reader:1")
        _db, (web, mine) = self._go("reader", fn)
        self.assertEqual((web["_id"], mine), ("f1", None))

    def test_a_dead_reader_is_no_try_of_the_file(self):
        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"))
            for i in range(5):
                job = await server._claim_plan_index_job(f"reader:{i}")
                self.assertIsNotNone(job, i)
                H.age_leases(db)
            return job
        _db, job = self._go("reader", fn)
        self.assertEqual((job["attempts"], job["lost"]), (1, 4))

    def test_on_a_web_server_it_is_as_it_was(self):
        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"), ("f2", "p1", "co-a"))
            a, b = await server._claim_plan_index_job("w1"), await server._claim_plan_index_job("w2")
            H.age_leases(db)
            return a, b, await server._claim_plan_index_job("w3")
        db, (a, b, c) = self._go(None, fn)
        self.assertEqual((a["_id"], b["_id"], c["attempts"]), ("f1", "f2", 2))
        self.assertNotIn("lost", c)
        self.assertEqual(db[R.LOCKS].docs, [])

    def test_a_reader_that_lost_the_file_stops(self):
        """It stood still past its hold, and another reader has the file now."""
        ended = []

        async def slow(_job, _worker):
            try:
                await asyncio.sleep(30)
                ended.append("wrote")
            except asyncio.CancelledError:
                ended.append("stopped")
                raise

        async def fn(db):
            await self._files(db, ("f1", "p1", "co-a"))
            job = await server._claim_plan_index_job("reader:slow")
            with patch.object(R, "BEAT_SECONDS", 0.02):
                reading = asyncio.create_task(R.read_file(db, job, "reader:slow", slow))
                await asyncio.sleep(0.1)
                alive = not reading.done()
                H.age_leases(db)
                # taken in one write, as hold() takes it: in two, the first reader could renew in between
                await db[R.LOCKS].update_one({"_id": "lock:sheets:p1"}, {"$set": {
                    "owner": "reader:next", "lease_until": datetime.now(timezone.utc) + timedelta(seconds=60)}})
                await asyncio.wait_for(reading, 10)
            return alive
        db, alive = self._go("reader", fn)
        self.assertTrue(alive)
        self.assertEqual(ended, ["stopped"])
        self.assertEqual([d["owner"] for d in db[R.LOCKS].docs], ["reader:next"], "the other's hold is left alone")


class ThePaidService(unittest.TestCase):

    def _most(self, said, readers, calls=4, **more):
        """The most calls on their way at once."""
        at = {"now": 0, "most": 0}

        async def one(db):
            async with R.service_place(db, look=0.001):
                at["now"] += 1
                at["most"] = max(at["most"], at["now"])
                await asyncio.sleep(0.08)
                at["now"] -= 1

        async def go():
            db = H.YieldingDB()
            await asyncio.gather(*[one(db) for _ in range(readers * calls)])
            return db
        with setting(said, **more):
            db = run(go)
        return at["most"], db

    def test_three_readers_call_no_more_than_one_server_did(self):
        most, db = self._most("reader", 3)
        self.assertEqual(most, R.SERVICE_CALLS)
        self.assertEqual(R.SERVICE_CALLS, server.PLAN_INDEX_BATCH)
        self.assertEqual(db[R.LOCKS].docs, [], "every place is given back")

    def test_the_owner_may_raise_it(self):
        self.assertEqual(self._most("reader", 3, PLAN_SERVICE_CALLS=6)[0], 6)

    def test_a_web_server_calls_as_it_did(self):
        most, db = self._most(None, 1)
        self.assertEqual(most, 4)
        self.assertEqual(db[R.LOCKS].docs, [])

    def test_the_place_of_a_dead_reader_frees_itself(self):
        async def go():
            db = H.YieldingDB()
            for i in range(3):
                await R.hold(db, f"service:{i}", "reader:dead", R.SERVICE_LEASE_SECONDS)
            with self.assertRaises(asyncio.TimeoutError):
                await asyncio.wait_for(self._one(db), 0.1)
            H.age_leases(db)
            await asyncio.wait_for(self._one(db), 5)
        with setting("reader"):
            run(go)

    @staticmethod
    async def _one(db):
        async with R.service_place(db, look=0.01):
            pass

    def test_a_hold_outlives_the_longest_call(self):
        self.assertGreater(R.SERVICE_LEASE_SECONDS, server.PLAN_INDEX_CALL_TIMEOUT)

    def test_the_time_in_line_is_not_the_pages(self):
        """Whole files on the clock that jumps: the other readers have every place for longer than a page may take at all.
        Both calls of a page are made, and its own time, from which the time left is told, is that of the calls."""
        line = 2 * server.PLAN_INDEX_PAGE_BUDGET

        async def two_calls(*, image_b64, vlm_call, **kw):
            await vlm_call(image_b64, "one part", 16)
            return await day_clock._extract(image_b64=image_b64, vlm_call=vlm_call, **kw)

        async def go(d):
            pid = await d.company("co-a")
            for i in range(R.SERVICE_CALLS):
                await R.hold(d.db, f"service:{i}", "reader:other", line)
            d.start()
            with patch.object(plan_extract, "extract_page", two_calls):
                await d.send("co-a", pid, [("AR.pdf", 3)], read_after=False)
                while d.job("AR.pdf")["status"] in ("queued", "running"):
                    await asyncio.sleep(10)
            return d, d.job("AR.pdf")["status"], next(iter(d.db[page_clock.COLLECTION].docs))["times"]
        with setting("reader"):
            d, status, times = day_clock.run(go, lambda page, n, now: (200, {}, 30))
        self.assertEqual((status, sorted(d.paid.values())), ("done", [2, 2, 2]))
        self.assertGreaterEqual(min(t for t, _p, _c in d.posts), line)
        self.assertEqual(len(times), 3)
        for t in times.values():
            self.assertAlmostEqual(t["wait_s"], 60, delta=5)


class TheSharedLock(unittest.TestCase):

    def test_what_was_done_under_it_stands_when_it_cannot_be_given_back(self):
        async def boom(*_a):
            raise ConnectionError("the database is away for a moment")

        async def go():
            local = asyncio.Lock()
            with patch.object(R, "let_go", boom), self.assertLogs(R.logger, "WARNING"):
                async with R.shared(local, H.YieldingDB(), "switch:p"):
                    pass
            return local.locked()
        with setting("reader"):
            self.assertFalse(run(go))


# ── how long, and which place ───────────────────────────────────────────────

class ThePlaceInLine(unittest.TestCase):

    def test_when_a_place_is_free(self):
        def s(running, before, n):
            return R.starts_in([(x, 0) for x in running], [(x, 0) for x in before], n)[0]
        self.assertEqual(s([600], [1200], 1), 1800)
        self.assertEqual(s([600, 3000, 3000], [], 3), 600, "the first that ends, not a third of all")
        self.assertEqual(s([600, 3000, 3000], [3600], 3), 3000)
        self.assertEqual(s([600], [], 3), 0, "a place is free now")
        self.assertEqual(s([600, 1200], [], 1), 1200, "one reader left: both end before a place is free")

    def test_the_words(self):
        self.assertEqual([R.place_words(n) for n in (1, 2, 3, 4, 11, 22)], [
            "Your drawings are next.", *(f"Your drawings are {w} in line." for w in ("2nd", "3rd", "4th", "11th", "22nd"))])


class ThroughTheApp(_Case):
    """The web server with PLAN_READING=off, and the reader's own look at the queue, over one database."""

    def setUp(self):
        super().setUp()
        R._IN_USE.clear()
        owner = patch.object(server, "_RUN_OWNER", "reader:test")
        owner.start()
        self.addCleanup(owner.stop)

    async def status(self, c, co, pid):
        return (await c.request(f"{co}@t.test", "GET", f"/api/projects/{pid}/plan-glyphs/status")).json()

    def test_off_it_queues_and_never_reads(self):
        db, pids = _world(("co-a", "co-b", "co-c"))
        a, b, c3 = (pids[co][0] for co in ("co-a", "co-b", "co-c"))

        async def go(c):
            said = await self.run_for(c, "co-a", a)
            await self.run_for(c, "co-b", b)
            await self.run_for(c, "co-c", c3)
            for _ in range(3):
                await H.tick()
            nobody = await self.status(c, "co-b", b)
            await here(db, "reader:x", "reader:y")
            db[Q.QUEUE].docs[0].update(status="running", owner="reader:x", started_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                                       lease_until=datetime.now(timezone.utc) + timedelta(minutes=5))
            return said, nobody, await self.status(c, "co-b", b), await self.status(c, "co-c", c3)
        said, nobody, second, third = self.drive(db, go, env={R.SETTING: "off"})
        self.assertEqual(self.passes.started, [], "a web server that never reads has read")
        self.assertTrue(said["queued"])
        self.assertEqual((nobody["queue"]["message"], nobody["queue"]["eta_s"]), (R.NOBODY_READS, None))
        self.assertEqual((second["queue"]["message"], second["queue"]["eta_s"]), ("Your drawings are next.", None))
        self.assertEqual(third["queue"]["message"], "Your drawings are 2nd in line.")
        self.assertAlmostEqual(third["queue"]["eta_s"], R.READING_SECONDS - 300, delta=30)
        self.assertEqual([d for d in db[R.LOCKS].docs if d["_id"].startswith(("slot", "lock"))], [], "it holds nothing")

    def test_the_reader_takes_it_and_the_web_server_says_how_far_it_is(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            with setting("reader"):
                await H.tick()
                await R.beat_once(server)
            there = (set(server._GLYPH_PASS_RUNNING), dict(server._GLYPH_PASS_PROGRESS))
            server._GLYPH_PASS_RUNNING.clear()          # the web server is another process: it knows nothing of it
            server._GLYPH_PASS_PROGRESS.clear()
            st = await self.status(c, "co-a", pid)
            server._GLYPH_PASS_RUNNING.update(there[0])
            server._GLYPH_PASS_PROGRESS.update(there[1])
            with setting("reader"):
                self.passes.let_go(pid)
                await H.until(lambda: db[Q.QUEUE].docs[0]["status"] == "done")
            return st, dict(db[Q.QUEUE].docs[0])
        st, job = self.drive(db, go, env={R.SETTING: "off"})
        self.assertEqual(self.passes.started, [pid])
        self.assertTrue(st["running"])
        self.assertIn("elapsed_s", st["progress"], "the reader's own word, not an empty bar")
        self.assertEqual((job["status"], job["starts"]), ("done", 1))

    def test_a_stop_signal_hands_the_reading_back(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            with setting("reader"):
                await H.tick()
                await R.beat_once(server)
                with patch.object(server, "client", SimpleNamespace(close=lambda: None)):
                    await R.stop(server, [])
            return dict(db[Q.QUEUE].docs[0]), list(db[R.READERS].docs), list(db[R.LOCKS].docs)
        job, readers, holds = self.drive(db, go, env={R.SETTING: "off"})
        self.assertEqual((job["status"], job["handovers"], job["crashes"], job["lost"]), ("queued", 1, 0, 0))
        self.assertEqual((readers, holds), ([], []))

    def test_a_reader_that_lost_the_reading_stops_and_writes_nothing(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            with setting("reader"), patch.object(Q, "BEAT_SECONDS", 0.02):
                await H.tick()
                self.assertEqual(self.passes.live, 1)
                await db[Q.QUEUE].update_one({"_id": f"read:{pid}"}, {"$set": {"owner": "reader:next"}})
                await db[server.GLYPH_PASS_RUNS].update_one({"project_id": pid}, {"$set": {"by": "reader:next"}})
                await H.until(lambda: self.passes.live == 0, 5)
                live = self.passes.live         # now: the end of the test stops every reading
            return dict(db[Q.QUEUE].docs[0]), [dict(d) for d in db[server.GLYPH_PASS_RUNS].docs], live
        job, runs, live = self.drive(db, go, env={R.SETTING: "off"})
        self.assertEqual(live, 0)
        self.assertEqual((job["status"], job["owner"], job["handovers"]), ("running", "reader:next", 0))
        self.assertEqual([(d["result"], d.get("by")) for d in runs], [("running", "reader:next")], "the other's record is not touched")

    def test_and_it_asks_once_more_right_before_it_writes(self):
        db = H.YieldingDB()

        async def go():
            await Q.reserve(db, "read", "p", company_id="co")
            with patch.object(server, "db", db), patch.dict(server._RUN_LOCAL, {"read:p": None}):
                await db[Q.QUEUE].update_one({"_id": "read:p"}, {"$set": {"owner": server._RUN_OWNER}})
                await server._still_our_reading("p")
                await db[Q.QUEUE].update_one({"_id": "read:p"}, {"$set": {"owner": "reader:next"}})
                with self.assertRaises(server.ReadingTakenOver):
                    await server._still_our_reading("p")
        with setting("reader"):
            asyncio.run(go())
        tree = ast.parse((BACKEND / "server.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_plan_glyph_pass")
        called = [n.func.id for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertIn("_still_our_reading", called)

    def test_one_reader_looks_after_the_bars(self):
        async def go():
            db = H.YieldingDB()
            got = await asyncio.gather(*[R.leads(db, f"reader:{i}") for i in range(5)])
            again = await R.leads(db, f"reader:{got.index(True)}")
            H.age_leases(db)
            return got, again, await R.leads(db, "reader:new")
        with setting("reader"):
            got, again, new = run(go)
        self.assertEqual((sum(got), again, new), (1, True, True))

    def test_the_bar_says_the_place_and_the_first_free_reader(self):
        db, pids = _world(("co-a", "co-b", "co-c"))
        now = datetime.now(timezone.utc)

        async def go(c):
            for co in ("co-a", "co-b", "co-c"):
                await self.run_for(c, co, pids[co][0])
            run_ = await db[plan_set_run.RUNS].find_one({"_id": pids["co-c"][0]})
            for d, left in zip(db[Q.QUEUE].docs[:1], (600,)):
                d.update(status="running", owner="reader:x", started_at=now)
            await here(db, "reader:x")

            async def left_of(job):
                return (600.0, 0.0) if job["status"] == "running" else (3000.0, 0.0)
            sit = await plan_set_run.gather(db, pids["co-c"][0], run_, now, readings_at_once=1, readers=1, reading_left=left_of)
            return sit
        sit = self.drive(db, go, env={R.SETTING: "off"})
        rd = sit["facts"]["reading"]
        self.assertEqual((rd["state"], rd["place"], rd["ahead_s"]), ("queued", 2, 3600.0))
        words = plan_set_run._now_words(sit, {"needs": {"ahead": 3600}})
        self.assertEqual(words[2], "Your drawings are 2nd in line.")

    async def bar(self, c, co, pid):
        return (await c.request(f"{co}@t.test", "GET", f"/api/projects/{pid}/plan-set-run")).json()["run"]

    def says_that_nobody_reads(self, view):
        self.assertEqual((view["state"], view["words"], view["detail"]), ("working", "Waiting for our turn", R.NOBODY_READS))
        self.assertEqual((view["ready_from"], view["ready_to"], view["no_end"]), (None, None, True))
        self.assertEqual([p for p in view["parts"] if p["ready_from"] or p["ready_to"]], [])
        self.assertEqual((view["asleep"], view.get("asleep_words") or ""), (False, ""), "not \"The server is starting again\"")

    def test_the_only_reader_dies_and_the_person_is_not_told_that_it_goes_on(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]
        dt = lambda minutes: datetime.now(timezone.utc) + timedelta(minutes=minutes)      # noqa: E731

        async def go(c):
            await self.run_for(c, "co-a", pid)
            row = db[plan_set_run.RUNS].docs[0]
            row["view"] = {"run_id": row["run_id"], "state": "working", "words": "Reading the floor plans", "detail": "3 of 9 sheets", "bar": .3,
                           "computed_at": dt(-30).isoformat(), "ready_from": dt(10).isoformat(), "ready_to": dt(20).isoformat(), "no_end": False,
                           "steps": [], "parts": [{"key": "sheets", "ready": True, "ready_from": None, "ready_to": None},
                                                  {"key": "lists", "ready": False, "ready_from": dt(10).isoformat(), "ready_to": dt(20).isoformat()}]}
            job, out = db[Q.QUEUE].docs[0], []
            for minutes, names in ((5, ()), (-1, ()), (-1, ("reader:next",))):
                job.update(status="running", owner="reader:dead", started_at=dt(-30), lease_until=dt(minutes))
                await here(db, *names)
                kept = copy.deepcopy([db[n].docs for n in (plan_set_run.RUNS, Q.QUEUE, R.LOCKS, R.READERS)])
                out.append((await self.status(c, "co-a", pid), await self.bar(c, "co-a", pid)))
                self.assertEqual(kept, [db[n].docs for n in (plan_set_run.RUNS, Q.QUEUE, R.LOCKS, R.READERS)], "a look writes nothing")
            row["view"].update(state="waiting", words="Waiting for 1 file", detail="Not sent: B.pdf.")
            await R.say_gone(db, "reader:next")
            return out, await self.bar(c, "co-a", pid)
        (alive, dead, again), waiting = self.drive(db, go, env={R.SETTING: "off"})
        self.assertTrue(alive[0]["running"], "its hold is not over")
        self.assertEqual(alive[1]["detail"], "3 of 9 sheets")
        self.assertEqual((dead[0]["running"], dead[0]["queue"]["state"], dead[0]["queue"]["message"]), (False, "queued", R.NOBODY_READS))
        self.says_that_nobody_reads(dead[1])
        self.assertEqual((dead[1]["bar"], dead[1]["parts"][0]["ready"]), (.3, True), "what is there stays there")
        self.assertTrue(again[0]["running"], "another reader is there: it takes it in a moment")
        self.assertEqual(again[1]["detail"], "3 of 9 sheets")
        self.assertEqual((waiting["words"], waiting["detail"], waiting["asleep"]), ("Waiting for 1 file", "Not sent: B.pdf.", False),
                         "what is a person's to do is still said")

    def test_a_new_upload_that_nobody_reads(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]

        async def go(c):
            r = await c.request("co-a@t.test", "POST", f"/api/projects/{pid}/plan-set-run/sending", json={
                "read_after": True, "files": [{"name": "A.pdf", "size": 9, "sent": 9, "id": "u1"}]})
            self.assertEqual(r.status_code, 200, r.text)
            job = {"_id": "f", "project_id": pid, "company_id": "co-a", "status": "queued", "not_before": None, "file_name": "A.pdf",
                   "enqueued_at": datetime.now(timezone.utc)}
            db[server.PLAN_INDEX_JOBS].docs.append(job)
            out = [await self.bar(c, "co-a", pid)]
            job.update(status="running", lease_until=datetime.now(timezone.utc) + timedelta(minutes=3))     # a web server of before
            out.append(await self.bar(c, "co-a", pid))
            job.update(status="queued")
            await here(db, "reader:x")
            out.append(await self.bar(c, "co-a", pid))
            await R.say_gone(db, "reader:x")
            with setting(None):
                out.append(await self.bar(c, "co-a", pid))
            await db[plan_set_run.RUNS].update_one({"_id": pid}, {"$set": {"state": "done"}})
            return out, await self.bar(c, "co-a", pid)
        (nobody, *others), over = self.drive(db, go, env={R.SETTING: "off"})
        self.says_that_nobody_reads(nobody)
        self.assertEqual([v["words"] for v in others], ["Getting started"] * 3, "at work, a reader there, a web server that reads")
        self.assertNotEqual(over["detail"], R.NOBODY_READS, "a run that is over waits for nobody")

    def test_unset_nothing_of_this_is_written(self):
        db, pids = _world(("co-a",))
        pid = pids["co-a"][0]

        async def go(c):
            await self.run_for(c, "co-a", pid)
            await H.tick()
            st = await self.status(c, "co-a", pid)
            self.passes.let_go(pid)
            await H.until(lambda: db[Q.QUEUE].docs[0]["status"] == "done")
            return st
        self.drive(db, go, env={R.SETTING: ""})
        self.assertEqual(db[R.READERS].docs, [])
        self.assertEqual({d["_id"] for d in db[R.LOCKS].docs} - {"slot:0", "questions:0"}, set())
        self.assertTrue(all("live" not in d for d in db[server.GLYPH_PASS_RUNS].docs))


class WhatTheWebServerStillDoes(unittest.TestCase):

    def test_a_reader_sends_no_mail_and_the_web_server_sends_it_once(self):
        sent = []

        async def mail(key, *a, **k):
            sent.append((R.mode(), key))

        async def go():
            db = H.YieldingDB()
            with patch.object(server, "db", db), patch.object(server, "_operator_alert", mail), \
                    patch.object(server, "_SENTRY_AVAILABLE", False):
                with setting("reader"):
                    await server._plan_alert("read_failed", "p", "k1", "ValueError")
                with setting("off"):
                    watches = [R.OffWatch(server), R.OffWatch(server)]
                    for _ in range(2):
                        await asyncio.gather(*[w.look() for w in watches])
        run(go)
        self.assertEqual(sent, [("off", "plan_alert:k1")])

    def test_the_lists_of_a_finished_reading_are_made_where_people_open_them(self):
        made = []

        async def warm(pid):
            made.append(pid)

        async def go():
            db = H.YieldingDB()
            with patch.object(server, "db", db), patch.object(server, "_warm_takeoff_summary", warm), \
                    patch.object(server, "_warm_model3d", warm), setting("off"):
                w = R.OffWatch(server)
                await Q.reserve(db, "read", "p", company_id="co")
                await db[Q.QUEUE].update_one({"_id": "read:p"}, {"$set": {"status": "done", "finished_at": datetime.now(timezone.utc)}})
                await w.look()
                await w.look()
        run(go)
        self.assertEqual(made, ["p", "p"], "the lists and the 3D building, once each")

    def test_the_operators_hear_when_nobody_reads(self):
        told = []

        async def alert(step, *_a, **_k):
            told.append(step)

        async def go():
            db = H.YieldingDB()
            with patch.object(server, "db", db), patch.object(server, "_plan_alert", alert), setting("off"):
                w = R.OffWatch(server)
                await Q.reserve(db, "read", "p", company_id="co")
                await w.look()
                w.alone = time.monotonic() - R.NOBODY_SECONDS - 1
                await here(db, "reader:x")
                await w.look()
                with_one = list(told)
                await R.say_gone(db, "reader:x")
                await w.look()
                w.alone = time.monotonic() - R.NOBODY_SECONDS - 1
                await w.look()
                return with_one
        self.assertEqual(run(go), [])
        self.assertEqual(told, ["no_reading_server"])

    def test_they_hear_it_whatever_was_left_behind(self):
        """The only reader dies while it works and nothing else is in line; a file whose pause is over; a sheet's pictures."""
        now = datetime.now(timezone.utc)
        ago, later = now - timedelta(minutes=5), now + timedelta(minutes=5)
        jobs, tiles = server.PLAN_INDEX_JOBS, server.sheet_pipeline.JOBS
        for where, row, waits in (
                (Q.QUEUE, {"status": "running", "lease_until": ago}, True), (Q.QUEUE, {"status": "running", "lease_until": later}, False),
                (Q.QUEUE, {"status": "done"}, False),
                (jobs, {"status": "running", "lease_until": ago}, True), (jobs, {"status": "running", "lease_until": later}, False),
                (jobs, {"status": "queued", "not_before": None}, True), (jobs, {"status": "queued", "not_before": ago}, True),
                (jobs, {"status": "queued", "not_before": later}, False), (jobs, {"status": "done"}, False),
                (tiles, {"status": "queued"}, True), (tiles, {"status": "running", "lease_until": ago}, True), (tiles, {"status": "done"}, False)):
            told = []

            async def alert(step, *_a, **_k):
                told.append(step)

            async def go():
                db = H.YieldingDB()
                db[where].docs.append({"_id": "x", "project_id": "p", **row})
                with patch.object(server, "db", db), patch.object(server, "_plan_alert", alert), setting("off"):
                    w = R.OffWatch(server)
                    await w._anybody_there()
                    w.alone = w.alone and time.monotonic() - R.NOBODY_SECONDS - 1
                    await w._anybody_there()
            with self.subTest(where=where, **{k: v for k, v in row.items() if k == "status"}, waits=waits):
                run(go)
                self.assertEqual(told, ["no_reading_server"] if waits else [])


if __name__ == "__main__":
    unittest.main()
