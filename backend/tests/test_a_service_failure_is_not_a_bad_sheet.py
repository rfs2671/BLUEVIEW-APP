"""A sheet the reading service did not answer is not a bad sheet (2026-12-26). Whole days on day_clock.

  who is to blame     a page only with proof; in any other case the service, and nobody is told to check a drawing
  what comes after    the sheets are asked for again by themselves, and on the next "Read the drawings", paid for once
  how long it waits   one limit for the whole job, whatever the number of files, and then the work goes on

Every class fails on 82c21d75."""
from __future__ import annotations

import asyncio
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
from plan_run_harness import server

from lib import drawing_files, page_clock

MIN = 60.0
OK = (200, {}, 30)
FILES = [("AR.pdf", 9), ("ST.pdf", 6), ("PL.pdf", 5)]
SAME = b"%PDF-same|" + bytes(30000)
#: what nobody is told when it is our service
THEIRS = ("Check", "in the PDF", "Delete it", "new copy", "could not be read")


class Away:
    """The service is there until `left` sheets of `of` are unanswered, then away for `minutes` (None: for good)."""

    def __init__(self, of, left, minutes, code=500):
        self.of, self.left, self.minutes, self.code = of, left, minutes, code
        self.read, self.since = set(), None

    def __call__(self, page, n, now):
        if self.since is None and self.of - len(self.read) <= self.left and page not in self.read:
            self.since = now
        if self.since is not None and page not in self.read and (self.minutes is None or now < self.since + self.minutes * MIN):
            return self.code, {}, 1
        self.read.add(page)
        return OK


class _Days(unittest.TestCase):

    def day(self, answer, files=FILES, then=None, most=12 * 3600):
        """(the day, the bar's last word, the files' states, all that was on the bar)"""
        said = []

        async def go(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, list(files))
            end = d.now + most
            while d.now < end:
                await asyncio.sleep(30)
                view = await d.bar("co-a", a)
                said.append(view)
                if view["state"] != "working":
                    break
            else:
                self.fail(f"not over: {view['detail']}")
            over = d.now
            states = await self.states(d, a)
            if then:
                view = await then(d, a, view) or view
            return d, view, states, said, over
        return day_clock.run(go, answer)

    async def states(self, d, a):
        got = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()
        return {f["name"]: f for f in got["files"]}

    def ours(self, view, states):
        """Nothing that is said puts it on the drawings."""
        words = " ".join([view["words"], view["detail"], *(f"{s['label']} {s['next_step']}" for s in states.values())])
        for w in THEIRS:
            self.assertNotIn(w, words)

    async def whole(self, d, a, most=8 * 3600):
        end = d.now + most
        while d.now < end:
            await asyncio.sleep(60)
            view = await d.bar("co-a", a)
            if view["state"] == "done" and not view["gaps"]:
                return view
        self.fail(f"not whole: {view['detail']}")

    def paid_once(self, d, n=20):
        self.assertEqual((len(d.paid), max(d.paid.values())), (n, 1))


class WhoIsToBlame(_Days):

    def test_the_last_sheets_met_by_an_outage(self):
        self.met_by((500, 3, 30), (500, 1, 30), (502, 3, 25))

    def test_the_last_sheets_met_by_silence(self):
        self.met_by((503, 2, 40), ("connect", 1, 45), ("timeout", 2, 10))

    def met_by(self, *cases):
        for code, left, minutes in cases:
            with self.subTest(code=code, left=left):
                d, view, _states, _said, _over = self.day(Away(20, left, minutes, code))
                self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
                self.paid_once(d)

    def test_no_key_and_no_money_is_a_pause_of_ours(self):
        for code in (401, 402, 403):
            with self.subTest(code=code):
                d, view, _states, said, over = self.day(lambda p, n, now, c=code: (c, {}, 1) if 60 < now < 11 * MIN else OK)
                self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
                self.paid_once(d)
                self.assertLess(over, 30 * MIN)
                paused = [v for v in said if v["words"] == "Reading is paused"]
                self.assertTrue(paused)
                self.assertIn("paused on our side", paused[-1]["detail"])
                self.assertIn("nothing has to be sent again", paused[-1]["detail"])
                self.assertLess(sum(1 for _t, _p, c in d.posts if c == code), 20, "it is asked seldom")
                alerts = [a for a in d.db["plan_alerts"].docs if a["step"] == "reading_service_refused"]
                self.assertEqual(len(alerts), 1, "the operator is told, once")

    def test_silence_costs_no_sheet(self):
        d, view, _states, _said, _over = self.day(lambda p, n, now: ("timeout", {}, 0) if 60 < now < 11 * MIN else OK)
        self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))
        self.paid_once(d)

    def test_a_page_that_is_refused_while_the_others_are_read(self):
        for code in (500, 429, 400):
            with self.subTest(code=code):
                _d, view, states, _said, over = self.day(lambda p, n, now, c=code: (c, {}, 1) if p.endswith("AR.pdf/1|3") else OK)
                self.assertIn("1 page of AR.pdf could not be read", view["detail"])
                self.assertEqual(states["AR.pdf"]["missing"], 1)
                self.assertLess(over, 100 * MIN)

    def test_the_rule(self):
        now = [0.0]
        away = page_clock.Away(clock=lambda: now[0], rand=lambda: .5)
        page = page_clock.Refused("a:1:h")

        def answered(after_refusal=False):
            c = page_clock.Refused()
            now[0] += 1
            away.sent(c)
            if after_refusal:
                away.refused(c)
            now[0] += 5
            away.answered(c)
        before = page_clock.Refused()
        away.sent(before)
        now[0] += 1
        away.refused(page)
        now[0] += 5
        away.answered(before)
        away.refused(page)
        self.assertEqual(page.in_all, 0, "sent before the refusal: it says nothing")
        for _ in range(away.PROOF):
            self.assertFalse(away.proven(page))
            answered()
            away.refused(page)
        self.assertTrue(away.proven(page))
        for _ in range(5):                      # but it turns the others away too, now and then
            answered(after_refusal=True)
        self.assertFalse(away.proven(page))


