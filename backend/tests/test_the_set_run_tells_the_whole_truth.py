"""What two people who tried to break the one bar found on 521c5e60 (2026-12-24), each cured by its cause.

A drawing that came in while the floor plans were read was left out under "Your drawings are ready"; two files of
one name were one file; a file that could not be read was not named; a file between "saved" and "in the queue"
stopped the run for good; pages in work were said to have failed; the longest steps had no count; and the clash was
counted twice beside runs stored before it had a step of its own. Every class here fails on that commit.
"""
from __future__ import annotations

import sys
import unittest
import re
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from bson import ObjectId

sys.path.insert(0, str(Path(__file__).resolve().parent))

import plan_run_harness as H  # noqa: E402
from plan_run_harness import server  # noqa: E402
import set_run_world as W  # noqa: E402
from test_a_set_run_from_upload_to_ready import MB, _Run, _utc, _world  # noqa: E402

from lib import drawing_files, plan_eta, plan_set_run as R  # noqa: E402
from lib.plan_pass_progress import PassProgress  # noqa: E402

READY = "Your drawings are ready"


def _row(db, pid, fid, name, **kw):
    row = {"_id": ObjectId(fid), "project_id": pid, "company_id": "co-a", "name": name, "size": 5 * MB,
           "is_deleted": False, "created_at": _utc(), **kw}
    db["project_files"].docs.append(row)
    return row


class _One(_Run):

    async def ticks(self, n=6):
        for _ in range(n):
            await H.tick()

    def told(self, db):
        return [(n["severity"], n["title"]) for n in db["notifications"].docs]


class ADrawingThatComesInWhileThePlansAreRead(_One):

    def _late(self, when_sent):
        """AR.pdf is being read for the plans; ST.pdf comes in, whole at `when_sent` ("before" | "after" the end)."""
        db, pids = _world()
        pid = pids["co-a"][0]
        seen = {}

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            await self.ticks(3)
            seen["first"] = await self.bar(c, pid)
            await self.say(c, pid, [{"name": "ST.pdf", "size": 5 * MB, "sent": MB}], read_after=True)
            await H.tick()
            seen["added"] = await self.bar(c, pid)
            if when_sent == "before":
                self.read(db, await self.file(db, pid, "ST.pdf"))
                await H.tick()
            self.passes.let_go(pid)
            await H.settle()
            await self.ticks()
            seen["over"] = await self.bar(c, pid)
            seen["told"] = self.told(db)
            if when_sent == "after":
                self.read(db, await self.file(db, pid, "ST.pdf"))
            await self.ticks()
            seen["end"] = await self.bar(c, pid)
            for _ in range(3):
                await H.tick()
        self.drive(db, go)
        return db, pid, seen

    def test_it_is_read_with_them_before_anything_is_called_ready(self):
        for when in ("before", "after"):
            with self.subTest(sent=when):
                self.setUp()
                db, pid, seen = self._late(when)
                if when == "after":
                    self.assertEqual((seen["over"]["state"], seen["told"]), ("working", []), seen["over"]["words"])
                    self.assertIn("read once more with it", " ".join(n["words"] for n in seen["over"]["notes"]))
                self.assertEqual(self.passes.started, [pid, pid], "a second reading has both files, and there is no third")
                self.assertEqual((seen["end"]["state"], seen["end"]["words"]), ("done", READY))
                self.assertEqual(self.told(db), [("info", READY)])

    def test_the_time_says_so_while_the_first_reading_goes_on(self):
        _db, _pid, seen = self._late("after")
        one, two = seen["first"], seen["added"]
        self.assertGreater(R._when(two["ready_to"]) - R._when(one["ready_to"]), timedelta(minutes=3))

    def test_the_questions_are_made_from_the_second_reading(self):
        db, pid, _seen = self._late("before")
        self.assertGreater(self.run_doc(db, pid)["questions_asked"], self.run_doc(db, pid)["reading_asked"])


