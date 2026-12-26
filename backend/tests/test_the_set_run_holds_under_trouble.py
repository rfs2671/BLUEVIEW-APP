"""What goes wrong on a normal bad day, and what the set run does about it (2026-12-24).

The reading service turns us away for a while; a broken or wrong file is deleted; a file is sent again from
another phone; a file comes in at the very last moment; the picture questions fail; the server stops at the moment
the end is told; a reading takes longer than an hour and a half. Every class here fails on 90777854.
"""
from __future__ import annotations

import asyncio
import re
import sys
import unittest
from collections import Counter
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from bson import ObjectId
from pymongo.errors import AutoReconnect

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H
from plan_run_harness import server
from test_a_set_run_from_upload_to_ready import MB, R, _Run, _utc, _world
from quick_away import quick_away
from set_run_world import World, replay
from test_pages_side_by_side_change_nothing import Service, rows_of, run

from lib import page_clock, plan_eta


# ── the reading service turns us away ───────────────────────────────────────

class Busy(Service):
    """Says no to the calls number a to b, with `code` ("connect" = it is never reached), and then answers."""

    def __init__(self, seed, a, b, code=429, **kw):
        super().__init__(seed, **kw)
        self.a, self.b, self.code, self.refused, self.paid = a, b, code, 0, Counter()

    def client(self, *args, **kw):
        svc, real = self, super().client(*args, **kw)

        class _Http:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, json=None, **k):
                n = len(svc.posts)
                got = await real.post(url, json=json, **k)
                if svc.a <= n < svc.b:
                    svc.refused += 1
                    if svc.code == "connect":
                        raise type("ConnectError", (Exception,), {})("no route")
                    got.status_code = svc.code
                else:
                    import base64
                    svc.paid[base64.b64decode(json["messages"][0]["content"][0]["image_url"]["url"].split(",")[1])] += 1
                return got
        return _Http()


class AShortStretchLosesNoSheet(unittest.TestCase):

    def test_refused_pages_are_asked_again_before_the_file_is_done(self):
        plain, ends, _ = run(Service(1), 12)
        for code in (429, 500, 503, "connect"):
            with self.subTest(code=code):
                svc = Busy(1, 4, 12, code)
                db, ends, _ = run(svc, 12)
                self.assertEqual(ends, ["done"])
                self.assertEqual(rows_of(db), rows_of(plain), "the same sheets, number for number")
                self.assertGreaterEqual(svc.refused, 8)
                self.assertEqual(sorted(svc.paid.values()), [1] * 12, "not one paid call more")

    def test_a_restart_in_the_pause_uses_no_try(self):
        svc = Busy(1, 0, 10 ** 6)
        real, cut = server._run_plan_index_job, [0]

        async def stopped(job, who):                # the server is told to stop while the pages wait
            if cut[0] >= 4:
                svc.b = 0
                return await real(job, who)
            cut[0] += 1
            page_clock.SERVICE = page_clock.Away(sleep=lambda s: asyncio.sleep(3600))
            task = asyncio.create_task(real(job, who))
            while page_clock.SERVICE.waiting < 3 and not task.done():
                await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            return "stopped"
        with patch.object(server, "_run_plan_index_job", stopped), patch.object(server, "_claim_plan_index_job", self._claim):
            db, ends, _ = run(svc, 3)
        self.assertEqual(ends, ["stopped"] * 4 + ["done"], "stopped four times, and every sheet is still read")
        self.assertEqual(len(db.document_page_index.docs), 3)
        self.assertEqual(sorted(svc.paid.values()), [1] * 3)

    async def _claim(self, who):
        db = server.db
        H.age_leases(db)
        for j in db["plan_index_jobs"].docs:
            if j["status"] in ("queued", "running"):
                j.update(status="running")
                return dict(j)

    def test_no_key_is_asked_for_seldom(self):
        """An hour of it (quick_away) for three sheets: each once in five minutes. What becomes of them:
        test_a_service_failure_is_not_a_bad_sheet."""
        svc = Busy(1, 0, 10 ** 6, 401)
        _db, ends, _ = run(svc, 3)
        self.assertEqual(ends, ["failed"])
        self.assertLess(len(svc.posts), 40)


