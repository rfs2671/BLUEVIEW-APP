"""A DOOR WHOSE MARK IS A NUMBER, AND A WINDOW OF SEVERAL PARTS, HAVE THEIR OWN LINE IN THE TAKEOFF.

"1 201 door" says two figures, and the check on every sentence refused both. Such a door is said as "1 door marked 201": 201 is
its name there and nowhere else, so "201 doors" is still a figure the drawings must bear out."""
from __future__ import annotations

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_search as S  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402

PID, PAGES = "a" * 24, ["p1", "p2"]
FLOOR = {"p1": ("A-101.00", "1ST FLOOR PLAN"), "p2": ("A-102.00", "2ND FLOOR PLAN")}
DOORS, WINDOWS = ["101", "102", "201"], ["W1", "W5", "W5-2/W6", "W6-W5-W6"]


def records(where):
    """`where`: [(page, family, mark, how many)]"""
    rows, n = [], 0
    for page, family, mark, many in where:
        for _ in range(many):
            n += 1
            rows.append({"project_id": PID, "record_type": "glyph", "tier": S._GLYPH_TIER, "page_id": page, "page_number": 1,
                         "file_id": "f", "file_name": "AR.pdf", "sheet_number": FLOOR[page][0], "sheet_title": FLOOR[page][1],
                         "ordinal": n, "label": mark, "glyph_status": "resolved", "unit": None,
                         "payload": {"kind": "opening", "family": family, "placement": "refused", "count_confirmed": True,
                                     "count_basis": "tag_symbol", "emit_version": 10}})
    out = list(rows)
    for kind, family, tags in (("family", "DOOR SCHEDULE", DOORS), ("family", "WINDOW SCHEDULE", WINDOWS), ("refusals", None, [])):
        c = S.glyph_census(kind, PID, PAGES, 0, family=family, tags=tags, scope=S.OPENING)
        out.append(S.glyph_census(kind, PID, PAGES, sum(S.glyph_in_census(r, c) for r in rows), family=family, tags=tags, scope=S.OPENING))
    return out


R = records([("p1", "DOOR SCHEDULE", "101", 1), ("p1", "DOOR SCHEDULE", "102", 1), ("p2", "DOOR SCHEDULE", "201", 1),
             ("p1", "WINDOW SCHEDULE", "W6-W5-W6", 4), ("p2", "WINDOW SCHEDULE", "W5-2/W6", 7), ("p1", "WINDOW SCHEDULE", "W5", 2)])


def said(text):
    return S.answer_is_grounded(text, R, intent="count")[0]


class TheSentenceIsChecked(unittest.TestCase):
    def test_what_the_drawings_show_is_said(self):
        for text in ("The first floor has 1 door marked 101.", "The second floor has 1 door marked 201.", "There is 1 door marked 102.",
                     "The first floor has 4 W6-W5-W6 windows.", "The second floor has 7 W5-2/W6 windows.", "The first floor has 2 W5 windows."):
            self.assertTrue(said(text), text)

    def test_a_wrong_figure_is_not(self):
        for text in ("The first floor has 2 doors marked 101.", "The second floor has 1 door marked 101.", "There are 201 doors.",
                     "The first floor has 101 doors.", "There are 102 W5 windows.", "The first floor has 1 door marked 301.",
                     "The second floor has 7 W5 windows.", "The first floor has 4 W5 windows.", "The second floor has 1 W5-2/W6 windows.",
                     "The first floor has 1 window marked 101."):
            self.assertFalse(said(text), text)

    def test_the_takeoffs_own_words(self):
        fam = S.opening_books(R).tracks[None].families
        self.assertEqual(X._thing(fam["DOOR SCHEDULE"], "201", 1, True), "door marked 201")
        self.assertEqual(X._thing(fam["WINDOW SCHEDULE"], "W5-2/W6", 2, True), "W5-2/W6 windows")


class ADoorStandsInOnePlace(unittest.TestCase):
    """A door with a number of its own is found on one floor and is missing from no other; one found nowhere is still named."""

    def notes(self, where):
        t = X.build(records(where))
        return {ln.tag: f"{ln.check} {ln.reason}" for ln in (*t.lines, *t.refused) if "no " in f"{ln.check} {ln.reason}" and "tag was found on" in f"{ln.check} {ln.reason}"}

    ALL = [("p1", "DOOR SCHEDULE", "101", 1), ("p1", "DOOR SCHEDULE", "102", 1), ("p2", "DOOR SCHEDULE", "201", 1), ("p1", "WINDOW SCHEDULE", "W5", 2)]

    def test_it_is_not_said_to_be_missing(self):
        got = self.notes(self.ALL)
        self.assertFalse(set(got) & set(DOORS), got)
        self.assertIn("W5", got)                        # a window type may stand on any floor

    def test_one_found_nowhere_is_said(self):
        self.assertIn("201", " ".join(self.notes([w for w in self.ALL if w[2] != "201"])))

    def test_a_number_that_is_a_type_is_said(self):
        self.assertIn("101", " ".join(self.notes([("p1", "DOOR SCHEDULE", "101", 3), *self.ALL[1:]])))


class TheNumbersThePassCounted(unittest.TestCase):
    def test_only_those_join_the_schedules_marks(self):
        import server
        from async_fake_mongo import AsyncFakeDB
        db = AsyncFakeDB()
        for r in R:
            if r.get("record_type") == "glyph":
                asyncio.run(db[server.PLAN_RECORDS].insert_one(dict(r)))
        fams = {"DOOR SCHEDULE": {"tags": ["C01"], "numeric": ["101", "102", "201", "203"]}, "WINDOW SCHEDULE": {"tags": ["W1"], "numeric": []}}
        with patch.object(server, "db", db):
            got = asyncio.run(server._with_counted_numbers(PID, PAGES, fams))
        self.assertEqual(got["DOOR SCHEDULE"]["tags"], ["C01", "101", "102", "201"])
        self.assertEqual(got["WINDOW SCHEDULE"]["tags"], ["W1"])


if __name__ == "__main__":
    unittest.main()
