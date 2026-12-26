"""A set with nothing counted says why, trade by trade, and never reads as
clean (lib.plan_empty, lib.plan_clash)."""
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "test")

from lib import plan_clash as C  # noqa: E402
from lib import plan_empty as E  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

UNNAMED = [{"page_number": 1}, {"page_number": 2}]
NAMED = [{"sheet_number": "Q-001", "sheet_title": "NOTES"}, {"sheet_number": "A-110", "sheet_title": "2ND FLOOR PLAN"},
         {"sheet_number": "S-120", "sheet_title": "2ND FLOOR FRAMING PLAN"},
         {"sheet_number": "P-130", "sheet_title": "ROOF PLUMBING PLAN"}]
EMPTY = {"checked": 0, "not_checked": 0, "left_out": [], "by_trade": [], "room_areas": []}


class TheTakeoff(unittest.TestCase):

    def test_every_trade_says_why(self):
        for pages in ([], UNNAMED, NAMED):
            out = E.takeoff_summary(EMPTY, pages)
            self.assertEqual([t["trade"] for t in out["by_trade"]], list(PL.TRADE_NAME.values()))
            for t in out["by_trade"]:
                self.assertRegex(t["text"], r": nothing counted - \w.+\.$")
                self.assertEqual(t["counted"], 0)

    def test_it_names_what_is_missing_and_what_was_read(self):
        text = " ".join(t["text"] for t in E.takeoff_summary(EMPTY, UNNAMED)["by_trade"])
        self.assertIn("2 of the 2 sheets print no sheet number", text)
        text = " ".join(t["text"] for t in E.takeoff_summary(EMPTY, NAMED, ["A-110: no wall legend"])["by_trade"])
        for want in ("A-110: no wall legend", "A-110", "S-120", "P-130", "no mechanical sheet"):
            self.assertIn(want, text)

    def test_a_takeoff_that_counted_something_is_untouched(self):
        for out in ({"checked": 3, "by_trade": []}, {"checked": 0, "by_trade": [{"trade": "Walls", "counted": 2}]}):
            self.assertIs(E.takeoff_summary(out, NAMED), out)


class TheModel(unittest.TestCase):

    def test_not_ready_says_why(self):
        got = E.model_answer({"status": "not_ready", "reason": "Filed set: no plan rows are stored for this track",
                               "tracks": []}, UNNAMED)
        self.assertTrue(got["reason"].startswith("Nothing could be built. Walls: no architectural floor plan"))
        levels = {"status": "not_ready", "reason": "Filed set: no level marks are printed"}
        self.assertIs(E.model_answer(levels, NAMED), levels)
        ready = {"status": "ready", "tracks": [1]}
        self.assertIs(E.model_answer(ready, NAMED), ready)


class TheClashList(unittest.TestCase):

    def answer(self, pages):
        res = C.check_gated([], [], pages)
        return C.route_payload(C.pass_rows(res, project_id="p", company_id="c",
                                           now=datetime(2030, 1, 1, tzinfo=timezone.utc)))

    def test_nothing_to_compare_is_never_clean(self):
        for pages in ([], UNNAMED, NAMED):
            got = self.answer(pages)
            self.assertEqual(got["status"], "not_ready")
            self.assertTrue(got["reason"].startswith("Nothing was compared, so this is not a clean result."))
            self.assertIn("Structure:", got["reason"])
            self.assertIn("Plumbing:", got["reason"])

    def test_the_roof_line_names_this_sets_sheets(self):
        roof = self.answer(NAMED)["not_checked"][0]["why"]
        self.assertIn("(P-130)", roof)
        self.assertNotIn("(P-", self.answer([])["not_checked"][0]["why"])

    def test_a_list_stored_before_the_counts_reads_as_before(self):
        rows = [{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "summary": {"flags": 0},
                 "computed_at": "2030-01-01"}]
        self.assertEqual(C.route_payload(rows)["status"], "ready")


if __name__ == "__main__":
    unittest.main()