class HowLongItWaits(unittest.TestCase):

    def drive(self, go):
        return asyncio.run(go(quick_away(give_up=None)))

    def test_growing_pauses_the_ones_it_asked_for_and_an_end(self):
        async def go(away):
            call, waits = page_clock.Refused(), []
            while away.refused(call):
                waits.append(round(await away.wait()))
            return waits, call
        waits, _call = self.drive(go)
        self.assertEqual(waits[:6], [5, 10, 20, 40, 60, 60])
        self.assertAlmostEqual(sum(waits), page_clock.Away.GIVE_UP_S, delta=30)

        async def asked(away):
            self.assertTrue(away.refused(page_clock.Refused(), 37))
            return await away.wait()
        self.assertEqual(self.drive(asked), 37)

    def test_one_page_asks_first(self):
        async def go(away):
            calls = [page_clock.Refused() for _ in range(3)]
            for c in calls:
                self.assertTrue(away.refused(c))
            self.assertEqual(away.times, 1, "pages refused in one moment are one refusal")
            t0, out = away.time[0], []

            async def one():
                await away.wait()
                out.append(away.time[0] - t0)
                if len(out) == 1:
                    away.answered()
            await asyncio.gather(*(one() for _ in calls))
            return out
        out = self.drive(go)
        self.assertGreaterEqual(out[0], 5)
        self.assertEqual(len(out), 3)

    def test_a_page_that_alone_meets_errors_does_not_hold_the_file(self):
        async def go(away):
            call, n = page_clock.Refused(), 0
            while away.refused(call, error=True):
                n += 1
                await away.wait()
                away.answered()                     # another page
            return n
        self.assertEqual(self.drive(go), page_clock.Away.OWN_MOST)


class TheBarSaysTheServiceIsBusy(unittest.TestCase):

    def test_the_range_the_words_and_the_why(self):
        w = World(3, added=False)
        facts = w.facts(w.index_end * .6)
        before, after = plan_eta.estimate(facts), plan_eta.estimate({**facts, "away_s": 600.0})
        self.assertGreater(after["high_s"], before["high_s"] + 600)
        self.assertEqual(after["needs"]["away"], 600)
        self.assertEqual(R._why_later({"needs": before["needs"]}, after, facts), "away")


# ── files deleted, sent again, sent at the last moment ──────────────────────

class _Trouble(_Run):

    def row(self, db, pid, name, fid=None, upload_id=None, **kw):
        db["project_files"].docs.append({"_id": ObjectId(fid) if fid else ObjectId(), "project_id": pid, "company_id": "co-a", "name": name,
                                         "size": 5 * MB, "is_deleted": False, "created_at": _utc(), "r2_key": f"k/{name}", **({"upload_id": upload_id} if upload_id else {}), **kw})
        fid = str(db["project_files"].docs[-1]["_id"])
        db["document_page_index"].docs += [{"_id": ObjectId(), "project_id": pid, "file_id": fid, "page_number": k, "page_complete": True,
                                            "index_state": "read", "index_version": 3} for k in (1, 2, 3)]

    def delete(self, db, pid, fid):
        """As the Files screen's delete leaves it: the row is gone, and the job's file record says when."""
        db["project_files"].docs = [d for d in db["project_files"].docs if str(d["_id"]) != fid]
        docs = db["plan_reading_files"].docs
        doc = next((d for d in docs if d["project_id"] == pid), None)
        if doc is None:
            docs.append(doc := {"_id": ObjectId(), "project_id": pid})
        doc.setdefault("removed", {})[fid] = _utc()

    async def ready(self, db, c, pid, names=("AR.pdf",)):
        """Sent, read, and the floor plans begun. -> the file ids"""
        await self.say(c, pid, [{"name": n, "size": 5 * MB} for n in names], read_after=True)
        fids = []
        for n in names:
            fids.append(await self.file(db, pid, n))
            self.row(db, pid, n, fids[-1])
            self.read(db, fids[-1])
        for _ in range(3):
            await H.tick()
        self.assertEqual(len(self.passes.started), 1)
        return fids

    def told(self, db):
        return [(n["severity"], n["title"]) for n in db["notifications"].docs]

    def play(self, go, db=None):
        db, pids = (db, None) if db else _world()
        pid = pids["co-a"][0]
        return db, pid, self.drive(db, lambda c: go(db, pid, c))


