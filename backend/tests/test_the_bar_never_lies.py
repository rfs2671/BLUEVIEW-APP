"""What the progress bar of a drawing set says when things go wrong (2026-12-25). Whole days on day_clock: the real server,
a stand-in reading service. One rule a class; every class fails on af6f2653.

  the service is away     its own named time whole, or no time at all, and one refused sheet is no outage
  what is missing         every drawing and sheet of the job, not of the last upload
  turns                   a copy, or a file not begun, before one that waits; a file opened twice is no progress
  the words               deleted is not added; a result is called ready when it is there
  the drawings            which of two is used, and the same file sent twice
"""
from __future__ import annotations

import asyncio
import random
import sys
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
from plan_run_harness import server
from set_run_world import World, replay

from lib import drawing_files, page_clock, plan_eta, plan_set_run

MIN = 60.0
OK = (200, {}, 30)
NO_END = "The reading service is busy. We keep trying. We cannot say yet when it will be ready."


def away(a, b, head=lambda now: {}):
    return lambda page, n, now: (429, head(now), 1) if a < now < b else OK


class TheTimeWhileTheServiceIsAway(unittest.TestCase):

    def looks(self, answer, files=(("AR.pdf", 20), ("ST.pdf", 10)), every=30.0):
        """[(now, (low, high) | None, view)] until it is ready, and when that was"""
        seen = []

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, list(files))
            while True:
                await asyncio.sleep(every)
                view = await d.bar("co-a", a)
                if view["state"] != "working":
                    return d.now
                seen.append((d.now, d.left(view), view))
        return seen, day_clock.run(day, answer)

    def test_a_short_pause_named_again_and_again_is_no_promise(self):
        seen, end = self.looks(away(100, 50 * MIN, lambda now: {"retry-after": "60"}))
        late = [now / 60 for now, left, _v in seen if 4 * MIN < now < 50 * MIN and left]
        self.assertEqual(late, [], "no time is said that nobody knows")
        self.assertTrue(all(NO_END in v["detail"] and v["no_end"] for now, _l, v in seen if 4 * MIN < now < 50 * MIN))
        after = [(now, left) for now, left, _v in seen if now > 51 * MIN]
        self.assertTrue(after and all(left for _now, left in after), "the time is back with the service")
        self.assertIn("was busy for a while", " ".join(n["words"] for n in seen[-1][2]["notes"]))

    def test_the_whole_time_it_names_is_in_it(self):
        back = 5 * 60 * MIN
        seen, end = self.looks(away(100, back, lambda now: {"retry-after": str(int(back - now) + 1)}), every=120.0)
        for now, left, view in seen:
            if 4 * MIN < now < back - 5 * MIN:
                self.assertGreaterEqual(left[0], back - now - 60, f"at minute {now / 60:.0f}")
                self.assertGreater(left[1] * 1.05, end - now)
                self.assertIn("asked us to come back in about", view["detail"])
        self.assertIn("about 5 hours", seen[3][2]["detail"])

    def test_one_sheet_refused_while_others_are_read_is_no_outage(self):
        seen, end = self.looks(lambda page, n, now: (429, {"retry-after": "3600"}, 1) if page.endswith("AR.pdf/1|8") and not n
                               else (200, {}, 75), every=10.0)
        self.assertLess(max(left[0] for _now, left, _v in seen if left), 1.6 * end)
        self.assertFalse([v["detail"] for _n, _l, v in seen if "busy" in v["detail"]])

    def test_the_rule(self):
        self.assertEqual(plan_eta.outage({}), (plan_eta.Rest(0, 0), True))
        rng = random.Random(5)
        for w in [World(k, added=False) for k in range(20)]:
            facts = w.facts(w.index_end * .5)
            work = plan_eta.estimate(facts)
            lasted, named = rng.uniform(20, 9000), rng.uniform(30, 40000)
            told = plan_eta.estimate({**facts, "away_s": lasted, "back_s": named})
            self.assertAlmostEqual(told["low_s"], named + work["low_s"], delta=1)
            self.assertGreaterEqual(told["high_s"], named + work["high_s"] - 1)
            self.assertFalse(told["no_end"])
            open_ = plan_eta.estimate({**facts, "away_s": lasted})
            self.assertTrue(open_["no_end"])
            self.assertGreater(open_["low_s"], lasted)

    def test_when_a_named_time_can_be_believed(self):
        now = [0.0]
        a, call = page_clock.Away(clock=lambda: now[0], rand=lambda: .5), page_clock.Refused()
        left = lambda: None if a.named is None else a.named - now[0]
        a.refused(call, 18000)
        self.assertEqual(left(), 18000, "not cut, though it is asked again in an hour")
        now[0] = 3600
        a.refused(call, 14400)
        self.assertEqual(left(), 14400)
        now[0] = 7200
        a.refused(call)
        self.assertEqual(left(), 10800, "it said nothing new")
        a.answered()
        a.refused(call, 60)
        now[0] += 61
        a.refused(call, 60)
        now[0] += 61
        a.refused(call, 60)
        self.assertIsNone(left(), "it was named before, and it was not so")


