"""The waits of a reading day, and what is said meanwhile (2026-12-25): whole days on a clock of their own (day_clock).

One wait of one page held the page, its file and the only index worker, so one refusal stopped every company, a file
that was deleted went on being paid for, and each restart in an outage used a try. Every class here fails on 53512933.
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
import plan_run_harness as H
from plan_run_harness import server

from lib import page_clock

MIN = 60.0
OK = (200, {}, 30)


def outage(a, b, code=429, head=None):
    return lambda page, n, now: (code, head or {}, 1) if a < now < b else OK


class OneRefusalStopsNobody(unittest.TestCase):

    def test_while_others_are_answered_nobody_waits_the_hour_one_page_was_told(self):
        said = []

        def answer(page, n, now):
            if page.endswith("AR.pdf/1|5") and not n:
                return 429, {"retry-after": "3600"}, 1
            return OK

        async def day(d):
            a, b = await d.company("co-a"), await d.company("co-b")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 12), ("ST.pdf", 6)])
            await asyncio.sleep(5 * MIN)
            await d.send("co-b", b, [("MH.pdf", 6)])
            await d.over("co-b", b)
            said.extend([d.ended("AR.pdf") / MIN, d.ended("ST.pdf") / MIN, d.ended("MH.pdf") / MIN])
            self.assertEqual(set(d.paid.values()), {1}, "nothing is asked for twice")
            self.assertEqual(len(d.paid), 24)
        day_clock.run(day, answer)
        self.assertLess(said[0], 5)
        self.assertLess(said[1], 6)
        self.assertLess(said[2], 9, "the other company, sent at minute 5")

    def test_a_sheet_the_service_never_reads_holds_nobody(self):
        async def day(d):
            a, b = await d.company("co-a"), await d.company("co-b")
            d.start()
            await d.send("co-a", a, [("BAD.pdf", 1)])
            await asyncio.sleep(MIN)
            await d.send("co-b", b, [("MH.pdf", 6)])
            await d.over("co-b", b)
            self.assertLess(d.ended("MH.pdf"), 4 * MIN)
            view = await d.over("co-a", a)
            self.assertTrue(view["gaps"])
            self.assertIn("BAD.pdf could not be read", view["detail"])
            self.assertLess(d.now, 40 * MIN)
        day_clock.run(day, lambda page, n, now: (500, {}, 1) if "BAD.pdf" in page else OK)

    def test_one_sheet_that_is_always_refused_ends_in_time(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6), ("ST.pdf", 40)])
            view = await d.over("co-a", a)
            self.assertIn("1 page of AR.pdf could not be read", view["detail"])
            self.assertLess(d.now, 4 * 3600)
        day_clock.run(day, lambda page, n, now: (429, {}, 1) if page.endswith("AR.pdf/1|2") else OK)

    def test_a_file_that_needs_nothing_of_the_service_is_there_at_once(self):
        same = b"%PDF-one and the same drawing"

        async def day(d):
            b = await d.company("co-b")
            d.start()
            await d.send("co-b", b, [("AR.pdf", 6, same)], read_after=False)
            await asyncio.sleep(10 * MIN)
            a = await d.company("co-a")
            await d.send("co-a", a, [("ST.pdf", 6)])            # it meets the outage, and waits
            await asyncio.sleep(5 * MIN)
            paid = len(d.posts)
            await d.send("co-b", b, [("AR again.pdf", 6, same)], tag="2", read_after=False)
            await asyncio.sleep(3 * MIN)
            self.assertEqual(d.job("AR again.pdf")["status"], "done")
            self.assertFalse([p for t, p, _c in d.posts[paid:] if "same drawing" in p])
        day_clock.run(day, outage(5 * MIN, 3 * 3600))


class AnOutageEndsForEveryone(unittest.TestCase):

    def test_a_set_sent_late_in_it_is_read(self):
        async def day(d):
            a, b = await d.company("co-a"), await d.company("co-b")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 12)])
            await asyncio.sleep(55 * MIN)
            await d.send("co-b", b, [("MH.pdf", 6), ("PL.pdf", 6)])
            self.assertEqual((await d.over("co-b", b))["words"], "Your drawings are ready")
            self.assertEqual((await d.over("co-a", a))["words"], "Your drawings are ready")
            self.assertEqual(sorted(d.paid.values()), [1] * 24)
        day_clock.run(day, outage(60, 100 * MIN))

    def test_restarts_in_it_lose_no_file_and_no_try(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6), ("ST.pdf", 3)])
            for _ in range(4):
                await asyncio.sleep(8 * MIN)
                self.assertLessEqual({r["n"] for r in d.db["plan_page_tries"].docs}, {0})
                await d.killed()
            view = await d.over("co-a", a)
            self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
            self.assertEqual(sorted(d.paid.values()), [1] * 9)
        day_clock.run(day, outage(-1, 50 * MIN))

    def test_a_server_told_to_stop_hands_the_file_back(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6)])
            await asyncio.sleep(5 * MIN)
            worker = d.tasks[0]
            with patch.object(server, "_RUN_LOOP_TASK", d.tasks[1]):
                await server._run_shutdown()
            self.assertTrue(worker.done(), "nothing is written after the database is closed")
            job = d.job("AR.pdf")
            self.assertEqual((job["status"], job["attempts"], job["worker"]), ("queued", 0, None))
            d.start()
            await d.over("co-a", a)
            self.assertEqual(sorted(d.paid.values()), [1] * 6)
        day_clock.run(day, outage(-1, 10 * MIN))


class APageOfAFileThatIsGoneIsNeverSent(unittest.TestCase):

    def _deleted(self, answer, after):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, [("AR.pdf", 24), ("MH.pdf", 6)])
            await asyncio.sleep(after)
            r = await d.ask("co-a", "DELETE", f"/api/projects/{a}/files/{ids[0]}")
            self.assertEqual(r.status_code, 200)
            then = d.now
            view = await d.over("co-a", a)
            self.assertFalse([p for t, p, _c in d.posts if t > then and "AR.pdf" in p], "not one call after the tap")
            self.assertFalse([r for r in d.db.document_page_index.docs if r["file_id"] == ids[0]], "and no row left of it")
            self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
            self.assertFalse(any("restart" in n["words"] for n in view["notes"]))
            return d.ended("MH.pdf") - then
        return day_clock.run(day, answer)

    def test_deleted_while_it_is_read(self):
        self.assertLess(self._deleted(None, 100), 4 * MIN)

    def test_deleted_in_the_moment_its_turn_begins(self):
        self._deleted(None, 15)

    def test_deleted_while_it_waits_for_the_service(self):
        self._deleted(outage(60, 30 * MIN), 10 * MIN)

    def test_the_bar_does_not_go_on_counting_its_sheets_and_the_last_word_says_what_happened(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, [("AR.pdf", 24)])
            await asyncio.sleep(100)
            await d.ask("co-a", "DELETE", f"/api/projects/{a}/files/{ids[0]}")
            view = await d.over("co-a", a)
            self.assertEqual((view["words"], view["detail"]),
                             ("Nothing to read", "AR.pdf was deleted, and there is no other drawing on this job."))
            self.assertFalse(d.readings)
        day_clock.run(day)

    def test_a_replaced_file_is_read_from_the_new_one_only(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, [("AR.pdf", 24)])
            await asyncio.sleep(100)
            new = b"%PDF-the new version"
            d.pages[new] = 4
            d.r2.objects["new/key.pdf"] = new
            for r in d.db["project_files"].docs:
                if str(r["_id"]) == ids[0]:
                    r.update(r2_key="new/key.pdf")
            then = d.now
            view = await d.over("co-a", a)
            self.assertFalse([p for t, p, _c in d.posts if t > then and "AR.pdf" in p])
            self.assertEqual(sum("new version" in p for p in d.paid), 4)
            self.assertEqual(view["state"], "done")
        day_clock.run(day)

    def test_a_page_that_stepped_back_pays_for_nothing_twice(self):
        """Two calls a page: the first answered, the second refused until its file gave way and came back."""
        real = day_clock._extract

        async def two(*, image_b64, vlm_call, **kw):
            got = await real(image_b64=image_b64, vlm_call=vlm_call, **kw)
            try:
                await vlm_call(image_b64, "read the schedule", 16)
            except Exception as e:
                got["flags"]["title_block"] = [day_clock.plan_extract._call_failed_flag(e)]
            return got

        async def day(d):
            with patch.object(day_clock.plan_extract, "extract_page", two):
                a, b = await d.company("co-a"), await d.company("co-b")
                d.start()
                await d.send("co-a", a, [("AR.pdf", 3)])
                await asyncio.sleep(3 * MIN)
                await d.send("co-b", b, [("MH.pdf", 3)])
                view = await d.over("co-a", a)
                self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
                await d.over("co-b", b)
            self.assertEqual({p: n for p, n in d.paid.items() if "AR.pdf" in p and n != 2}, {})
            self.assertGreater(d.job("AR.pdf")["turn_yields"], 0, "it did give way")
            for coll, field, n in (("vision_calls", "calls", 6), ("plan_page_usage", "pages", 3)):
                self.assertEqual([r[field] for r in d.db[coll].docs], [n, n], "a call and a page are counted once")
        day_clock.run(day, lambda page, n, now: (429, {}, 1) if 40 < now < 40 * MIN else OK)


class WhatTheBarSaysMeanwhile(unittest.TestCase):

    def test_the_time_the_service_named_is_in_it(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 12)])
            await asyncio.sleep(5 * MIN)
            for _ in range(6):
                view = await d.bar("co-a", a)
                self.assertIn("busy", view["detail"])
                self.assertGreater(d.left(view)[1], 50 * MIN - d.now, "it is away until minute 51")
                self.assertGreater(d.left(view)[0], 50 * MIN - d.now)
                self.assertIn("asked us to come back in about", view["detail"])
                await asyncio.sleep(5 * MIN)
            await d.over("co-a", a)
        day_clock.run(day, lambda page, n, now: (429, {"retry-after": str(int(51 * MIN - now))}, 1) if 60 < now < 51 * MIN else OK)

    def test_a_set_behind_another_is_told_too(self):
        async def day(d):
            a, b = await d.company("co-a"), await d.company("co-b")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 12)])
            await asyncio.sleep(5 * MIN)
            await d.send("co-b", b, [("MH.pdf", 6)])
            for _ in range(5):
                await asyncio.sleep(5 * MIN)
                view = await d.bar("co-b", b)
                self.assertIn("busy", view["detail"])
                self.assertIn("We cannot say yet when it will be ready.", view["detail"])
                self.assertEqual((d.left(view), view["no_end"], view["words"]), (None, True, "Waiting for the reading service"))
            await d.over("co-b", b)
        day_clock.run(day, outage(60, 45 * MIN))

    def test_the_longer_the_reading_before_us_lasts_the_longer_it_may_last(self):
        """It hangs; the server stops it after 90 minutes without a step."""
        async def day(d):
            real, first = d._reading, []

            async def hangs(pid, actor=None, progress=None):
                first.append(pid)
                if len(first) == 1:
                    await asyncio.sleep(10 ** 7)
                return await real(pid, actor, progress)
            with patch.object(server, "_plan_glyph_pass", hangs):
                a, b = await d.company("co-a"), await d.company("co-b")
                d.start()
                await d.send("co-a", a, [("AR.pdf", 3)])
                await asyncio.sleep(2 * MIN)
                await d.send("co-b", b, [("MH.pdf", 3)])
                for _ in range(8):
                    await asyncio.sleep(10 * MIN)
                    for co, pid in (("co-a", a), ("co-b", b)):
                        low, high = d.left(await d.bar(co, pid))
                        self.assertGreater(high, 4.5 * MIN, "never moments")
                        if d.now > 40 * MIN:
                            self.assertGreater(high, 15 * MIN)
        day_clock.run(day)

    def test_the_whole_set_is_in_the_time_when_one_drawing_is_added(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 60), ("ST.pdf", 30), ("PL.pdf", 30)], read_after=False)
            await d.over("co-a", a)
            await asyncio.sleep(3600)
            await d.send("co-a", a, [("MH.pdf", 6)])
            await asyncio.sleep(15)
            mids = []
            while not d.readings:
                view = await d.bar("co-a", a)
                self.assertEqual(view["state"], "working")
                mids.append(sum(d.left(view)) / 2)
                await asyncio.sleep(20)
            mids.append(sum(d.left(await d.bar("co-a", a))) / 2)
            self.assertGreater(min(mids), 0.75 * max(mids), "it does not jump when the reading begins")
            self.assertGreater(mids[0], 15 * MIN)
            # ...and the bar counts only what is new
            self.assertIn("of 6 sheets", " ".join([(await d.bar("co-a", a))["detail"], view["detail"]]) or "of 6 sheets")
        day_clock.run(day)

    def test_the_same_drawing_twice_is_not_new_sheets(self):
        ar = b"%PDF-" + b"the architect's drawings " * 1000

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 12, ar), ("PL.pdf", 6), ("AR (1).pdf", 12, ar)])
            seen = set()
            while (view := await d.bar("co-a", a))["state"] == "working":
                seen |= {w for w in (view["detail"].split(" of ")[1:2]) if "sheet" in w}
                await asyncio.sleep(15)
            self.assertEqual(len(d.paid), 18)
            self.assertIn("18", {w.split()[0] for w in seen})
            self.assertNotIn("30", {w.split()[0] for w in seen})
        day_clock.run(day)

    def test_a_file_that_did_not_arrive_has_no_time_until_a_person_does_something(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 60), ("PL.pdf", 6)], arrive=("AR.pdf",))
            await asyncio.sleep(5 * MIN)
            view = await d.bar("co-a", a)
            self.assertEqual(view["state"], "working", "the sheets that are here are read")
            self.assertEqual((view["ready_from"], view["ready_to"], view["promise"] if "promise" in view else None), (None, None, None))
            self.assertTrue(view["needs_you"].startswith("PL.pdf did not arrive."), view["needs_you"])
            parts = {p["key"]: p for p in view["parts"]}
            self.assertTrue(parts["sheets"]["ready_from"])
            self.assertTrue(parts["results"]["waits"] and not parts["results"]["ready_from"])
            waits = await d.over("co-a", a)
            self.assertEqual((waits["state"], waits["needs_you"]), ("waiting", ""))
            await d.send("co-a", a, [("PL.pdf", 6)], tag="2")
            await asyncio.sleep(15)
            view = await d.bar("co-a", a)
            self.assertEqual((view["state"], view["needs_you"]), ("working", ""))
            self.assertTrue(view["ready_from"])
            self.assertEqual((await d.over("co-a", a))["words"], "Your drawings are ready")
        day_clock.run(day)

    def test_sheets_that_are_read_with_no_bar_get_one(self):
        """The version before this one took the file: there is no run."""
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 60)], read_after=False)
            await asyncio.sleep(100)
            d.db["plan_set_runs"].docs.clear()
            await asyncio.sleep(3 * MIN)
            view = await d.bar("co-a", a)
            self.assertEqual((view["state"], view["words"]), ("working", "Reading every sheet"))
            self.assertEqual((await d.over("co-a", a))["words"], "Every sheet is read")
        day_clock.run(day)

    def test_a_file_that_was_never_read_has_no_version_before(self):
        async def words(**state):
            f = {"_id": "f1", "name": "AR.pdf"}
            sit = {"unread": [], "file_ids": ["f1"], "upload": {"missing": []}}
            with patch.object(server, "_drawing_states", lambda pid: asyncio.sleep(0, [(f, {"state": "failed", "in_numbers": True, "pages": 3, **state})])):
                return await server._set_run_gaps("p", sit)
        short, whole = asyncio.run(words(missing=9))
        self.assertNotIn("the one before", whole)
        self.assertNotIn("the new", short)
        self.assertIn("9 pages of AR.pdf could not be read", whole)
        self.assertIn("AR.pdf could not be read in full", asyncio.run(words(missing=0))[1], "never told as all there")
        self.assertIn("so the one before is used", asyncio.run(words(earlier=True))[1])


class ADrawingThatWouldNotOpen(unittest.TestCase):

    def test_the_reading_can_be_asked_for(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6), ("BROKEN.pdf", 0)], read_after=False)
            await d.over("co-a", a)
            r = await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            self.assertEqual(r.status_code, 200, r.text)
            broken = next(f for f in d.db["project_files"].docs if f["name"] == "BROKEN.pdf")
            self.assertEqual(await server._half_replaced(broken), [])
        day_clock.run(day)


class HowAwayIsKept(unittest.TestCase):

    def test_an_answer_ends_the_pause_of_everybody(self):
        async def go():
            now, call = [0.0], page_clock.Refused()

            async def sleep(s):
                now[0] += s
                if now[0] >= 20:
                    away.answered()
            away = page_clock.Away(clock=lambda: now[0], sleep=sleep, rand=lambda: .5)
            self.assertTrue(away.refused(call, 3600))
            self.assertTrue(away.said()["told"])
            self.assertLessEqual(await away.wait(call), 30)
            self.assertIsNone(away.said())
        asyncio.run(go())

    def test_each_call_has_its_own_time_from_its_own_first_refusal(self):
        now = [0.0]
        away = page_clock.Away(clock=lambda: now[0], rand=lambda: .5)
        first = page_clock.Refused()
        while now[0] < away.GIVE_UP_S - 100:
            self.assertTrue(away.refused(first))
            now[0] += 60
        late = page_clock.Refused()
        now[0] += 60
        self.assertTrue(away.refused(late))
        now[0] += 60
        self.assertFalse(away.refused(first))
        self.assertTrue(away.refused(late), "asked for the first time a moment ago")


if __name__ == "__main__":
    unittest.main()
