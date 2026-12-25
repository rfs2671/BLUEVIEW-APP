"""NO SILENT UNDERCOUNT (operator 2026-12-21): Baily A-105 showed S36 = 43 confirmed with an empty refusal list while the
text layer prints 44. The 44th is a tag turned a quarter (btt) in a bathroom, between two long horizontal wall lines: the
table-row test (a long rule tight above AND below the word) fired on it, so the place was dropped from the printed
places, read as a table symbol, and never counted or refused.

A table entry is read left to right; a tag turned a quarter is not one. Synthetic drawings only (the repo is public)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as O  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402
import test_covered_tags_proof as T  # noqa: E402

CX, CY = 300.0, 200.0


def _rule(y, x0=200.0, x1=420.0):
    return T.line((x0, y), (x1, y), w=0.6)


def _page(turned=True, rules=True):
    """A vertical S36 pill between two long wall lines: the shape of Baily's bathroom tag."""
    d = T.pill(CX, CY, visible=True)
    if rules:
        d += [_rule(CY - 7.0), _rule(CY + 7.0), _rule(CY - 14.0), _rule(CY + 14.0)]
    d_ = "btt" if turned else "ltr"
    ws = [("S", CX - 3, CY + 1, CX + 3, CY + 6, d_), ("36", CX - 3, CY - 8, CX + 3, CY, d_)]
    return SimpleNamespace(drawings=d, directed_word_boxes=ws, _box=(0, 0, 800, 600), width=800.0, height=600.0)


class ATurnedTagIsNotATableRow(unittest.TestCase):
    def test_the_turned_tag_between_two_wall_lines_is_a_printed_place(self):
        got = pts.printed_places(_page(), ["S36"])
        self.assertEqual(len(got.get("S36", [])), 1, got)

    def test_the_turned_tag_is_not_flagged_as_a_table_symbol(self):
        s = [x for x in pts.tag_symbols(_page())["symbols"] if x["text"] == "S36"]
        self.assertEqual(len(s), 1)
        self.assertFalse(s[0]["table"], "a tag turned a quarter was read as a table row")

    def test_a_tag_read_left_to_right_in_a_proven_schedule_is_still_a_table_row(self):
        # a RULED schedule grid (TAG head in the first cell, three rules down the column, a vertical rule each side)
        page = _page(turned=False, rules=False)
        ys = [CY - 40.0, CY - 20.0, CY - 7.0, CY + 7.0, CY + 14.0]
        page.drawings = list(page.drawings) + [_rule(y) for y in ys] + [
            T.line((x, ys[0]), (x, ys[-1]), w=0.6) for x in (220.0, 380.0)]
        # (a schedule lists several DISTINCT marks, each with a size beside it: the reader's own reading of the column)
        page.directed_word_boxes = list(page.directed_word_boxes) + [
            ("TAG", CX - 8, CY - 34, CX + 8, CY - 26, "ltr"),
            ("E36", CX - 8, CY - 16, CX + 8, CY - 11, "ltr"), ("3070", CX + 30, CY - 16, CX + 50, CY - 11, "ltr"),
            ("B36", CX - 8, CY + 8.5, CX + 8, CY + 12.5, "ltr"), ("3070", CX + 30, CY + 8.5, CX + 50, CY + 12.5, "ltr"),
            ("3070", CX + 30, CY - 3, CX + 50, CY + 3, "ltr")]
        got = pts.printed_places(page, ["S36"])
        self.assertEqual(len(got.get("S36", [])), 1, "a schedule's row is a census place: asked about, never dropped")
        regions = pts.proven_schedule_regions(page)
        self.assertTrue(pts.table_place(("S36", CX - 8, CY - 3, CX + 8, CY + 3, "ltr"), regions), "but it is flagged table-like")

    def test_a_turned_tag_with_no_symbol_is_unseated_so_the_count_is_refused(self):
        page = _page()
        page.drawings = [d for d in page.drawings if d["rect"][2] - d["rect"][0] > 50]      # only the two rules: no outline
        got = pts.unseated_labels(page, [], ["S36"])
        self.assertEqual(len(got.get("S36", [])), 1, got)

    def test_a_symbol_flagged_as_table_does_not_account_for_a_place_that_is_not_in_a_table(self):
        """the guard holds whichever proof fails: a table-flagged symbol under a word that is NOT a table row is not an
        accounted-for place"""
        page = _page()
        sym = {"text": "S36", "x": CX, "y": CY, "box": (CX - 4, CY - 9.5, CX + 4, CY + 9.5), "shape": "rect", "table": True}
        got = pts.unseated_labels(page, [sym], ["S36"])
        self.assertEqual(len(got.get("S36", [])), 1, got)


class TheCountIsNeverConfirmedShortOfThePrintedPlaces(unittest.TestCase):
    """The guard holds whichever proof fails: a listed mark's printed places (standalone words, table rows excluded by the
    real detector) outnumbering its counted places refuses the count, never confirms it."""

    def _page(self, extra_drawings, extra_words):
        d = T.pill(100, 100) + extra_drawings
        ws = [("S", 97, 101, 103, 106, "btt"), ("36", 97, 92, 103, 100, "btt")] + extra_words
        return T.FakePage(d, ws)

    def test_a_turned_tag_between_wall_lines_is_counted_not_dropped(self):
        page = self._page(T.pill(CX, CY) + [_rule(CY - 7.0), _rule(CY + 7.0), _rule(CY - 14.0), _rule(CY + 14.0)],
                          [("S", CX - 3, CY + 1, CX + 3, CY + 6, "btt"), ("36", CX - 3, CY - 8, CX + 3, CY, "btt")])
        got = T._run(page)
        self.assertEqual(len(got["records"]["DOOR SCHEDULE"]), 2, "the printed number is 2: a short count was left as confirmed")
        self.assertEqual(got["count_refused"], [])

    def test_a_tag_misflagged_as_a_table_row_with_no_other_words_refuses_the_count(self):
        """read as a table symbol (tile lines above and below), the word 'in a table' by the detector, no neighbours in its
        row: it is a tag the plan prints, so it can neither be counted nor ignored"""
        ws = [("S36", CX - 8, CY - 3, CX + 8, CY + 3, "ltr")]
        page = self._page([_rule(CY - 5.0), _rule(CY + 5.0)], ws)
        page._tag_symbols_cache = {"why": None, "symbols": [
            {"text": "S36", "x": 100, "y": 100, "box": (96, 90.5, 104, 109.5), "shape": "rect", "table": False},
            {"text": "S36", "x": CX, "y": CY, "box": (CX - 10, CY - 4, CX + 10, CY + 4), "shape": "rect", "table": True}]}
        got = T._run(page)
        self.assertEqual([r["tag"] for r in got["count_refused"]], ["S36"], got["count_refused"])


if __name__ == "__main__":
    unittest.main()
