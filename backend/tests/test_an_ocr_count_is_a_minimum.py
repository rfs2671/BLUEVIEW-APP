"""A COUNT READ BY OCR IS "AT LEAST N", NEVER A BARE N (Legion OCR lane, 2026-12-15).

An unread tag symbol is never counted, so a figure that rests on OCR-read tags
(payload.count_basis == "tag_symbol_ocr") is a floor of the true count. A
contractor who reads "W3: 5" orders 5. Every user-facing output of such a row
says "at least": the takeoff line's sentence and check, the plain page's item
name and its checked column, and the same rows in takeoff.xlsx. The quantity is
unchanged; only the wording and the flag change."""
import io
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402
import test_a_takeoff_line_is_one_the_gate_binds as T5  # noqa: E402


def _world(ocr: bool):
    recs = [dict(r, payload=dict(r["payload"])) if isinstance(r.get("payload"), dict) else dict(r)
            for r in T5._world()]
    if ocr:
        for r in recs:
            if r.get("record_type") == "glyph" and isinstance(r.get("payload"), dict) \
                    and re.search(r"DOOR|WINDOW", str(r["payload"].get("family") or r.get("family") or ""), re.I):
                r["payload"]["count_basis"] = "tag_symbol_ocr"
    return recs


def _doors(t):
    return [ln for ln in t.lines if ln.trade == X.DOORS_WINDOWS]


class AnOcrCountSaysAtLeast(unittest.TestCase):
    def setUp(self):
        self.plain_t = X.build(_world(False), T5.AREAS, T5.SOURCES, [])
        self.ocr_t = X.build(_world(True), T5.AREAS, T5.SOURCES, [])

    def test_there_are_door_lines_to_judge(self):
        self.assertTrue(_doors(self.plain_t), "the fixture carries no door/window line")
        self.assertEqual([l.qty for l in _doors(self.plain_t)], [l.qty for l in _doors(self.ocr_t)],
                         "quantities must not change")

    def test_the_line_says_at_least_and_why(self):
        for ln in _doors(self.ocr_t):
            self.assertTrue(ln.minimum)
            self.assertIn("at least", ln.sentence)
            self.assertIn("could not be read", ln.check)
        for ln in _doors(self.plain_t):
            self.assertFalse(ln.minimum)
            self.assertNotIn("at least", ln.sentence)

    def test_the_plain_page_does_not_show_a_bare_number(self):
        rows = [r for r in PL.plain(self.ocr_t).rows if r.trade == "Doors and windows"]
        self.assertTrue(rows)
        for r in rows:
            self.assertIn("(at least)", r.what)
            self.assertFalse(r.checked)
            self.assertIn("could not be read", r.checked_text)
        for r in PL.plain(self.plain_t).rows:
            self.assertNotIn("(at least)", r.what)

    def test_the_workbook_says_it_too(self):
        wb = load_workbook(io.BytesIO(X.write(self.ocr_t, project_name="p", generated="2026-12-15")))
        text = " ".join(str(c) for ws in wb for row in ws.iter_rows(values_only=True) for c in row if c)
        self.assertIn("(at least)", text)
        self.assertIn("could not be read", text)


if __name__ == "__main__":
    unittest.main()
