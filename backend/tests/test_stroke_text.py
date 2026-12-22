"""Text a drawing has OUTLINED (strokes, no text layer) is read only by exact shape, taught by other sheets, never guessed.
Synthetic plotter font: every character is a fixed polyline; nothing here is a drawing from a real project."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib import plan_deck_height as dh          # noqa: E402
from lib import plan_stroke_text as st          # noqa: E402

_R = random.Random(7)
FONT = {}
_used = set()
for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,:'\"-/":
    while True:
        pts = [(0.0, 0.0)] + [(float(_R.randint(0, 12)) / 2, float(_R.randint(0, 18)) / 2) for _ in range(3)] + [(6.0, 9.0)]
        k = tuple(pts)
        if k not in _used:
            _used.add(k)
            FONT[ch] = pts
            break
ADV, H = 8.0, 9.0


def draw(text, x, y):
    """Strokes of one row at (x, y): a space is one blank advance."""
    objs = []
    for i, ch in enumerate(text):
        if ch == " ":
            continue
        objs.append({"pts": [(x + i * ADV + px, y + py) for px, py in FONT[ch]]})
    return objs


NOTE = 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"'


def sheet(rows, dx=0.0, dy=0.0):
    out = []
    for n, (text, x) in enumerate(rows):
        out += draw(text, x + dx, 100.0 + n * 20 + dy)
    return st.strokes_of(out)


NOISE = ("GENERAL NOTES", 40.0)


def taught(*sheets):
    tpl = st.Templates()
    for name, dx, known in sheets:
        st.learn_from_sheet(tpl, name, sheet([NOISE, (NOTE, 40.0)], dx, dx / 3), known)
    return tpl


class ReadsOutlinedNotes(unittest.TestCase):
    def test_two_sheets_that_agree_teach_a_shape_and_a_third_sheet_reads_exactly(self):
        tpl = taught(("S-202", 0.0, [NOTE + " 1 S-202.00"]), ("S-203", 300.5, [NOTE]))
        got = st.read_rows(sheet([("OTHER", 10.0), (NOTE, 60.0)], 77.0, 5.5), tpl)
        notes = [g for g in got if g["text"] == NOTE]
        self.assertEqual(len(notes), 1)
        self.assertTrue(notes[0]["exact"])

    def test_one_teacher_gives_a_reading_that_is_not_exact(self):
        tpl = taught(("S-202", 0.0, [NOTE]))
        got = [g for g in st.read_rows(sheet([(NOTE, 40.0)]), tpl) if g["text"] == NOTE]
        self.assertEqual(len(got), 1)
        self.assertFalse(got[0]["exact"])

    def test_a_shape_nobody_named_is_not_read_never_guessed(self):
        tpl = taught(("S-202", 0.0, [NOTE]), ("S-203", 50.0, [NOTE]))
        got = st.read_rows(sheet([('SLAB THICKNESS AT FLOOR, U.O.N.: 9"', 40.0)]), tpl)
        self.assertEqual([g for g in got if g["text"].endswith('9"')], [])          # the 9 was never taught: the row is not read

    def test_sheets_that_name_one_shape_two_ways_leave_it_unnamed(self):
        a = ("S-202", 0.0, [NOTE])
        b = ("S-203", 50.0, [NOTE.replace("8", "6")])
        tpl = taught(a, b)
        got = [g for g in st.read_rows(sheet([(NOTE, 40.0)]), tpl) if g["text"].startswith("SLAB")]
        self.assertEqual(got, [])

    def test_a_teacher_string_that_does_not_fit_the_drawing_teaches_nothing(self):
        tpl = taught(("S-202", 0.0, ["SLAB THICKNESS AT FLOOR"]))                   # the drawn row has more glyphs
        self.assertEqual(len(tpl.seen), 0)

    def test_the_value_column_is_read_as_its_own_field(self):
        tpl = taught(("S-202", 0.0, [NOTE]), ("S-203", 50.0, [NOTE]))
        got = st.read_rows(sheet([(NOTE, 40.0)]), tpl)
        self.assertTrue(any(g["text"] == NOTE for g in got))


class TheNumberItReadsSettlesOnlyWhenExact(unittest.TestCase):
    PAGE = {"sheet_number": "S-204", "sheet_title": "5TH-7TH FLOOR FRAMING PLAN", "page_id": "p204", "page_number": 8,
            "file_id": "f1", "file_hash": "h1", "discipline": "ST"}

    def _fact(self, exact):
        recs = st.records_for([{"text": NOTE, "exact": exact, "box": (1, 2, 3, 4)}], self.PAGE)
        f = dh.slab_facts(recs)
        self.assertEqual(len(f), 1, f)
        return f[0]

    def test_an_exact_reading_is_proof_and_a_picture_grade_one_is_not(self):
        self.assertTrue(dh.is_proof(self._fact(True)))
        self.assertFalse(dh.is_proof(self._fact(False)))

    def test_a_glyph_row_never_counts_without_the_exact_flag_whatever_its_tier(self):
        f = dict(self._fact(True), glyph_exact=False)
        self.assertFalse(dh.is_proof(f))
        self.assertEqual(f["tier"], "registered_glyph")


if __name__ == "__main__":
    unittest.main()