class ADeletedFileIsNotMissing(_Trouble):

    def test_the_broken_one_and_the_one_sent_in_its_place(self):
        for again in (False, True):
            with self.subTest(again=again):
                self.setUp()

                async def go(db, pid, c):
                    await self.say(c, pid, [{"name": n, "size": 5 * MB} for n in ("AR.pdf", "ST.pdf")], read_after=True)
                    a, s = [await self.file(db, pid, n) for n in ("AR.pdf", "ST.pdf")]
                    self.row(db, pid, "AR.pdf", a)
                    self.read(db, a)
                    next(d for d in db["plan_index_jobs"].docs if d["_id"] == s).update(status="failed", finished_at=_utc())
                    self.delete(db, pid, s)
                    if again:
                        s2 = await self.file(db, pid, "ST.pdf")
                        self.row(db, pid, "ST.pdf", s2)
                        self.read(db, s2)
                    for _ in range(3):
                        await H.tick()
                    self.passes.let_go(pid)
                    await H.settle()
                    for _ in range(6):
                        await H.tick()
                    return await self.bar(c, pid)
                db, _pid, v = self.play(go)
                self.assertEqual((v["state"], v["words"], v["gaps"], v["unread"]), ("done", "Your drawings are ready", False, []))
                self.assertEqual(self.told(db), [("info", "Your drawings are ready")])


class AWrongFileDeletedWhileThePlansAreRead(_Trouble):

    def test_deleted_after_the_reading_looked_for_the_last_time(self):
        """The reading ends well and has the wrong file in it: it is read once more without it."""
        async def go(db, pid, c):
            _a, w = await self.ready(db, c, pid, ("AR.pdf", "wrong.pdf"))
            self.delete(db, pid, w)
            self.passes.let_go(pid)
            for _ in range(10):
                await H.tick()
            return await self.bar(c, pid)
        db, pid, v = self.play(go)
        self.assertEqual((v["state"], len(self.passes.started)), ("done", 2))
        self.assertFalse(db["plan_reading_files"].docs[0].get("removed"), "the last reading did not have it")

    def test_the_plans_are_read_once_more_and_it_ends_ready(self):
        real = self.passes

        class Passes(type(real)):
            async def __call__(self, pid, actor=None, progress=None):
                await super().__call__(pid, actor, progress)
                return {"aborted": "wrong.pdf was deleted", "newer": "wrong.pdf was deleted"} if len(self.started) == 1 else {}
        self.passes = Passes()

        async def go(db, pid, c):
            _a, w = await self.ready(db, c, pid, ("AR.pdf", "wrong.pdf"))
            self.delete(db, pid, w)
            await H.tick()
            during = await self.bar(c, pid)
            self.passes.let_go(pid)
            for _ in range(10):
                await H.tick()
            return during, await self.bar(c, pid)
        db, pid, (during, v) = self.play(go)
        self.assertIn("wrong.pdf was deleted", " ".join(n["words"] for n in during["notes"]))
        self.assertEqual((v["state"], v["words"]), ("done", "Your drawings are ready"))
        self.assertEqual(len(self.passes.started), 2, "once more, and not for ever")
        self.assertEqual(self.told(db), [("info", "Your drawings are ready")])


