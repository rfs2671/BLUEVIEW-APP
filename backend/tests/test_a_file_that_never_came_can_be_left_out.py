"""A drawing file that was sent and never arrived: a company admin says that it is not needed, and can take that back. Whole days on day_clock."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock
import plan_run_harness as H

MIN = 60.0
OK = (200, {}, 30)
THREE = [("AR.pdf", 6), ("ST.pdf", 4), ("PL.pdf", 5)]


async def say(d, a, name="PL.pdf", undo=False, who="co-a"):
    return await d.ask(who, "POST", f"/api/projects/{a}/plan-set-run/left-out", json={"name": name, "undo": undo})


def day(fn):
    async def go(d):
        a = await d.company("co-a")
        d.start()
        await d.send("co-a", a, THREE, arrive=["AR.pdf", "ST.pdf"])
        await asyncio.sleep(20 * MIN)
        await fn(d, a)
    day_clock.run(go, lambda page, n, now: OK)


class LeftOut(unittest.TestCase):
    def test_a_set_that_waits_for_it_goes_on_and_is_ready(self):
        async def go(d, a):
            self.assertEqual((await d.bar("co-a", a))["missing"], ["PL.pdf"])
            r = await say(d, a)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual((r.json()["run"]["missing"], [x["name"] for x in r.json()["run"]["left_out"]]), ([], ["PL.pdf"]))
            view = await d.over("co-a", a)
            self.assertEqual((view["state"], view["words"]), ("done", "Your drawings are ready"))
            self.assertNotIn("PL.pdf", view["detail"])
        day(go)

    def test_a_finished_set_says_its_last_word_again_and_back(self):
        async def go(d, a):
            await d.ask("co-a", "POST", f"/api/projects/{a}/plan-glyphs/run")
            first = await d.over("co-a", a)
            self.assertEqual((first["words"], first["never_came"]), ("Ready, but PL.pdf did not arrive", ["PL.pdf"]))
            out = (await say(d, a)).json()["run"]
            self.assertEqual((out["words"], out["gaps"], out["never_came"]), ("Your drawings are ready", False, []))
            self.assertNotIn("PL.pdf", out["detail"])
            status = (await d.ask("co-a", "GET", f"/api/projects/{a}/drawing-files-status")).json()["not_in_numbers"]
            self.assertEqual(status, {"gaps": False, "words": ""})
            back = (await say(d, a, undo=True)).json()["run"]
            self.assertEqual({k: back[k] for k in ("words", "detail", "gaps", "never_came", "left_out")},
                             {**{k: first[k] for k in ("words", "detail", "gaps", "never_came")}, "left_out": []})
        day(go)

    def test_sent_again_it_is_an_ordinary_file(self):
        async def go(d, a):
            await say(d, a)
            await d.over("co-a", a)
            await d.send("co-a", a, [("PL.pdf", 5)], tag="2", arrive=[])
            await asyncio.sleep(20 * MIN)
            view = await d.bar("co-a", a)
            self.assertEqual((view["missing"], view["left_out"]), (["PL.pdf"], []))
        day(go)

    def test_only_what_is_missing_and_only_an_admin(self):
        async def go(d, a):
            self.assertEqual((await say(d, a, "AR.pdf")).status_code, 404)
            self.assertEqual((await say(d, a, undo=True)).status_code, 404)
            H.add_user(d.db, "sm@t.test", "co-a", role="site_manager")
            r = await d.client_.request("sm@t.test", "POST", f"/api/projects/{a}/plan-set-run/left-out", json={"name": "PL.pdf"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual((await d.bar("co-a", a))["missing"], ["PL.pdf"])
        day(go)


if __name__ == "__main__":
    unittest.main()