class OneFileIsNotAnother(_One):

    def _two(self, first, second, *, ids=False):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            files = [dict(first, **({"id": "up-aaaa1"} if ids else {})), dict(second, **({"id": "up-bbbb2"} if ids else {}))]
            await self.say(c, pid, files, read_after=True)
            kept = len(self.run_doc(db, pid)["upload"]["files"])
            fid = await self.file(db, pid, first["name"])
            if ids:
                _row(db, pid, fid, first["name"], upload_id="up-aaaa1")
                await server._set_run_arrived(pid, first["name"], "up-aaaa1")
            self.read(db, fid)
            await self.ticks(3)
            return kept, len(self.passes.started), await self.bar(c, pid)
        return self.drive(db, go)

    def test_two_files_of_one_name_are_both_waited_for(self):
        kept, started, bar = self._two({"name": "plan.pdf", "size": 5 * MB}, {"name": "plan.pdf", "size": 60 * MB, "sent": 9 * MB})
        self.assertEqual((kept, started, bar["words"], bar["detail"]), (2, 0, "Sending the files", "1 of 2 files sent"))

    def test_the_same_name_and_size_too(self):
        kept, started, bar = self._two({"name": "plan.pdf", "size": 5 * MB}, {"name": "plan.pdf", "size": 5 * MB})
        self.assertEqual((kept, started, bar["detail"]), (2, 0, "1 of 2 files sent"))

    def test_by_the_id_of_the_upload(self):
        self.setUp()
        kept, started, bar = self._two({"name": "plan.pdf", "size": 5 * MB}, {"name": "plan.pdf", "size": 5 * MB}, ids=True)
        self.assertEqual((kept, started, bar["detail"]), (2, 0, "1 of 2 files sent"))

    def test_one_upload_answered_twice_is_one_file(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "a.pdf", "size": MB, "id": "up-aaaa1"}, {"name": "a.pdf", "size": 2 * MB}])
            for _ in range(2):
                await server._set_run_arrived(pid, "a.pdf", "up-aaaa1")
            return self.run_doc(db, pid)["came"]
        self.assertEqual(list(self.drive(db, go).values()), [1])

    def test_a_corrected_file_of_a_name_already_read_is_waited_for(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}], read_after=True)
            fid = await self.file(db, pid, "AR.pdf")
            await H.tick()
            await self.say(c, pid, [{"name": "AR.pdf", "size": 40 * MB, "sent": 20 * MB}], read_after=True)
            self.read(db, fid)
            await self.ticks(3)
            return len(self.passes.started), await self.bar(c, pid)
        started, bar = self.drive(db, go)
        self.assertEqual((started, bar["words"]), (0, "Sending the files"))


class WhatCouldNotBeReadIsNamed(_One):

    def test_one_file_of_two(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": n, "size": 5 * MB} for n in ("AR.pdf", "ST.pdf")], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            bad = await self.file(db, pid, "ST.pdf")
            _row(db, pid, bad, "ST.pdf")
            next(j for j in db["plan_index_jobs"].docs if j["_id"] == bad).update(status="failed", finished_at=_utc())
            await self.ticks(3)
            mid = await self.bar(c, pid)
            self.passes.let_go(pid)
            await H.settle()
            await self.ticks()
            return mid, await self.bar(c, pid)
        mid, end = self.drive(db, go)
        self.assertIn("ST.pdf could not be read", " ".join(n["words"] for n in mid["notes"]))
        self.assertIn("that could be read", mid["parts"][0]["words"])
        self.assertEqual((end["state"], end["words"], end["gaps"]), ("done", "Ready, but ST.pdf could not be read", True))
        self.assertIn("ST.pdf could not be read. It is not in these numbers.", end["detail"])
        self.assertEqual(self.told(db), [("warning", "Ready, but ST.pdf could not be read")])

    def test_a_locked_file_that_never_reached_the_queue(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": n, "size": 5 * MB} for n in ("AR.pdf", "PL.pdf")], read_after=True)
            self.read(db, await self.file(db, pid, "AR.pdf"))
            _row(db, pid, str(ObjectId()), "PL.pdf", read_problem=drawing_files.PASSWORD)
            await server._set_run_arrived(pid, "PL.pdf")
            await self.ticks(3)
            self.passes.let_go(pid)
            await H.settle()
            await self.ticks()
            return await self.bar(c, pid)
        self.assertEqual(self.drive(db, go)["words"], "Ready, but PL.pdf could not be read")

    def test_a_newer_version_that_cannot_be_read_leaves_the_one_before_in_use(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            fid = str(ObjectId())
            _row(db, pid, fid, "AR.pdf", read_problem=drawing_files.PASSWORD, read_hash="h", read_at=_utc())
            db["document_page_index"].docs += [{"_id": f"p{i}", "project_id": pid, "file_id": fid, "page_number": i,
                                                "page_complete": True, "file_name": "AR.pdf"} for i in (1, 2)]
            sit = {"unread": ["AR.pdf"], "file_ids": [], "upload": {"missing": []}}
            return await server._set_run_gaps(pid, sit)
        short, said = self.drive(db, go)
        self.assertEqual(short, "the new AR.pdf could not be read")
        self.assertNotIn("not in these numbers", said)
        self.assertIn("the one before is used", said)

    def test_none_of_them(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}])
            bad = await self.file(db, pid, "AR.pdf")
            _row(db, pid, bad, "AR.pdf")
            next(j for j in db["plan_index_jobs"].docs if j["_id"] == bad).update(status="failed", finished_at=_utc())
            await self.ticks(3)
            return await self.bar(c, pid)
        end = self.drive(db, go)
        self.assertEqual((end["state"], end["words"]), ("stopped", "The drawings could not be read"))

    def test_the_only_file_was_deleted(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}])
            bad = await self.file(db, pid, "AR.pdf")
            next(j for j in db["plan_index_jobs"].docs if j["_id"] == bad).update(status="failed", finished_at=_utc())
            await self.ticks(3)
            return await self.bar(c, pid)
        end = self.drive(db, go)
        self.assertEqual((end["state"], end["words"]), ("stopped", "Nothing to read"))

    def test_a_page_in_work_has_not_failed(self):
        rec = {"_id": "f", "name": "AR.pdf"}
        busy = {"status": "running", "resume": True, "pages_total": 9}
        self.assertEqual(drawing_files.read_state(rec, busy, 6, unopened=3, failed=0)["missing"], 0)
        self.assertEqual(drawing_files.read_state(rec, busy, 6, unopened=3, failed=1)["missing"], 1)
        self.assertEqual(drawing_files.read_state(rec, busy, 6, unopened=3)["missing"], 3)
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(_c):
            fid = str(ObjectId())
            _row(db, pid, fid, "AR.pdf")
            states = [{"page_complete": True, "index_state": "read"}, {"page_complete": False, "index_state": "read"},
                      {"page_complete": False, "index_state": server.INDEX_FAILED}, {"page_complete": False}]
            db["document_page_index"].docs += [{"_id": f"p{i}", "project_id": pid, "file_id": fid, "page_number": i, **s}
                                               for i, s in enumerate(states, 1)]
            db["plan_index_jobs"].docs.append({"_id": fid, "project_id": pid, "status": "running", "resume": True})
            return [s["missing"] for f, s in await server._drawing_states(pid) if f["name"] == "AR.pdf"]
        self.assertEqual(self.drive(db, go), [2], "one is being read; one failed, and one is of before the states were kept")


