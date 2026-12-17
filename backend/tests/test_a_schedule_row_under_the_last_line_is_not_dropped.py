"""A SCHEDULE ROW UNDER THE LAST RULED LINE IS NOT DROPPED, AND A MISSING ONE IS NAMED.

Baily's M-600.00 PTAC schedule prints four rows - PTAC-7 134, PTAC-9 8,
PTAC-12 56, PTAC-15 45 - and the table finder returned three: the table's last
ruled line is drawn at y 310.12, the PTAC-15 label starts at y 310.07, and the
row has no line under it. 45 units vanished with nothing said.

  - a row under the last line whose first cell is an identifier of the same
    shape as the rows above is read (plan_text.extend_open_bottom_rows);
  - NOTES under the table is no row;
  - an identifier printed down the schedule's first column that is in no row is
    stored on the schedule (missing_ids) and becomes a set-health item naming it
    (schedule_identifier_not_in_rows), never silence.

Synthetic PDFs only: no drawing content.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import fitz  # noqa: E402

from lib import plan_text as T  # noqa: E402
from lib import plan_set_health as H  # noqa: E402

COLS = (50, 130, 190, 300)


def _pdf(rows, ruled_rows, gap_after=None):
    """A page with a ruled grid of `ruled_rows` body rows (each 30pt) under a header, then the
    rest of `rows` printed under the last line with no rule. `gap_after`: an extra gap (pt)
    before the unruled rows."""
    doc = fitz.open()
    pg = doc.new_page(width=612, height=792)
    top, h = 100.0, 30.0
    bottom = top + h * (1 + ruled_rows)
    for k in range(ruled_rows + 2):
        y = top + h * k
        pg.draw_line((COLS[0], y), (COLS[-1], y))
    for x in COLS:
        pg.draw_line((x, top), (x, bottom))
    pg.insert_text((COLS[0] + 3, top + 18), "TAG", fontsize=9)
    pg.insert_text((COLS[1] + 3, top + 18), "QTY", fontsize=9)
    pg.insert_text((COLS[2] + 3, top + 18), "SERVICE", fontsize=9)
    y = top + h
    for k, (tag, qty, svc) in enumerate(rows):
        if k >= ruled_rows and k == ruled_rows and gap_after:
            y += gap_after
        pg.insert_text((COLS[0] + 3, y + 18), tag, fontsize=9)
        pg.insert_text((COLS[1] + 3, y + 18), qty, fontsize=9)
        pg.insert_text((COLS[2] + 3, y + 18), svc, fontsize=9)
        y += h
    pg.insert_text((COLS[0] + 3, y + 40), "NOTES:", fontsize=9)
    path = os.path.join(tempfile.mkdtemp(), "sched.pdf")
    doc.save(path)
    doc.close()
    return path


ROWS = [("PTAC-7", "134", "APARTMENT"), ("PTAC-9", "8", "APARTMENT"),
        ("PTAC-12", "56", "APARTMENT"), ("PTAC-15", "45", "APARTMENT")]


def _schedule(path):
    L = T.page_layout_at(path, 1)
    got = [s for s in T.schedules_from_tables(L["tables"], L["width"], L["height"])]
    return L, got


class ARowUnderTheLastLineIsRead(unittest.TestCase):

    def test_the_fourth_row_is_in_the_rows(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=3))
        (s,) = got
        self.assertEqual([r[0] for r in s["rows"]], ["PTAC-7", "PTAC-9", "PTAC-12", "PTAC-15"])
        self.assertEqual([r[1] for r in s["rows"]], ["134", "8", "56", "45"])
        self.assertNotIn("missing_ids", s)

    def test_the_table_box_reaches_the_last_row(self):
        L, _got = _schedule(_pdf(ROWS, ruled_rows=3))
        self.assertGreater(L["tables"][0]["bbox"][3], 100 + 30 * 4)

    def test_notes_under_the_table_is_no_row(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=3))
        self.assertNotIn("NOTES", " ".join(c for r in got[0]["rows"] for c in r))

    def test_a_fully_ruled_table_is_read_as_before(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=4))
        (s,) = got
        self.assertEqual(len(s["rows"]), 4)
        self.assertNotIn("missing_ids", s)

    def test_two_rows_under_the_line_are_both_read(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=2))
        self.assertEqual([r[0] for r in got[0]["rows"]], ["PTAC-7", "PTAC-9", "PTAC-12", "PTAC-15"])


class AnIdentifierTheRowsLackIsNamed(unittest.TestCase):

    def test_a_row_the_finder_cannot_reach_is_stored_as_missing(self):
        # a gap of 60pt under the last line: no row follows it, but the label is printed in the column
        _L, got = _schedule(_pdf(ROWS, ruled_rows=3, gap_after=60))
        (s,) = got
        self.assertEqual([r[0] for r in s["rows"]], ["PTAC-7", "PTAC-9", "PTAC-12"])
        self.assertEqual(s["missing_ids"], ["PTAC-15"])

    def test_the_set_health_names_it(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=3, gap_after=60))
        items = H.schedule_rows_missing([dict(got[0], sheet_number="M-600.00")])
        (it,) = items
        self.assertEqual((it["kind"], it["subject"], it["sheet"]),
                         (H.SCHEDULE_ROW_MISSING, "PTAC-15", "M-600.00"))
        self.assertIn("PTAC-15", it["detail"])
        self.assertIn("missing", it["detail"])

    def test_a_complete_schedule_says_nothing(self):
        _L, got = _schedule(_pdf(ROWS, ruled_rows=3))
        self.assertEqual(H.schedule_rows_missing([dict(got[0], sheet_number="M-600.00")]), [])

    def test_the_item_reaches_the_pass_health(self):
        import server
        sched = [{"name": "PTAC HEAT PUMP SCHEDULE", "columns": ["TAG", "QTY"], "rows": [["PTAC-7", "1"]],
                  "tier": "table_finder", "sheet_number": "M-600.00", "missing_ids": ["PTAC-15"]}]
        items = server._glyph_set_health([], [], sched, {})
        self.assertIn(("schedule_identifier_not_in_rows", "PTAC-15"),
                      [(i["kind"], i["subject"]) for i in items])


if __name__ == "__main__":
    unittest.main()
