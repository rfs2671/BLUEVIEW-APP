"""Roy 2026-12-21 (every mark, listed or not): a text-layer word that is exactly the mark counts as a read tag even when no
outline is read, when ALL hold: it stands on its own (not in a sentence or note), its own size label (the schedule's size,
rotated labels included) is near, it is in no table / legend / title block / grid, and no other tag claims that label.
The outline is supporting evidence, not required. The strict door check stays only for places with no such word.

Synthetic drawings only (the repo is public)."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_covered_tags_proof as T  # noqa: E402

CX, CY = T.PLACE


def _page(extra_words, drawings=()):
    """one clean tag read elsewhere on the sheet, and a word at PLACE with NO outline drawn at all"""
    d = T.pill(100, 100) + list(drawings)
    ws = [("S", 97, 101, 103, 106, "btt"), ("36", 97, 92, 103, 100, "btt")] + list(extra_words)
    return T.FakePage(d, ws)


def _tag_words(cx=CX, cy=CY, d="btt"):
    return [("S", cx - 3, cy + 1, cx + 3, cy + 6, d), ("36", cx - 3, cy - 8, cx + 3, cy, d)]


def _label(cx=CX, cy=CY, size=(36, 84), turned=False):
    if turned:                                         # printed up the page, to the left of the tag (Baily's bathroom door)
        return [(f'{size[0]}"', cx - 14, cy + 4, cx - 8, cy + 14, "btt"), ("x", cx - 14, cy - 2, cx - 8, cy + 2, "btt"),
                (f'{size[1]}"', cx - 14, cy - 10, cx - 8, cy - 2, "btt")]
    return T.words(cx, cy, size=size)[2:]


class AListedMarkCountsFromItsWord(unittest.TestCase):
    def _run(self, words, drawings=()):
        return T._run(_page(words, drawings))

    def test_a_word_with_its_label_and_no_outline_counts(self):
        got = self._run(_tag_words() + _label())
        self.assertEqual(len(got["records"]["DOOR SCHEDULE"]), 2, got["count_refused"])
        self.assertEqual(got["count_refused"], [])

    def test_a_turned_label_counts_too(self):
        got = self._run(_tag_words() + _label(turned=True))
        self.assertEqual(len(got["records"]["DOOR SCHEDULE"]), 2, got["count_refused"])

    def test_see_s36_inside_a_note_does_not_count(self):
        got = self._run(_tag_words() + _label() + [("SEE", CX - 3, CY + 8, CX + 3, CY + 20, "btt")])
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"])

    def test_a_word_with_no_size_label_does_not_count(self):
        got = self._run(_tag_words())
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"])

    def test_a_label_of_another_size_does_not_count(self):
        got = self._run(_tag_words() + _label(size=(30, 84)))
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"])

    def test_a_word_inside_a_table_does_not_count(self):
        rules = [T.line((CX - 60, CY - 5), (CX + 60, CY - 5), w=0.6), T.line((CX - 60, CY + 7), (CX + 60, CY + 7), w=0.6)]
        got = self._run([("S36", CX - 8, CY - 3, CX + 8, CY + 3, "ltr")] + _label(), rules)
        recs = got["records"]["DOOR SCHEDULE"]                       # the clean tag elsewhere is kept, never confirmed
        self.assertEqual([r["label_at"] for r in recs], [(100.0, 100.0)])
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"])

    def test_two_tags_fighting_over_one_label_do_not_count(self):
        q = (CX + 10, CY + 30)
        got = self._run(_tag_words() + _tag_words(*q) + _label())
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"], "two tags took one label and were counted")
        self.assertEqual([r["label_at"] for r in got["records"]["DOOR SCHEDULE"]], [(100.0, 100.0)])
        self.assertFalse(any(r.get("count_confirmed") for r in got["records"]["DOOR SCHEDULE"]))


if __name__ == "__main__":
    unittest.main()