class AFileBetweenSavedAndQueued(_One):

    def test_it_is_waited_for_and_then_read(self):
        db, pids = _world()
        pid = pids["co-a"][0]

        async def go(c):
            await self.say(c, pid, [{"name": "AR.pdf", "size": 5 * MB}], read_after=True)
            fid = str(ObjectId())
            row = _row(db, pid, fid, "AR.pdf", to_index={"at": _utc(), "source": "upload"})
            await server._set_run_arrived(pid, "AR.pdf")        # it is being weighed: no job yet
            self.usable = "None of the drawings could be read yet."       # and so there is no page yet
            await H.tick()
            mid = await self.bar(c, pid)
            self.assertEqual(self.passes.started, [])
            self.usable = None
            row.pop("to_index")
            db["plan_index_jobs"].docs.append({"_id": fid, "project_id": pid, "company_id": "co-a", "file_name": "AR.pdf",
                                               "status": "done", "enqueued_at": _utc(), "finished_at": _utc(),
                                               "pages_done": 3, "pages_total": 3})
            await self.ticks(3)
            return mid, len(self.passes.started)
        mid, started = self.drive(db, go)
        self.assertEqual((mid["state"], started), ("working", 1), mid["words"])


class TheLongStepsHaveACount(unittest.TestCase):

    def test_drawings_opened_are_counted_and_nothing_is_changed(self):
        now = [0.0]
        p = PassProgress("p", clock=lambda: now[0])
        opened = []

        def real(page):
            opened.append(page["page_id"])
            return page["page_id"] * 2
        p.server_stage("model3d")
        first, second = p.looked(real, "floor plans lined up"), p.looked(real, "floor plans checked for doors")
        self.assertEqual([first({"page_id": n}) for n in (1, 2, 2, 3)], [2, 4, 4, 6])
        self.assertEqual(second({"page_id": 1}), 2)
        self.assertEqual(opened, [1, 2, 2, 3, 1], "opened as often as before, in the same order")
        sub = p._estimate_state()["sub"]
        self.assertEqual((sub["done"], sub["total"], sub["what"], sub["of_what"]), (4, 0, "floor plans checked for doors", 1))
        with self.assertRaises(KeyError):
            p.looked(lambda page: {}["x"])({"page_id": 9})
        p.server_stage("structure")
        p.substep("structure")(3, 40)
        p.looked(real)({"page_id": 1})
        self.assertEqual(p._estimate_state()["sub"]["total"], 40, "a loop's own count is not written over")

    def test_the_bar_moves_with_them(self):
        w = W.World(7, restart=False, added=False)
        _s, a, b, _i = next(s for s in w.steps if s[0] == "model3d")
        seen = [plan_eta.estimate(W.situation(w, a + (b - a) * x)["facts"])["pieces"] for x in (.05, .5, .9)]
        done = [next(p.done for p in ps if p.key == "model3d") for ps in seen]
        self.assertLess(done[0], done[1])
        self.assertLess(done[1], done[2])

    def test_the_words_say_what_is_counted_and_of_what(self):
        w = W.World(7, restart=False, added=False)
        said = {}
        for step, a, b, _i in w.steps:
            said[step] = R._now_words(W.situation(w, (a + b) / 2), {})[2]
        self.assertRegex(said["structure"], r"^\d+ of \d+ structural drawings read$")
        for step in ("clash", "sleeves"):
            self.assertRegex(said[step], r"^\d+ drawings? looked at$")
        self.assertRegex(said["model3d"], r"^\d+ floor plans (lined up|checked for doors)$")
        self.assertRegex(said["openings"], r"^Counting doors and windows: \d+ of \d+ sheets?$")
        self.assertNotIn("done", said["openings"])

    def test_a_step_in_a_process_of_its_own_tells_what_it_opens(self):
        """the comparison and the sleeve drawing are minutes in another process: the bar stood still, and a reading that
        works looked like one that hangs"""
        import asyncio
        import tempfile
        from concurrent.futures import ThreadPoolExecutor
        from lib import plan_clash_run
        p = PassProgress("p")
        p.server_stage("sleeves")
        with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(1) as other, patch.object(plan_clash_run, "LOOK_S", .02):
            def work():
                tell = plan_clash_run.tells(folder)
                for n in (1, 2, 2, 3):
                    tell({"page_id": n})
                    time.sleep(.05)
                return "drawn"

            async def go():
                counts, held = [], p.saw()
                got = await plan_clash_run.followed(asyncio.get_running_loop().run_in_executor(other, work), 20, folder,
                                                    lambda page: (held(page), counts.append(p._estimate_state()["sub"]["done"])))
                with self.assertRaises(asyncio.TimeoutError):
                    await plan_clash_run.followed(asyncio.get_running_loop().run_in_executor(other, work), .01, folder)
                return got, counts
            got, counts = asyncio.run(go())
        self.assertEqual((got, counts), ("drawn", [1, 2, 2, 3]))
        self.assertLess(p.still_for(), 5)

    def test_the_stand_in_runs_tell_what_the_real_pass_tells(self):
        src = Path(server.__file__).read_text(encoding="utf-8")
        body = src[src.index("async def _plan_glyph_pass("):]
        body = body[:body.index("\nasync def ", 10)]
        for stage in W.TICKS:
            self.assertIn(f'progress.substep("{stage}")', body)
        for what in W.LOOKS["model3d"]:
            self.assertIn(f'shown("{what}")', body)
        self.assertGreaterEqual(body.count("shown()"), 9)
        for step in ("_clash_run.run(", "_slv.make("):
            self.assertRegex(body, re.escape(step) + r"[^\n]*, saw=saw\)")
        for stage in ("set_health", "stacks", "plumbing", "structure", "model3d", "clash", "sleeves", "writing"):
            self.assertIn(f'progress.server_stage("{stage}")', body)


class AnOldRunHasItsClashInTheModelStep(unittest.TestCase):

    def test_it_is_counted_once(self):
        units = {"model3d": 20, "clash": 43, "structure": 27, "stacks": 16}
        old = {"stage_seconds": {"model3d": 500.0}, "stage_units": {k: v for k, v in units.items() if k != "clash"}}
        got = [plan_eta.expected(s, units[s], [old, old], [])[0] for s in ("model3d", "clash")]
        # (both steps have other code since, so their time is the table's and not that run's: the comparison is not in it twice)
        table = [plan_eta.expected(s, units[s], [], [])[0] for s in ("model3d", "clash")]
        self.assertEqual(got, table)
        self.assertLess(sum(got), 500.0)
        new = {"stage_seconds": {"model3d": 100.0, "clash": 400.0}, "stage_units": units, "stage_revs": plan_eta.revs(["model3d", "clash"])}
        self.assertAlmostEqual(plan_eta.expected("model3d", 20, [new, new], [])[0], 100.0, delta=12)


if __name__ == "__main__":
    unittest.main()