class NothingIsLost(_Days):

    def test_a_long_outage_ends_without_the_sheets_and_they_come_by_themselves(self):
        for code in (429, 500, "connect", 402):
            with self.subTest(code=code):
                async def then(d, a, view):
                    self.assertEqual(view["words"], "Ready, but 3 sheets wait for the reading service")
                    self.assertIn("3 sheets of PL.pdf are not read yet", view["detail"])
                    self.ours(view, await self.states(d, a))
                    asleep = [await d.bar("co-a", a) for _ in range(20) if not await asyncio.sleep(MIN)]
                    self.assertEqual({v["words"] for v in asleep}, {view["words"]}, "to look whether it is back opens no bar")
                    return await self.whole(d, a)
                d, view, _states, _said, over = self.day(Away(20, 3, 180, code), then=then)
                self.assertLess(over, 90 * MIN)
                self.assertEqual(view["words"], "Your drawings are ready")
                self.paid_once(d)
                self.assertEqual(d.readings[-1][2], 20, "the plans are read once more, with them")

    def test_a_service_that_says_nothing_is_asked_seldom(self):
        """An ask that gets no answer at all may be billed: some in the first hour, then further and further apart."""
        asked = []

        def answer(p, n, now):
            if away(p, n, now) is OK:
                return OK
            asked.append(now)
            return ("timeout", {}, 180)
        away = Away(20, 1, None)

        async def then(d, a, view):
            self.assertEqual(view["words"], "Ready, but 1 sheet waits for the reading service")
            hour = len(asked)
            await asyncio.sleep(48 * 60 * MIN)
            self.assertLessEqual(hour, 8)
            self.assertGreater(len(asked), hour, "it is asked for by itself all the same")
            self.assertLessEqual(len(asked), 18)
            self.assertGreater(asked[-1] - asked[-2], 6 * 60 * MIN)
            return view
        self.day(answer, then=then)

    def test_asked_again_with_the_button(self):
        async def then(d, a, view):
            r = (await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")).json()
            self.assertTrue(r["started"])
            again = await d.over("co-a", a, step=30)            # still away: the plans are read without them, soon
            self.assertIn("wait for the reading service", again["words"])
            self.assertLess(d.now - pressed[0], 15 * MIN)
            back.append(d.now)
            await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            return await d.over("co-a", a, step=30)
        back, pressed = [], []
        answer = Away(20, 3, None, 500)

        async def pressing(d, a, view):
            pressed.append(d.now)
            return await then(d, a, view)
        d, view, _states, _said, _over = self.day(lambda p, n, now: OK if back else answer(p, n, now), then=pressing)
        self.assertEqual(view["words"], "Your drawings are ready")
        self.paid_once(d)

    def test_both_copies_of_a_drawing(self):
        files = [("AR.pdf", 9, SAME), ("AR (1).pdf", 9, SAME), ("ST.pdf", 11)]
        d, view, _states, _said, _over = self.day(Away(20, 3, 180), files, then=lambda d, a, v: self.whole(d, a))
        self.assertEqual(view["words"], "Your drawings are ready")
        self.paid_once(d)

    def test_only_the_sheets_that_wait_are_asked_for_again(self):
        outage = Away(20, 3, 180)
        bad = "AR.pdf/1|3"
        d, _view, _states, _said, _over = self.day(
            lambda p, n, now: (400, {}, 1) if p.endswith(bad) else outage(p, n, now), then=lambda d, a, v: asyncio.sleep(4 * 3600))
        self.assertEqual(sum(1 for _t, p, _c in d.posts if p.endswith(bad)), 1, "a page that is wrong is not")
        self.assertEqual((sum(d.paid.values()), max(d.paid.values())), (19, 1))

    def test_a_restart_while_they_wait(self):
        async def then(d, a, view):
            await d.killed()
            return await self.whole(d, a)
        d, view, _states, _said, _over = self.day(Away(20, 3, 150), then=then)
        self.assertEqual(view["words"], "Your drawings are ready")
        self.paid_once(d)


class OneLimitForTheJob(_Days):

    def test_a_file_that_never_gets_an_answer(self):
        cases = {"alone": [("AR.pdf", 12), ("ST.pdf", 5)], "with its copy": [("AR.pdf", 12, SAME), ("AR (1).pdf", 12, SAME), ("ST.pdf", 5)]}
        for name, files in cases.items():
            with self.subTest(name):
                _d, view, states, _said, over = self.day(lambda p, n, now: OK if "ST.pdf" in p else (500, {}, 1), files)
                self.assertLess(over, 90 * MIN)
                self.assertEqual(states["ST.pdf"]["state"], "read")
                for name in [f[0] for f in files if f[0] != "ST.pdf"]:
                    self.assertIn(name, view["detail"])
                    self.assertEqual(states[name]["service"] + states[name]["missing"], 12, "each sheet is told of once")
                self.assertIn("Nothing has to be sent again", view["detail"])

    def test_many_files(self):
        """Six drawings of which the service never reads a sheet: they wait side by side, not one after the other."""
        files = [("AR.pdf", 30)] + [(f"M{i}.pdf", 4) for i in range(6)]
        _d, view, _states, _said, over = self.day(lambda p, n, now: OK if "AR.pdf" in p else (500, {}, 1), files)
        self.assertLess(over, 100 * MIN)
        self.assertIn("24 sheets wait for the reading service", view["words"])

    def test_the_other_company_does_not_wait_and_is_told_nothing(self):
        async def go(d):
            a, b = await d.company("co-a"), await d.company("co-b")
            d.start()
            await d.send("co-a", a, [("BAD.pdf", 12)])
            await asyncio.sleep(10 * MIN)
            await d.send("co-b", b, [("MH.pdf", 6)])
            sent, view = d.now, await d.over("co-b", b, step=10)
            self.assertEqual(view["words"], "Your drawings are ready")
            self.assertLess(d.now - sent, 12 * MIN)
        day_clock.run(go, lambda p, n, now: (500, {}, 1) if "BAD.pdf" in p else OK)

    def test_little_is_read_and_there_is_nothing_to_go_on_with(self):
        """The service goes away early in a big set: the plans are not read from a few sheets after an hour."""
        d, view, _states, _said, _over = self.day(Away(60, 52, 150), [("AR.pdf", 30), ("ST.pdf", 20), ("PL.pdf", 10)])
        self.assertEqual(view["words"], "Your drawings are ready")
        self.assertEqual(len(d.readings), 1)
        self.paid_once(d, 60)


class TheWords(unittest.TestCase):

    def test_of_a_file(self):
        rec = {"_id": "f", "name": "AR.pdf", "r2_key": "k"}
        say = lambda pages, unopened, **job: drawing_files.read_state(rec, {"status": "done", **job}, pages, unopened=unopened, failed=unopened)
        some = say(7, 3, service_pages=3)
        self.assertEqual((some["state"], some["missing"], some["service"]), ("partial", 0, 3))
        self.assertEqual(some["label"], "Read 7 of 10 pages. 3 sheets wait for the reading service.")
        both = say(7, 3, service_pages=1)
        self.assertEqual(both["label"], "Read 7 of 10 pages. 1 sheet waits for the reading service. 2 pages could not be read.")
        none = say(0, 10, service_pages=10, service_paused=True)
        self.assertEqual((none["state"], none["label"]), ("waiting", "10 sheets wait: reading is paused on our side."))
        self.assertEqual(say(7, 3)["label"], "Read 7 of 10 pages. 3 pages could not be read.")
        self.assertIn("reading is paused on our side", drawing_files.nothing_to_read_words([("AR.pdf", none)]))


if __name__ == "__main__":
    unittest.main()
