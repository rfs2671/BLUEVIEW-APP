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

    def test_a_covered_place_beside_two_parallel_lines_and_a_size_label_stays_unproven(self):
        page, _ws = T.scene(visible=False, walls=False)           # the outline is half hidden, the "door" is on no wall
        with mock.patch.object(U.pcov, "reference_size", return_value=(19.0, 8.0)):
            r = _prove(page, [])
        self.assertIsNotNone(r["why"], r)
        self.assertEqual(r["proven"], 0)


if __name__ == "__main__":
    unittest.main()