class AFileSentAgainIsTheSameFile(unittest.TestCase):
    F = staticmethod(lambda n, i, size=1000, over=False: {"name": n, "size": size, "sent": 0, "over": over, "id": i})

    def look(self, words, came, after=0):
        """`words`: [(minute, files)], `came`: [(name, id)] -> what is sent, here and missing at the last word + `after` s."""
        async def go():
            db, now = H.YieldingDB(), _utc()
            for minute, files in words:
                t = now + timedelta(minutes=minute)
                await R.begin(db, "p1", "c", by="u", source="upload", read_after=True, files=R.clean_files(files), now=t)
            for i, (name, uid) in enumerate(came):
                db["project_files"].docs.append({"_id": f"f{i}", "project_id": "p1", "name": name, "size": 1000, "upload_id": uid, "created_at": now})
                await R.arrived(db, "p1", name, uid)
            return (await R.gather(db, "p1", await db[R.RUNS].find_one({"_id": "p1"}), t + timedelta(seconds=after)))["upload"]
        return asyncio.run(go())

    def test_from_another_phone_after_the_first_one_closed(self):
        F = self.F
        first = [F("AR.pdf", "a1-aaaa"), F("ST.pdf", "a2-aaaa"), F("PL.pdf", "a3-aaaa")]
        up = self.look([(0, first), (10, [F("ST.pdf", "b2-aaaa"), F("PL.pdf", "b3-aaaa")])],
                       [("AR.pdf", "a1-aaaa"), ("ST.pdf", "b2-aaaa"), ("PL.pdf", "b3-aaaa")])
        self.assertEqual(up, {"files": 3, "here": 3, "sending": False, "missing": []})
        # while the second phone still sends: waited for, by the new sending
        up = self.look([(0, first), (10, [F("ST.pdf", "b2-aaaa"), F("PL.pdf", "b3-aaaa")])], [("AR.pdf", "a1-aaaa"), ("ST.pdf", "b2-aaaa")])
        self.assertEqual((up["files"], up["here"], up["sending"], up["missing"]), (3, 2, True, []))

    def test_a_file_that_is_still_missing_stays_missing(self):
        F = self.F
        first = [F("AR.pdf", "a1-aaaa"), F("ST.pdf", "a2-aaaa"), F("PL.pdf", "a3-aaaa")]
        up = self.look([(0, first), (10, [F("PL.pdf", "b3-aaaa")])], [("AR.pdf", "a1-aaaa"), ("PL.pdf", "b3-aaaa")])
        self.assertEqual((up["here"], up["missing"]), (2, ["ST.pdf"]))
        # two different files of one name, sent by one screen: one that came does not stand for the other
        up = self.look([(0, [F("plan.pdf", "a1-aaaa"), F("plan.pdf", "a2-aaaa", 2000)])], [("plan.pdf", "a1-aaaa")], after=400)
        self.assertEqual((up["here"], up["missing"]), (1, ["plan.pdf"]))
        # a corrected copy that failed is not covered by the copy before it
        up = self.look([(0, [F("plan.pdf", "a1-aaaa")]), (10, [F("plan.pdf", "b1-aaaa", 1200, True)])], [("plan.pdf", "a1-aaaa")])
        self.assertEqual((up["here"], up["missing"]), (1, ["plan.pdf"]))

    def test_property_one_file_covers_one_file(self):
        import random
        for seed in range(300):
            r = random.Random(seed)
            names = [r.choice(("a.pdf", "b.pdf")) for _ in range(r.randint(1, 5))]
            first = [self.F(n, f"x{i}-aaaa", 1000 + i) for i, n in enumerate(names)]
            got = [i for i in range(len(names)) if r.random() < .5]
            second = [i for i in range(len(names)) if i not in got and r.random() < .7]
            back = [i for i in second if r.random() < .7]
            words = [(0, first)] + ([(10, [self.F(names[i], f"y{i}-aaaa", 1000 + i) for i in second])] if second else [])
            up = self.look(words, [(names[i], f"x{i}-aaaa") for i in got] + [(names[i], f"y{i}-aaaa") for i in back], after=400)
            with self.subTest(seed=seed):
                self.assertEqual(up["files"], len(names))
                self.assertEqual(sorted(up["missing"]), sorted(names[i] for i in range(len(names)) if i not in got and i not in back))


class AFileAnnouncedInTheLastMoment(_Trouble):

    def test_the_run_goes_on_and_reads_it(self):
        async def go(db, pid, c):
            await self.ready(db, c, pid)
            self.passes.let_go(pid)
            await H.settle()
            real, n = R.keep_paces, [0]

            async def slow(*a, **k):                # the last look is between two database calls: the phone's word comes in
                await real(*a, **k)
                n[0] += 1
                if n[0] == 1:
                    await self.say(c, pid, [{"name": "ST.pdf", "size": 5 * MB, "sent": 0, "id": "up-0002"}], read_after=True)
            with patch.object(R, "keep_paces", slow):
                for _ in range(6):
                    await H.tick()
            between, said = await self.bar(c, pid), self.told(db)
            fid = await self.file(db, pid, "ST.pdf")
            self.row(db, pid, "ST.pdf", fid, "up-0002")
            await server._set_run_arrived(pid, "ST.pdf", "up-0002")
            self.read(db, fid)
            for _ in range(8):
                await H.tick()
            return n[0], between, said, await self.bar(c, pid)
        db, _pid, (looks, between, said, v) = self.play(go)
        self.assertGreaterEqual(looks, 1)
        self.assertEqual((between["state"], said), ("working", []), "nobody was told it is ready")
        self.assertEqual((v["state"], len(self.passes.started)), ("done", 2))
        self.assertEqual(self.told(db), [("info", "Your drawings are ready")])


