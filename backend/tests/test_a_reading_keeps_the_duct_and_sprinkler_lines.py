"""THE PASS STEP that stores the ducts and sprinkler pipes for the 3D view, over the real reading with a made-up job: the rows of a good reading are written,
a sheet that could not be read keeps its earlier row, and a step that fails loses nothing and stops nothing."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_reading_is_judged_by_what_it_used as J  # noqa: E402
from lib.plan_model3d import COLLECTION  # noqa: E402


def row(page, pts=((1, 2), (3, 4)), **k):
    return {"record_type": "model3d_lines", "track": "filed", "level": "FLOOR_1", "levels": ["FLOOR_1"], "sheet": "M-101", "page_id": page, "trade": "mechanical",
            "lines": [{"pts": [list(p) for p in pts], "system": None, "size": "12x8", "width_pt": 18.0, "kind": "run"}], "why_none": None, "not_read": False, **k}


class Kept(unittest.TestCase):
    ROOM = None

    def stored(self, sleeves, had=()):
        held = {}

        async def before(w):
            pid = held["pid"] = w.cos["co-a"][0]
            held["w"] = w
            held["page"] = str(w.rows(w.cos["co-a"][1])[0]["_id"])
            for i, r in enumerate(had):
                w.db[COLLECTION].docs.append(dict(r(held["page"]), _id=f"old{i}", project_id=pid))
            return None

        async def happens(_w, _fid, _other):
            return None
        got = J.during_a_reading(self, happens, before=before, sleeves=lambda w, fid, other: sleeves(held["page"]))
        self.assertEqual(got["last"]["result"], "ok", got["last"])
        rows = [r for r in held["w"].db[COLLECTION].docs if r.get("record_type") == "model3d_lines"]
        self.looked = [r["looked"] for r in rows if r.get("looked")]                     # one row a set says that this reading looked, or could not
        return held["page"], [r for r in rows if not r.get("looked")]

    def test_the_rows_of_a_reading_are_stored_for_the_3d_view(self):
        page, rows = self.stored(lambda page: {"lines": [row(page)]})
        self.assertEqual([(r["page_id"], r["lines"][0]["size"], bool(r["project_id"])) for r in rows], [(page, "12x8", True)])
        self.assertEqual(self.looked, ["read"])

    def test_a_new_reading_replaces_the_old_row(self):
        _page, rows = self.stored(lambda page: {"lines": [row(page, ((5, 5), (6, 6)))]}, [row])
        self.assertEqual([r["lines"][0]["pts"] for r in rows], [[[5, 5], [6, 6]]])

    def test_a_sheet_that_could_not_be_read_keeps_its_row(self):
        _page, rows = self.stored(lambda page: {"lines": [row(page, lines=[], why_none="its lines could not be read", not_read=True)]}, [row])
        self.assertEqual([len(r["lines"]) for r in rows], [1])

    def test_a_step_that_fails_keeps_the_rows_and_the_reading_ends_well(self):
        def fails(_page):
            raise RuntimeError("the sleeve step broke")
        page, rows = self.stored(fails, [row, lambda _p: row("a page that left the set")])
        self.assertEqual([r["page_id"] for r in rows], [page])
        self.assertEqual(self.looked, ["failed"])


if __name__ == "__main__":
    unittest.main()
