"""What was still not so on 55d6e423 (2026-12-25), found by using it. Whole days on day_clock: the real server, a
stand-in reading service. One rule a class; every class fails on that commit.

  sheets that get no answer   two of them end in time, over a restart too; an outage is still waited for
  a service that answers few  no time is said on the word of one answer
  the same drawing twice      paid for once, counted once, and once in the time left
  what is missing             a file that never came stays missing; a result not looked up is said; so is one not made
  the numbers                 which drawings they come from, when the plans were not read again
"""
from __future__ import annotations

import asyncio
import base64
import random
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
from plan_run_harness import server

from lib import page_clock, plan_eta, plan_set_run

MIN = 60.0
OK = (200, {}, 30)
SAME = b"%PDF-same|" + bytes(30000)


def refused(*pages, code=429):
    return lambda page, n, now: (code, {}, 1) if page.endswith(pages) else OK


class SheetsThatNeverGetAnAnswer(unittest.TestCase):
    FILES = [("AR.pdf", 9), ("ST.pdf", 6), ("PL.pdf", 5)]

    def _day(self, answer, killed=()):
        seen = []

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, self.FILES)
            for at in killed:
                await asyncio.sleep(at - d.now)
                await d.killed()
            while d.now < 5 * 60 * MIN:
                await asyncio.sleep(60)
                view = await d.bar("co-a", a)
                if view["state"] != "working":
                    return d.now, view
                seen.append(view["detail"])
            self.fail(f"not over after 5 hours: {view['detail']}")
        end, view = day_clock.run(day, answer)
        return end / MIN, view, seen

    def test_two_sheets_of_two_files(self):
        end, view, seen = self._day(refused("AR.pdf/1|3", "ST.pdf/1|2"))
        self.assertLess(end, 180)
        for name in ("AR.pdf", "ST.pdf"):
            self.assertIn(f"1 page of {name} could not be read.", view["detail"])
        waited = [s for s in seen if "gives no answer for" in s]
        self.assertTrue(waited, "it is not the service that is busy")
        self.assertRegex(waited[-1], r"The reading service gives no answer for 2 sheets\. We keep trying until \d+:\d\d [AP]M( tomorrow)?, "
                                     r"then we go on without them\.")

    def test_the_last_sheets_of_all(self):
        end, view, _seen = self._day(refused("PL.pdf/1|4", "PL.pdf/1|5", code=503))
        self.assertLess(end, 180)       # nobody was answered after them: nothing says that it is the pages
        self.assertIn("2 sheets of PL.pdf are not read yet, because the reading service gives no answer", view["detail"])

    def test_the_last_sheet_of_a_drawing_sent_twice(self):
        """The second copy lacks the same sheet, and nothing else is left to be asked beside it."""
        bad = "same|" + chr(0) * 30000 + "|3"
        with patch.object(self, "FILES", [("AR.pdf", 5, SAME), ("AR (1).pdf", 5, SAME)]):
            end, view, _seen = self._day(refused(bad, code=500))
        self.assertLess(end, 60)
        self.assertIn("1 page of AR", view["detail"])

    def test_a_restart_does_not_begin_it_again(self):
        end, _view, _seen = self._day(refused("AR.pdf/1|3", "ST.pdf/1|2"), killed=(30 * MIN, 70 * MIN, 110 * MIN))
        self.assertLess(end, 180)

    def test_an_outage_is_waited_for(self):
        _end, view, _seen = self._day(lambda page, n, now: (429, {}, 1) if 200 < now < 200 * MIN else OK)
        self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))

    def test_one_named_longer_than_we_wait_by_ourselves(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, self.FILES)
            return await d.over("co-a", a, most=20 * 3600, step=300)
        back = 14 * 3600
        view = day_clock.run(day, lambda page, n, now: (429, {"retry-after": str(int(back - now) + 1)}, 1) if 100 < now < back else OK)
        self.assertEqual((view["words"], view["gaps"]), ("Your drawings are ready", False))


class AServiceThatAnswersAFew(unittest.TestCase):

    def test_no_time_is_said_on_the_word_of_one_answer(self):
        """One call in ten is answered: hours of it, and each answer is no end of it."""
        rng, seen = random.Random(3), []

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 20), ("ST.pdf", 10)])
            while True:
                await asyncio.sleep(60)
                view = await d.bar("co-a", a)
                if view["state"] != "working":
                    return d.now
                seen.append((d.now, d.left(view)))
        end = day_clock.run(day, lambda page, n, now: OK if rng.random() < .1 else (429, {"retry-after": "60"}, 1))
        short = [round(now / MIN) for now, left in seen if left and now > 5 * MIN and end - now > 1.25 * left[1] + 60]
        self.assertLessEqual(len(short), 3, f"far too soon at minutes {short} of {end / MIN:.0f}")