# ── the picture questions ───────────────────────────────────────────────────

class TheQuestionsAreReadyOnlyWhenTheyAre(_Trouble):

    def _ends(self, prepare):
        self._prepare = prepare

        async def go(db, pid, c):
            await self.ready(db, c, pid)
            self.passes.let_go(pid)
            for _ in range(7):
                await H.tick()
            return await self.bar(c, pid)
        return self.play(go)

    def test_they_failed_or_were_stopped(self):
        async def boom(pid):
            raise RuntimeError("page not opened")

        async def lost(pid):
            return {"lost": "newer_drawing"}
        for prepare in (boom, lost):
            with self.subTest(prepare.__name__):
                self.setUp()
                db, _pid, v = self._ends(prepare)
                self.assertEqual((v["state"], v["gaps"]), ("done", True))
                self.assertIn("picture questions", v["words"])
                self.assertNotIn("picture questions are ready", v["detail"])
                self.assertIn("lists, the 3D building", v["detail"])
                self.assertEqual({p["key"]: p["ready"] for p in v["parts"]}, {"sheets": True, "results": True, "questions": False})
                self.assertEqual([s for s, _t in self.told(db)], ["warning"])

    def test_the_ones_of_the_reading_before_do_not_count(self):
        """The database is away as the second reading is noted: the questions are still made from it."""
        async def go(db, pid, c):
            await self.ready(db, c, pid)
            self.passes.let_go(pid)
            await H.settle()
            await H.tick()
            await self.say(c, pid, [{"name": "ST.pdf", "size": 5 * MB}], read_after=True)
            fid = await self.file(db, pid, "ST.pdf")
            self.row(db, pid, "ST.pdf", fid)
            self.read(db, fid)
            real, hit = R.keep, [0]

            async def keep(d, p, run_, fields):
                if fields.get("reading_asked") and not hit[0]:
                    hit[0] = 1
                    raise AutoReconnect("connection closed")
                return await real(d, p, run_, fields)
            with patch.object(R, "keep", keep):
                for _ in range(10):
                    await H.tick()
            jobs = {j["_id"].split(":")[0]: j for j in db["plan_run_queue"].docs}
            return hit[0], jobs, await self.bar(c, pid)
        _db, _pid, (hit, jobs, v) = self.play(go)
        self.assertEqual((hit, len(self.passes.started), v["state"]), (1, 2, "done"))
        self.assertGreaterEqual(jobs["questions"]["started_at"], jobs["read"]["finished_at"])

    def test_a_start_that_was_refused_is_asked_again(self):
        async def go(db, pid, c):
            await self.ready(db, c, pid)
            self.passes.let_go(pid)
            await H.settle()
            server._SPOT_RUNNING.add(pid)
            await server._set_runs_tick()
            server._SPOT_RUNNING.discard(pid)
            for _ in range(8):
                await H.tick()
            return await self.bar(c, pid)
        _db, _pid, v = self.play(go)
        self.assertEqual((v["state"], v["words"]), ("done", "Your drawings are ready"))