class WhatIsMissing(unittest.TestCase):

    def test_a_sheet_and_a_drawing_of_an_earlier_upload(self):
        bad = lambda page, n, now: (400, {}, 1) if page.endswith("AR.pdf/1|4") else OK

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6), ("BROKEN.pdf", 0)])
            await d.over("co-a", a)
            await asyncio.sleep(3600)
            await d.send("co-a", a, [("MH.pdf", 3)])
            view = await d.over("co-a", a)
            files = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()
            told = [n["message"] for n in d.db["notifications"].docs]
            for where in (view["detail"], told[-1], files["not_in_numbers"]["words"]):
                self.assertIn("BROKEN.pdf could not be read. It is not in these numbers.", where)
                self.assertIn("1 page of AR.pdf could not be read", where)
            self.assertEqual((view["words"], view["gaps"]), ("Ready, but BROKEN.pdf could not be read", True))
            self.assertTrue(files["not_in_numbers"]["gaps"])
        day_clock.run(day, bad)

    def test_every_kind_of_it_by_name(self):
        s = lambda state, label="", **kw: {"state": state, "label": label, "pages": 0, **kw}
        states = [({"_id": f"{i}", "name": n}, st) for i, (n, st) in enumerate([
            ("OLD.pdf", s("read", pages=4)), ("USED.pdf", s("read", pages=4)), ("ASIDE.pdf", s("not_used", "Set aside")),
            ("SKIP.pdf", s("not_used", "Not read: its sheets seem to be in other files already.")),
            ("REPORT.pdf", s("not_used", "Not a drawing", own_report=True)), ("LATER.pdf", s("waiting", "Not read yet")),
            ("BAD.pdf", s("failed"))])]
        short, said = asyncio.run(server._not_in_the_numbers(
            "p", missing=("GONE.pdf",), states=states, left_out={"0": '"OLD.pdf" is not used: "USED.pdf" was sent later'}))
        for name in ("OLD", "ASIDE", "SKIP", "LATER", "BAD", "GONE"):
            self.assertIn(f"{name}.pdf", said)
        for name in ("REPORT", "USED"):
            self.assertNotIn(f"{name}.pdf", said)
        self.assertEqual(short, "BAD.pdf could not be read and GONE.pdf did not arrive and LATER.pdf and SKIP.pdf are not read")
        short, said = asyncio.run(server._not_in_the_numbers("p", states=states[1:3], left_out={}))
        self.assertEqual((short, said), ("", "ASIDE.pdf is set aside and not used."), "meant so: said, and nothing is wrong")


    def test_the_unread_page_of_a_file_sent_twice_is_told_once(self):
        s = {"state": "partial", "label": "", "pages": 27, "missing": 1}
        states = [({"_id": "a", "name": "AR.pdf"}, s), ({"_id": "b", "name": "AR (1).pdf"}, s)]
        _short, said = asyncio.run(server._not_in_the_numbers("p", states=states, left_out={"a": drawing_files.SAME_FILE + ' The other one is "AR (1).pdf".'}))
        self.assertEqual(said, "1 page of AR (1).pdf could not be read. It is not in these numbers.")


