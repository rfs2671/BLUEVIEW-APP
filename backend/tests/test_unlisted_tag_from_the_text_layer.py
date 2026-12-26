"""S18 (a tag no schedule lists) is counted from the TAG SYMBOLS the text layer and outline read, like every other mark;
door geometry is the fallback for a tag whose outline is covered, and that fallback is strict (the door reader must read
the door). Synthetic drawings only (the repo is public).

  * a read tag symbol (text + closed outline, not in a table or grid) counts with no door drawn at all;
  * a covered place (printed, no symbol) beside two parallel lines and a size label stays unproven;
  * a symbol that is a table row or a grid bubble (a legend, a schedule) never counts."""
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_tag_symbols as pts  # noqa: E402
from lib import plan_unlisted_tags as U  # noqa: E402
import test_covered_tags_proof as T  # noqa: E402

PLACE = T.PLACE


def _words():
    ws = T.words(*PLACE, size=(18, 84))
    return [("18" if w[0] == "36" else w[0],) + tuple(w[1:]) for w in ws]


def _sym(**kw):
    s = {"text": "S18", "x": PLACE[0], "y": PLACE[1], "box": (PLACE[0] - 4, PLACE[1] - 9.5, PLACE[0] + 4, PLACE[1] + 9.5),
         "shape": "rect", "table": False}
    s.update(kw)
    return s


def _prove(page, syms, boxes=None):
    with mock.patch.object(pts, "printed_places", return_value={"S18": [PLACE]}), \
            mock.patch.object(U.pcov, "page_ppi", return_value=T.PPI):
        return U.prove_page(page, syms, ["S18"], {"S36": (36.0, 84.0)}, boxes=boxes or _words(), cover_of=None)["S18"]


class TextLayerTagCounts(unittest.TestCase):
    def test_a_readable_tag_counts_with_no_door_drawn(self):
        page, _ws = T.scene(visible=True, door=False)
        r = _prove(page, [_sym()])
        self.assertIsNone(r["why"], r)
        self.assertEqual((r["printed"], r["proven"], r["size"]), (1, 1, (18.0, 84.0)))

    def test_a_readable_tag_with_no_size_printed_is_not_counted(self):
        page, _ws = T.scene(visible=True, door=False)
        r = _prove(page, [_sym()], boxes=[w for w in _words() if w[0] in ("S", "18")][:2])
        self.assertIsNotNone(r["why"])

    def test_a_table_row_or_grid_symbol_never_counts(self):
        for kw in ({"table": True}, {"grid": True}):
            page, _ws = T.scene(visible=True, door=False)
            r = _prove(page, [_sym(**kw)])
            self.assertIsNotNone(r["why"], (kw, r))
            self.assertEqual(r["proven"], 0)


def _prove_words(places, boxes, table_places=(), page=None):
    """prove_page on a page with NO outline and NO door at all: only the text layer speaks."""
    def printed(_page, marks, tables=False):
        return {"S18": [p for p in places if tables or p not in table_places]}
    with mock.patch.object(pts, "printed_places", side_effect=printed), \
            mock.patch.object(U.pcov, "page_ppi", return_value=T.PPI):
        return U.prove_page(page or T.Page([]), [], ["S18"], {"S36": (36.0, 84.0)}, boxes=boxes, cover_of=None)["S18"]


class TextLayerWordCounts(unittest.TestCase):
    """Roy 2026-12-21: a text-layer word that is exactly the mark counts as a tag when it stands on its own, its own size
    label is near, it is in no table, and no other tag claims that label. The outline is supporting evidence only."""

    def test_a_word_with_its_label_and_no_outline_counts(self):
        r = _prove_words([PLACE], _words())
        self.assertIsNone(r["why"], r)
        self.assertEqual((r["proven"], r["size"]), (1, (18.0, 84.0)))

    def test_see_s18_inside_a_note_does_not_count(self):
        ws = _words() + [("SEE", PLACE[0] - 3, PLACE[1] + 8, PLACE[0] + 3, PLACE[1] + 20, "btt")]
        r = _prove_words([PLACE], ws)
        self.assertIsNotNone(r["why"], r)

    def test_a_word_with_no_size_label_does_not_count(self):
        r = _prove_words([PLACE], [w for w in _words() if w[0] in ("S", "18") and w[5] == "btt"])
        self.assertIsNotNone(r["why"], r)

    def test_a_word_inside_a_table_does_not_count(self):
        r = _prove_words([PLACE], _words(), table_places=[PLACE])
        self.assertIsNotNone(r["why"], r)

    def test_a_place_the_word_rule_refuses_still_meets_the_strict_door_check(self):
        """A table-row place with only two parallel lines and a size label beside it: no word tag, no door the reader reads."""
        page, _ws = T.scene(visible=False, walls=False)
        with mock.patch.object(U.pcov, "reference_size", return_value=(19.0, 8.0)):
            r = _prove_words([PLACE], _words(), table_places=[PLACE], page=page)
        self.assertIsNotNone(r["why"], r)
        self.assertEqual(r["proven"], 0)

    def test_two_tags_fighting_over_one_label_do_not_count(self):
        q = (PLACE[0] + 10, PLACE[1] + 30)
        ws = _words() + [("S", q[0] - 3, q[1] + 1, q[0] + 3, q[1] + 6, "btt"), ("18", q[0] - 3, q[1] - 8, q[0] + 3, q[1], "btt")]
        r = _prove_words([PLACE, q], ws)
        self.assertIsNotNone(r["why"], r)
        self.assertEqual(r["proven"], 0)


if __name__ == "__main__":
    unittest.main()
