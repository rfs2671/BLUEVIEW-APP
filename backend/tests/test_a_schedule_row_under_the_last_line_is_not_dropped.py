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

from lib import plan_text as T  # noqa: E402
from lib import plan_set_health as H  # noqa: E402

COLS = (50, 130, 190, 300)


def _raw_pdf(ops):
    """A one-page 612x792 PDF written by hand (no PDF library: CI has none that draws).
    `ops` are content-stream operators in top-down coordinates (y from the top)."""
    body = "\n".join(ops).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    path = os.path.join(tempfile.mkdtemp(), "sched.pdf")
    with open(path, "wb") as fh:
        fh.write(out)
    return path


def _pdf(rows, ruled_rows, gap_after=None):
    """A page with a ruled grid of `ruled_rows` body rows (each 30pt) under a header, then the
    rest of `rows` printed under the last line with no rule. `gap_after`: an extra gap (pt)
    before the unruled rows."""
    ops = []
    top, h = 100.0, 30.0
    bottom = top + h * (1 + ruled_rows)
    for k in range(ruled_rows + 2):
        y = 792 - (top + h * k)
        ops.append("%.1f %.1f m %.1f %.1f l S" % (COLS[0], y, COLS[-1], y))
    for x in COLS:
        ops.append("%.1f %.1f m %.1f %.1f l S" % (x, 792 - top, x, 792 - bottom))

    def text(x, y, t):
        ops.append("BT /F1 9 Tf %.1f %.1f Td (%s) Tj ET" % (x, 792 - y, t))
    text(COLS[0] + 3, top + 18, "TAG")
    text(COLS[1] + 3, top + 18, "QTY")
    text(COLS[2] + 3, top + 18, "SERVICE")
    y = top + h
    for k, (tag, qty, svc) in enumerate(rows):
        if k >= ruled_rows and k == ruled_rows and gap_after:
            y += gap_after
        text(COLS[0] + 3, y + 18, tag)
        text(COLS[1] + 3, y + 18, qty)
        text(COLS[2] + 3, y + 18, svc)
        y += h
    text(COLS[0] + 3, y + 40, "NOTES:")
    return _raw_pdf(ops)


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
        self.assertEqual([r[0] for r in got[0]["rows"]], ["PTAC-7", "PTAC-9", "PTAC-12", "PTAC-15"])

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