class TurnsWhileTheServiceIsAway(unittest.TestCase):

    def test_a_copy_does_not_wait_and_an_opened_file_does_not_climb(self):
        """Two files wait 45 minutes; a copy of a drawing already read comes in."""
        same, begun, bars, said = b"%PDF-same" + bytes(30000), [], [], []
        real = page_clock.FileClock.start

        async def day(d):
            def start(clock, total, todo):
                begun.append((d.now, clock.fid))
                return real(clock, total, todo)
            with patch.object(page_clock.FileClock, "start", start):
                a = await d.company("co-a")
                d.start()
                await d.send("co-a", a, [("OLD.pdf", 4, same)], read_after=False)
                await asyncio.sleep(30 * MIN - d.now)
                await d.send("co-a", a, [("F1.pdf", 12), ("F2.pdf", 12)], read_after=False)
                await asyncio.sleep(2 * MIN)
                await d.send("co-a", a, [("COPY.pdf", 4, same)], tag="2", read_after=False)
                sent = d.now
                while d.now < 74 * MIN:
                    await asyncio.sleep(20)
                    view = await d.bar("co-a", a)
                    if d.now > 34 * MIN:
                        bars.append(view["bar"])
                        said.append((view["words"], view["detail"]))
                self.assertLess(d.ended("COPY.pdf") - sent, 3 * MIN)
                self.assertLessEqual(max(Counter(f for t, f in begun if t > 30 * MIN).values()), 4)
        day_clock.run(day, away(30 * MIN, 75 * MIN))
        self.assertLess(max(bars) - min(bars), 0.02, "nothing was read")
        self.assertEqual({w for w, _d in said}, {"Waiting for the reading service"})
        self.assertTrue(all("busy" in d for _w, d in said))

    def test_a_file_that_waited_comes_after_one_not_begun(self):
        from lib import run_queue
        at = lambda m: datetime(2026, 12, 25, 10, m, tzinfo=timezone.utc)
        jobs = [{"_id": 1, "company_id": "a", "enqueued_at": at(0), "wait_reason": "reading_service"},
                {"_id": 2, "company_id": "a", "enqueued_at": at(5)}, {"_id": 3, "company_id": "b", "enqueued_at": at(9)}]
        got = [j["_id"] for j in run_queue.service_order(jobs, {}, last=lambda j: j.get("wait_reason") == server.SERVICE_WAIT)]
        self.assertLess(got.index(2), got.index(1))

    def test_opening_a_file_again_moves_nothing(self):
        row = {"weight": [[2.0, 1.25]] * 10, "size": 5e6, "total": 10, "todo": list(range(1, 11)), "begun_at": 100.0, "step": "open", "times": {}}
        pages = {str(p): 5.0 for p in range(1, 11)}
        half = {str(p): 5.0 for p in range(1, 6)}
        work = lambda opened, ever: plan_eta.index_pieces({"files": [page_clock.file_facts(
            {**row, "opened": opened, "ever": ever}, state="running", size=5e6, now=200.0)]})[1]
        run, last = {}, None
        for opened, ever in ((half, half), (pages, pages), ({}, pages), (half, pages), (pages, pages)):
            bar, run["bar"] = plan_set_run._bar(run, work(opened, ever), False)
            if ever is pages and last is not None and opened is not pages:
                self.assertAlmostEqual(bar, last)
            last = bar


class OnlyWhatIsSo(unittest.TestCase):

    def test_deleted_is_not_added(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, [("AR.pdf", 24), ("ST.pdf", 20), ("PL.pdf", 6)])
            await asyncio.sleep(90)
            await d.ask("co-a", "DELETE", f"/api/projects/{a}/files/{ids[2]}")
            await asyncio.sleep(30)
            notes = " ".join(n["words"] for n in (await d.bar("co-a", a))["notes"])
            self.assertIn("PL.pdf was deleted", notes)
            self.assertNotRegex(notes, r"\badded\b")
            await d.send("co-a", a, [("MH.pdf", 6)], tag="2")
            await asyncio.sleep(30)
            self.assertIn("1 more drawing file was added", " ".join(n["words"] for n in (await d.bar("co-a", a))["notes"]))
        day_clock.run(day)

    def _end(self, questions=0, made=True):
        async def day(d):
            if not made:
                d.made = None                                   # the server looks, and finds nothing stored
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 3)])
            listed = lambda pid, current_user=None: asyncio.sleep(0, {"questions": [{"answer": None}] * questions + [{"answer": "yes"}]})
            with patch.object(server, "list_wall_questions", listed):
                return await d.over("co-a", a)
        return day_clock.run(day)

    def test_the_questions_are_ready_when_there_is_one_to_answer(self):
        self.assertIn("the problems to check and the picture questions are ready.", self._end(2)["detail"])
        none = self._end(0)["detail"]
        self.assertNotIn("picture questions", none)
        self.assertTrue(none.endswith("There is nothing to ask you."), none)

    def test_nothing_to_ask_is_not_said_while_some_are_still_to_be_made(self):
        async def ask(state, *questions):
            said = lambda st, qs: (lambda pid, current_user=None: asyncio.sleep(0, {"state": st, "questions": list(qs)}))
            with patch.object(server, "list_spot_questions", said(state, questions)), patch.object(server, "list_wall_questions", said("done", ())), \
                    patch.object(server, "list_deck_height_questions", said("done", ())):
                return await server._questions_to_answer("p")
        self.assertEqual([asyncio.run(ask(*a)) for a in (("done",), ("needs_prepare",), ("needs_prepare", {}), ("ready", {}, {"answer": "yes"}))],
                         [0, None, 1, 1])

    def test_a_result_that_is_not_there_is_not_called_ready(self):
        view = self._end(made=False)
        self.assertNotIn("are ready", view["detail"])
        self.assertIn("The 3D building and the problems to check could not be made from these drawings.", view["detail"])
        self.assertEqual((view["state"], view["gaps"]), ("done", True))

    def test_the_words_of_the_end(self):
        say = lambda made, lacking, counted, q: plan_set_run.end_words({"made": made, "lacking": lacking, "counted": counted}, q)
        self.assertEqual(say(["lists", "problems to check"], ["3D building"], True, None),
                         ("the 3D building could not be made",
                          "The lists and the problems to check are ready. The 3D building could not be made from these drawings. Takeoff & Model says why."))
        self.assertEqual(say(["lists", "3D building", "problems to check"], [], False, 1)[1],
                         "The lists, the 3D building, the problems to check and the picture questions are ready. Nothing could be counted for the lists.")
        self.assertEqual(say(["lists"], [], None, None), ("", "The lists are ready."), "what could not be looked up is not told")