class WhyItTakesLonger(unittest.TestCase):

    def notes(self, answer, files=(("AR.pdf", 20), ("ST.pdf", 10))):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, list(files))
            return " ".join(n["words"] for n in (await d.over("co-a", a, step=30))["notes"])
        return day_clock.run(day, answer)

    def test_the_service_and_not_the_drawings(self):
        for head in ({"retry-after": "60"}, None):
            def answer(page, n, now, head=head):
                return (429, head or {"retry-after": str(int(3101 - now))}, 1) if 100 < now < 3100 else OK
            said = self.notes(answer)
            self.assertNotIn("more on these sheets", said)
            self.assertIn("The service that reads the sheets", said)


class TheSameDrawingTwice(unittest.TestCase):

    def _day(self, answer, files, step=10.0):
        seen, units = [], []
        real = plan_eta.estimate

        def spy(facts, *a, **kw):
            units.append(((facts.get("reading") or {}).get("units") or {}).get("all"))
            return real(facts, *a, **kw)

        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, files)
            while True:
                await asyncio.sleep(step)
                view = await d.bar("co-a", a)
                if view["state"] != "working":
                    return d, view
                seen.append((d.now, d.left(view), view))
        with patch.object(plan_eta, "estimate", spy):
            d, view = day_clock.run(day, answer)
        return d, view, seen, [u for u in units if u]

    def test_paid_once_when_the_first_has_to_wait(self):
        ways = {"away for 5 minutes": lambda page, n, now: (429, {}, 1) if 60 < now < 360 else OK,
                "away for 25 minutes": lambda page, n, now: (429, {}, 1) if 100 < now < 1600 else OK,
                "one sheet refused": lambda page, n, now: (429, {}, 1) if page.endswith("same|" + "\0" * 30000 + "|3") and now < 400 else OK}
        for way, answer in ways.items():
            with self.subTest(way):
                d, view, _seen, _units = self._day(answer, [("AR.pdf", 20, SAME), ("AR (1).pdf", 20, SAME), ("ST.pdf", 8)], step=60)
                self.assertEqual((sum(d.paid.values()), max(d.paid.values())), (28, 1))
                self.assertEqual(view["words"], "Your drawings are ready")

    def test_its_sheets_are_counted_once_all_the_way(self):
        _d, _view, seen, units = self._day(lambda page, n, now: (429, {}, 1) if 100 < now < 1600 else OK,
                                           [("AR.pdf", 20, SAME), ("AR (1).pdf", 20, SAME), ("ST.pdf", 8)])
        said = [tuple(map(int, m.groups())) for _n, _l, v in seen if (m := re.match(r"(\d+) of (\d+) sheets read", v["detail"]))]
        self.assertEqual((max(of for _n, of in said), said[-1][1]), (28, 28), "less only while a file is not open yet")
        self.assertTrue(all(n <= of for n, of in said))
        self.assertEqual(max(units), 28, "the reading of the plans is of 28 sheets, before it starts and when it does")

    def test_a_damaged_file_has_no_sheets(self):
        _d, _view, seen, _units = self._day(lambda page, n, now: (200, {}, 60),
                                            [("BROKEN.pdf", 0, b"%PDF-broken" + bytes(4_000_000)), ("AR.pdf", 12), ("ST.pdf", 6)])
        said = [(now, v["detail"].split(" sheets")[0]) for now, _l, v in seen if "sheets read" in v["detail"]]
        self.assertTrue(said, [(round(n), v["words"], v["detail"]) for n, _l, v in seen[:12]] or (_d.now, _view))
        self.assertEqual(max(int(s.split(" of ")[1]) for now, s in said if now > 60), 18)
        self.assertEqual(said[0][1].split(" of ")[0], "0", "and none of it is read")


class DeletedWhileItsLastSheetsAreRead(unittest.TestCase):

    def test_nothing_of_it_stays(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, [("ST.pdf", 6)])
            while (d.job("ST.pdf").get("pages_done") or 0) < 3:
                await asyncio.sleep(1)
            await asyncio.sleep(10)
            await d.ask("co-a", "DELETE", f"/api/projects/{a}/files/{ids[0]}")
            await asyncio.sleep(1800)
            self.assertEqual([p["page_number"] for p in d.db["document_page_index"].docs if p["file_id"] == ids[0]], [])
        day_clock.run(day, lambda page, n, now: (200, {}, 45))


class WhatDidNotCome(unittest.TestCase):

    def test_it_is_missing_until_it_comes(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 6), ("ST.pdf", 4), ("PL.pdf", 5)], arrive=["AR.pdf", "ST.pdf"])
            await asyncio.sleep(20 * MIN)
            await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            said = [(await d.over("co-a", a))["words"]]
            await asyncio.sleep(30 * MIN)
            await d.send("co-a", a, [("MH.pdf", 3)], tag="2")
            view = await d.over("co-a", a)
            said.append(view["words"])
            self.assertIn("PL.pdf did not arrive. Send it again.", view["detail"])
            status = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()["not_in_numbers"]
            self.assertEqual(status, {"gaps": True, "words": "PL.pdf did not arrive. Send it again."})
            await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            said.append((await d.over("co-a", a))["words"])
            self.assertEqual(said, ["Ready, but PL.pdf did not arrive"] * 3)
            await d.send("co-a", a, [("PL.pdf", 5)], tag="3")
            self.assertEqual((await d.over("co-a", a))["words"], "Your drawings are ready")
            status = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()["not_in_numbers"]
            self.assertEqual(status, {"gaps": False, "words": ""})
        day_clock.run(day)