class TheEndIsTold(_Trouble):

    def test_once_though_the_connection_drops_at_that_moment(self):
        real, n = server._notifications_inbox.dispatch_notification, [0]

        async def flaky(*a, **k):
            n[0] += 1
            if n[0] == 1:
                raise AutoReconnect("connection closed")
            return await real(*a, **k)

        async def go(db, pid, c):
            await self.ready(db, c, pid)
            self.passes.let_go(pid)
            for _ in range(10):
                await H.tick()
            return n[0]
        with patch.object(server._notifications_inbox, "dispatch_notification", flaky):
            db, pid, tries = self.play(go)
        self.assertEqual(self.told(db), [("info", "Your drawings are ready")])
        self.assertTrue(self.run_doc(db, pid)["notified"])
        self.assertLessEqual(tries, 4, "asked until all have it, and then no more")

    def test_a_file_that_never_came_is_told_when_the_screen_is_closed(self):
        async def go(db, pid, c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}, {"name": "PL.pdf", "size": 5 * MB}], read_after=True)
            fid = await self.file(db, pid, "AR.pdf")
            self.row(db, pid, "AR.pdf", fid)
            self.read(db, fid)
            await H.tick()
            self.assertEqual(self.told(db), [])
            up = self.run_doc(db, pid)["upload"]
            up["seen_at"] = _utc() - timedelta(minutes=10)
            for f in up["files"]:
                f["at"] = up["seen_at"]
            for _ in range(4):
                await H.tick()
            return await self.bar(c, pid)
        db, _pid, v = self.play(go)
        self.assertEqual(v["state"], "waiting")
        self.assertEqual(self.told(db), [("warning", "PL.pdf did not arrive")])


# ── long work ───────────────────────────────────────────────────────────────

class ALongReadingThatGetsOnIsNotStopped(_Run):

    def _long(self, moves):
        class Progress:
            n = 0

            def estimate_state(self):
                self.n += 1
                return {"stage": "openings", "done": {"openings": self.n if moves else 1}, "occurrences": {}, "sub": None}

            def still_for(self):
                return 0.0 if moves else 99.0

        async def go(db, c):
            t = [asyncio.get_running_loop().time()]

            async def work():
                await asyncio.sleep(.9)
                return ("done", None)
            job = {"_id": "read:p1", "kind": "read", "project_id": "p1"}
            server._GLYPH_PASS_PROGRESS["p1"] = Progress()
            with patch.object(server, "_run_reading", lambda pid, j: work()), patch.object(server, "_run_still_limit", lambda: .4), \
                    patch.object(server, "RUN_LOOK_SECONDS", .05, create=True):
                try:
                    return await server._run_capped(job), job, asyncio.get_running_loop().time() - t[0]
                except Exception as e:
                    return e, job, None
        db, _pids = _world()
        return self.drive(db, lambda c: go(db, c))

    def test_it_is_stopped_only_when_nothing_gets_done(self):
        got, job, _s = self._long(True)
        self.assertEqual((got, job.get("timed_out")), (("done", None), None))
        got, job, _s = self._long(False)
        self.assertNotEqual(got, ("done", None))
        self.assertIn("was stopped", str(job["timed_out"]))


class WeighingIsLinear(unittest.TestCase):

    def test_each_name_is_decoded_once_a_page(self):
        placed = Counter({b"Fm%d" % i: 2 for i in range(400)})
        placed[b"Sym#20A"] = 3
        n = [0]
        real = re.sub

        def sub(*a, **k):
            n[0] += 1
            return real(*a, **k)

        with patch.object(page_clock.re, "sub", sub):
            names = page_clock._by_name(placed)
        self.assertEqual((names["/Fm7"], names["/Sym A"], names.get("/other")), (2, 3, None))
        self.assertLessEqual(n[0], 401)


# ── the words ───────────────────────────────────────────────────────────────

class TheWords(unittest.TestCase):

    def test_one_of_many(self):
        self.assertEqual(R.one_of("floor plans checked for doors"), "floor plan checked for doors")
        self.assertEqual(R.one_of("sheets lined up"), "sheet lined up")

    def test_a_first_estimate_is_said_once_and_sending_is_said_while_it_goes_on(self):
        for seed in range(8):
            w = World(seed)
            seq, _t0 = replay(w)
            rough, last = [], 0.0
            for t, view in seq:
                rough.append((view["rough"], len(rough) and view["bar"] < last - 1e-9))
                last = view["bar"]
                sending = any(f["announced"] <= t < f["sent"] for f in w.files)
                self.assertEqual(view["sending"], sending)
                self.assertTrue(not sending or [s["state"] for s in view["steps"] if s["key"] == "send"] in ([], ["now"]))
            with self.subTest(seed=seed):
                left = [r for r, _b in rough].index(False)
                again = next((i for i, (r, _b) in enumerate(rough) if r and i > left), None)
                self.assertTrue(again is None or rough[again][1], "it comes back only when the bar went back")


if __name__ == "__main__":
    unittest.main()