class WhichDrawingIsUsed(unittest.TestCase):

    def words(self, files, pages):
        files = [{"_id": fid, "name": name, "read_at": 1} for fid, name in files]
        pages = [{"file_id": f, "file_hash": h, "page_number": i, "sheet_number": s, "superseded_by": by}
                 for i, (f, h, s, by) in enumerate(pages)]
        return drawing_files.files_left_out(files, pages), drawing_files.files_in_use(files, pages)

    AGAIN = [("a", "ST.pdf"), ("b", "ST-20261225-001106.pdf")]

    def test_a_drawing_sent_again(self):
        out, used = self.words(self.AGAIN, [("a", "h1", "S-1", "b"), ("b", "h2", "S-1", None)])
        self.assertEqual(out, {"a": '"ST.pdf" is not used: "ST-20261225-001106.pdf" was sent later under the same name, and it is used instead.'})
        self.assertEqual(used, {"b": 'This one is used, not "ST.pdf".'})

    def test_both_are_used_when_no_sheet_number_is_the_same(self):
        out, used = self.words(self.AGAIN, [("a", "h1", None, None), ("b", "h2", None, None)])
        self.assertIn("All its sheets are still used beside it", out["a"])
        self.assertEqual((list(out), used), (["a"], {}))
        out, _used = self.words(self.AGAIN, [("a", "h1", "S-1", "b"), ("a", "h1", "S-2", None), ("b", "h2", "S-1", None)])
        self.assertIn("1 of its 2 sheets is still used beside it", out["a"])

    def test_the_same_file_twice(self):
        for name in ("AR (1).pdf", "AR-20261225-001106.pdf"):
            out, used = self.words([("a", "AR.pdf"), ("b", name)], [("a", "h", "A-1", None), ("b", "h", "A-1", "a")])
            self.assertEqual(out, {"b": 'This is the same file, sent twice. It is counted once. The other one is "AR.pdf".'})
            self.assertEqual(used, {})

    def test_two_drawings_of_other_names_as_before(self):
        out, _used = self.words([("a", "A.pdf"), ("b", "B.pdf")], [("a", "h1", "A-1", "b"), ("b", "h2", "A-1", None)])
        self.assertIn("If they are two different buildings", out["a"])

    def test_the_status_says_it(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 3, b"%PDF-one"), ("AR (1).pdf", 3, b"%PDF-one")], read_after=False)
            await d.over("co-a", a)
            got = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()
            said = [f["not_used"] for f in got["files"] if f["not_used"]]
            self.assertEqual(len(said), 1)
            self.assertTrue(said[0].startswith("This is the same file, sent twice. It is counted once."))
            self.assertEqual(got["not_in_numbers"], {"gaps": False, "words": ""})
        day_clock.run(day)


class TheEarlyRange(unittest.TestCase):

    def test_nine_of_ten_hold_early_and_it_still_says_something(self):
        inside, wide = {}, []
        for seed in range(8000, 8060):
            w = World(seed)
            got, t0 = replay(w, 60.0)
            sec = lambda x: (datetime.fromisoformat(x) - t0).total_seconds()
            for m in (.10, .25, .50, .75):
                t, v = [x for x in got if x[0] <= w.end * m][-1] if any(x[0] <= w.end * m for x in got) else got[0]
                lo, hi = sec(v["ready_from"]) - t, sec(v["ready_to"]) - t
                inside.setdefault(m, []).append(lo <= w.end - t <= hi)
                wide += [hi / lo] if m <= .25 else []
        for m, held in inside.items():
            self.assertGreaterEqual(sum(held) / len(held), 0.9, f"at {m:.0%}")
        self.assertLess(sorted(wide)[len(wide) // 2], 3.0)      # one set takes twice another's time for the same page count


if __name__ == "__main__":
    unittest.main()
