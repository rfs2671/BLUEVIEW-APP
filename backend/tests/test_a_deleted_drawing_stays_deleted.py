"""A drawing deleted while the set is worked on is gone for the whole run (2026-12-26). The finished reading forgets the
deletions it knew of, and the bar then counted the deleted drawing again: "1 more drawing file was added", and it went
back. Whole days on day_clock; fails on 82c21d75."""
from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import day_clock

SAME = b"%PDF-same|" + bytes(30000)


class DeletedIsDeleted(unittest.TestCase):

    def _day(self, files, which, when):
        """Every look at the bar, when `which` is deleted as soon as `when(d, view)`."""
        seen = []

        async def day(d):
            a = await d.company("co-a")
            d.start()
            ids = await d.send("co-a", a, files)
            left = True
            while True:
                await asyncio.sleep(10)
                view = await d.bar("co-a", a)
                if left and when(d, view):
                    left = False
                    r = await d.ask("co-a", "DELETE", f"/api/projects/{a}/files/{ids[which]}")
                    self.assertEqual(r.status_code, 200)
                    seen.clear()
                    continue
                seen.append(view)
                if view["state"] != "working":
                    self.assertFalse(left, "it was never deleted")
                    return
        day_clock.run(day)
        return seen

    def check(self, seen):
        notes = " ".join(n["words"] for n in seen[-1]["notes"])
        self.assertIn("deleted", notes)
        self.assertNotRegex(notes, r"\badded\b")
        for a, b in zip(seen, seen[1:]):
            self.assertGreaterEqual(b["bar"], a["bar"] - 0.005, f"{a['words']} -> {b['words']}")
        self.assertEqual(seen[-1]["words"], "Your drawings are ready")

    FILES = [("AR.pdf", 9), ("ST.pdf", 6), ("PL.pdf", 5)]

    def test_after_it_was_read(self):
        self.check(self._day(self.FILES, 0, lambda d, v: d.job("AR.pdf")["status"] == "done"))

    def test_the_last_one(self):
        self.check(self._day(self.FILES, 2, lambda d, v: v["step"] in ("plans", "agree") or d.job("PL.pdf")["status"] == "done"))

    def test_while_the_plans_are_read(self):
        self.check(self._day(self.FILES, 1, lambda d, v: bool(d.readings)))

    def test_the_second_copy(self):
        files = [("AR.pdf", 9, SAME), ("AR (1).pdf", 9, SAME), ("ST.pdf", 6)]
        self.check(self._day(files, 1, lambda d, v: d.now > 60))


if __name__ == "__main__":
    unittest.main()
