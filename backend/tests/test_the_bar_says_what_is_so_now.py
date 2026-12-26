"""What the bar says after something went wrong, and before it is over (2026-12-26). Whole days on day_clock, and the
arithmetic alone. Every class fails on 82c21d75.

  a file that came is not missing any more; a locked phone that goes on sending is no lost file
  an outage that is over slows nothing; while it lasts, the hour is said at which the work goes on without the sheets
  a set larger than one day's pages waits for every midnight it needs; a sheet being read is counted once
  the picture questions are in the time before they come"""
from __future__ import annotations

import asyncio
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
from plan_run_harness import server  # noqa: F401 - the app is loaded before the clock is replaced

from lib import page_budget, page_clock, plan_eta
from lib import plan_set_run as R

MIN = 60.0
OK = (200, {}, 30)
NOW = datetime(2026, 12, 26, 17, 2, tzinfo=timezone.utc)       # 12:02 PM in New York


class AFileThatCame(unittest.TestCase):

    def test_the_note_that_it_did_not_arrive_goes(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            files = [("AR.pdf", 20), ("ST.pdf", 10), ("PL.pdf", 4)]
            await d.send("co-a", a, files, arrive=["AR.pdf"])
            await asyncio.sleep(4 * MIN)
            told = lambda v: [n["words"] for n in v["notes"] if "did not arrive" in n["words"]]
            self.assertEqual(told(await d.bar("co-a", a)), ["ST.pdf and PL.pdf did not arrive. Send them again."])
            await d.send("co-a", a, files[1:2], tag="2")
            await asyncio.sleep(30)
            self.assertEqual(told(await d.bar("co-a", a)), ["PL.pdf did not arrive. Send it again."])
            await d.send("co-a", a, files[2:], tag="2")
            await asyncio.sleep(30)
            self.assertEqual(told(await d.bar("co-a", a)), [])
            self.assertEqual(told(await d.over("co-a", a)), [])
        day_clock.run(day)

    def still_out(self, silent, sent, bps, size=30_000_000):
        f = {"id": "up-1", "name": "ST.pdf", "size": size, "sent": sent, "over": False,
             "first": NOW - timedelta(seconds=silent + 20), "at": NOW - timedelta(seconds=silent)}
        return bool(R._still_out({"up-1": f}, {}, {}, {}, [], NOW - timedelta(seconds=silent), NOW, bps)[1])

    def test_a_phone_that_is_silent_while_it_sends(self):
        self.assertFalse(self.still_out(200, 6_000_000, 400_000), "24 MB at 400 KB a second: a minute, and as long again")
        self.assertTrue(self.still_out(300, 6_000_000, 400_000))
        self.assertTrue(self.still_out(160, 0, 400_000), "nothing of it ever came")
        self.assertFalse(self.still_out(850, 1_000_000, 1000))
        self.assertTrue(self.still_out(910, 1_000_000, 1000), "but not for ever")


class AnOutage(unittest.TestCase):

    def day(self, answer, files):
        seen = []

        async def go(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, files)
            while True:
                await asyncio.sleep(20)
                view = await d.bar("co-a", a)
                seen.append((d.now, view, d.left(view)))
                if view["state"] != "working":
                    return d.now
        return day_clock.run(go, answer), seen

    def test_one_that_is_over_slows_nothing(self):
        _end, seen = self.day(lambda p, n, now: (429, {}, 1) if 200 < now < 800 else OK, [("AR.pdf", 60), ("ST.pdf", 20)])
        before = [left for now, _v, left in seen if now < 200 and left][-1]
        after = [(now, v, left) for now, v, left in seen if now > 860 and left]
        self.assertTrue(after)
        for now, v, left in after:
            # (the second file is opened after it and shows 16 sheets more, which the same day without an outage says too)
            self.assertLess(left[1], before[1] * 1.05, f"at {now / MIN:.0f} min, {before} before it: {v['detail']}")
            self.assertNotIn("more slowly", " ".join(n["words"] for n in v["notes"]))

    def test_the_hour_the_work_goes_on_without_them(self):
        end, seen = self.day(lambda p, n, now: (503, {}, 1) if "PL.pdf" in p else OK, [("AR.pdf", 9), ("PL.pdf", 3)])
        words = [v["detail"] for _t, v, _l in seen if "With no answer by" in v["detail"]]
        self.assertTrue(words)
        self.assertRegex(words[-1], r"With no answer by \d+:\d[05] [AP]M( tomorrow)?, we go on without the sheets that wait, and ask for them again later\.")
        self.assertLess(end, 100 * MIN)

    def test_a_sheet_that_gets_no_answer_while_the_others_do(self):
        """It is asked for 20 minutes, and then given up: known, so it is in the time, and the hour is said."""
        end, seen = self.day(lambda p, n, now: (500, {}, 1) if p.endswith("AR.pdf/1|3") else OK, [("AR.pdf", 9), ("ST.pdf", 9)])
        waits = [(now, v, left) for now, v, left in seen if "gives no answer for 1 sheet" in v["detail"]]
        self.assertGreater(len(waits), 10)
        for now, v, left in waits:
            self.assertRegex(v["detail"], r"We keep trying until \d+:\d[05] [AP]M( tomorrow)?, then we go on without it\.")
            self.assertTrue(left, "the app knows its own limit")
            self.assertLess(left[0], end - now + 60)
            self.assertGreater(left[1], end - now - 60)

    def test_the_clock_on_the_wall_in_new_york(self):
        for minutes, said in ((48, "12:50 PM"), (49, "12:55 PM"), (12 * 60, "12:05 AM tomorrow"), (60 * 60, "12:05 AM on Tuesday")):
            self.assertEqual(R._by_clock(NOW + timedelta(minutes=minutes), NOW), said)

    def test_a_drawing_that_is_opened_again_was_opened(self):
        row = {"weight": [[1.0, 1.25]] * 3, "begun_at": 100.0, "step": "open", "opened": {"1": 1.0}, "ever": {"1": True, "2": True, "3": True}}
        got = page_clock.file_facts(row, state="running", size=1e6, now=110.0)
        self.assertEqual((got["step"], got["not_opened"]), ("pages", 0))
        first = page_clock.file_facts({**row, "ever": {}}, state="running", size=1e6, now=110.0)
        self.assertEqual((first["step"], first["not_opened"]), ("open", 2))


class TheDaysPages(unittest.TestCase):

    def test_as_many_midnights_as_it_takes(self):
        at = lambda need, room, limit=10: page_budget.wait_for(need, room, limit, NOW)
        first = page_budget.next_day_start(NOW)
        self.assertIsNone(at(10, 10))
        self.assertIsNone(at(10, None, None))
        self.assertEqual(at(11, 10), first)
        self.assertEqual(at(20, 10), first)
        self.assertEqual(at(21, 10), page_budget.next_day_start(first))
        self.assertEqual(at(45, 5), page_budget.next_day_start(page_budget.next_day_start(page_budget.next_day_start(first))))

    def looks(self, limit, files, minutes):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, files)
            seen = []
            while d.now < minutes * MIN:
                await asyncio.sleep(20)
                view = await d.bar("co-a", a)
                seen.append((view["detail"], d.left(view)))
            return seen, (page_budget.next_day_start(server.datetime.now(timezone.utc)) - server.datetime.now(timezone.utc)).total_seconds()
        with patch.dict("os.environ", {"PLAN_DAILY_PAGE_LIMIT": str(limit)}):
            return day_clock.run(day)

    def test_a_set_of_three_days_says_so_on_the_first(self):
        seen, midnight = self.looks(10, [("AR.pdf", 18), ("ST.pdf", 10)], 8)
        self.assertIn("today's limit", seen[-1][0])
        for _words, left in [seen[4], seen[-1]]:
            self.assertGreater(left[0], midnight + 23 * 3600)
            self.assertLess(left[1], midnight + 26 * 3600)

    def test_a_sheet_that_is_being_read_has_its_place_already(self):
        """18 sheets, 18 a day: the last three are under way, and there is no tomorrow in it."""
        seen, _midnight = self.looks(18, [("AR.pdf", 18)], 4)
        self.assertTrue(any(words.startswith("15 of 18 sheets") for words, _left in seen))
        for words, left in seen:
            self.assertTrue(not left or left[1] < 2 * 3600, (words, left))


class ThePictureQuestions(unittest.TestCase):

    def test_they_are_in_the_time_before_they_come(self):
        base = {"files": [], "reading": {"state": "done", "units": {"all": 12}}, "paces": {}}
        before = plan_eta.estimate({**base, "questions": {"state": "later", "pages": 0, "done": 0}})
        come = plan_eta.estimate({**base, "questions": {"state": "running", "known": True, "pages": 3, "done": 0}})
        self.assertGreaterEqual(before["high_s"], come["mean_s"])
        off = plan_eta.estimate({**base, "questions": {"state": "off"}})
        self.assertLess(off["high_s"], before["high_s"])


if __name__ == "__main__":
    unittest.main()