class WhatWasNotMade(unittest.TestCase):

    def test_a_result_that_could_not_be_looked_up_is_said(self):
        async def look(broken):
            async def fails(*a):
                raise RuntimeError("not now")

            async def fine(*a):
                return {"status": "ready", "by_trade": [{"counted": 3}]}
            with patch.object(server, "_takeoff_summary_for", fine if broken != "lists" else fails), \
                    patch.object(server, "_clash_payload", fine if broken != "clash" else fails), \
                    patch.object(server, "_model3d_build", fine), patch("lib.plan_model3d.summary", lambda got, pid: got):
                return plan_set_run.end_words(await server._set_run_made("p"), None)[1]
        self.assertEqual(asyncio.run(look("clash")), "The lists and the 3D building are ready. The problems to check could not be "
                                                     "looked up just now. Open Takeoff & Model to see.")
        self.assertEqual(asyncio.run(look("lists")), "The 3D building and the problems to check are ready. The lists could not be "
                                                     "looked up just now. Open Takeoff & Model to see.")

    def test_a_missing_building_is_in_the_headline(self):
        async def day(d):
            d.made = {"made": ["lists", "problems to check"], "lacking": ["3D building"], "counted": True}
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 3)])
            view = await d.over("co-a", a)
            self.assertEqual((view["words"], view["gaps"]), ("Ready, but the 3D building could not be made", True))
        day_clock.run(day)


class WhichDrawingsTheNumbersComeFrom(unittest.TestCase):
    """A drawing sent after the plans were read, and the plans are not read again (the switch of the upload is off)."""

    def _day(self, second):
        real = day_clock._extract

        async def numbered(*, image_b64, **kw):
            got = await real(image_b64=image_b64, **kw)
            page = base64.b64decode(image_b64).decode()                 # %PDF-co-a/ST.pdf/1|3
            got["fields"]["sheet_number"] = f"{page.split('/')[1][0]}-10{page[-1]}"
            return got

        async def day(d):
            async def status():
                return (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("ST.pdf", 3)])
            await d.over("co-a", a)
            self.assertEqual((await status())["not_in_numbers"]["words"], "")
            await asyncio.sleep(600)
            await d.send("co-a", a, [second], tag="2", read_after=False)
            view = await d.over("co-a", a)
            before = await status()
            await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            await d.over("co-a", a)
            return view, before, await status()
        with patch.object(day_clock, "_extract", numbered):
            return day_clock.run(day)

    def test_an_added_one_is_not_in_them_and_it_says_what_to_do(self):
        view, before, after = self._day(("MH.pdf", 3))
        self.assertEqual((view["words"], view["gaps"]), ("Read, but MH.pdf is not in the numbers yet", True))
        self.assertIn("MH.pdf came in after the numbers were made, so it is not in them yet.", view["detail"])
        self.assertIn("tap Update from drawings", view["detail"])
        self.assertIn("MH.pdf came in after the numbers were made", before["not_in_numbers"]["words"])
        self.assertEqual(after["not_in_numbers"], {"gaps": False, "words": ""})

    def test_a_corrected_one_does_not_take_its_place_before_the_plans_are_read(self):
        view, before, after = self._day(("ST.pdf", 3))
        new = next(f for f in before["files"] if f["name"] != "ST.pdf")
        old = next(f for f in before["files"] if f["name"] == "ST.pdf")
        self.assertIn(f"{new['name']} came in after the numbers were made", view["detail"])
        self.assertNotIn("is not used", view["detail"] + before["not_in_numbers"]["words"])
        self.assertEqual(old["not_used"], f'The numbers still come from this one. "{new["name"]}" has the same sheet numbers, '
                                          "and takes its place when the plans are read again.")
        self.assertEqual(new["in_use"], 'The numbers do not have this one yet. It takes the place of "ST.pdf" when the plans are read again.')
        old, new = ({f["file_id"]: f for f in after["files"]}[f["file_id"]] for f in (old, new))
        self.assertIn('"ST.pdf" is not used', old["not_used"])
        self.assertEqual(new["in_use"], 'This one is used, not "ST.pdf".')

    def test_before_there_are_any(self):
        async def day(d):
            a = await d.company("co-a")
            d.start()
            await d.send("co-a", a, [("AR.pdf", 3), ("BROKEN.pdf", 0)], read_after=False)
            await d.over("co-a", a)
            return (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()["not_in_numbers"]["words"]
        self.assertEqual(day_clock.run(day), "BROKEN.pdf could not be read. It will not be in the numbers.")


if __name__ == "__main__":
    unittest.main()
