"""A page's own title block beats a drawing list printed on the same page.

Synthetic layouts only. The shape is the one measured on a real mechanical
set: sheet 1 prints a drawing list along its TOP edge (five decimal ids, each
with a 'n OF 12' place), and its real title block down the RIGHT edge carries
exactly one id. The strip with the most decimal ids won, and the id printed
just before a stray '1 OF 12' in that list was filed as the sheet's number.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_text as pt  # noqa: E402

W, H = 2592.0, 1728.0


def blk(text, x0, y0, x1=None, y1=None):
    return {"text": text, "bbox": [x0, y0, x1 or x0 + 100, y1 or y0 + 12]}


def own_title_block(sheet="X-100.00", place="PAGE 1 OF 12"):
    return [
        blk("DRAWING TITLE:", 2312, 1049),
        blk("SOME PLAN TITLE", 2326, 1078),
        blk(f"{sheet}\nDRAWING NO:", 2312, 1589),
        blk("DOB JOB NO:", 2312, 1556),
        blk("SCALE:", 2313, 1484),
        blk("ADDRESS:", 2313, 908),
        blk("ENGINEER'S SEAL AND SIGNATURE:", 2312, 191),
        blk(place, 2474, 1665),
    ]


def drawing_list_on_top(own="X-100.00"):
    return [
        blk("DRAWING #", 300, 20), blk(own, 300, 40), blk("NOTES AND DRAWING LIST", 400, 40),
        blk("X-200.00", 300, 60), blk("SPECIFICATIONS", 400, 60),
        blk("DRAWING LIST\n1 OF 12", 300, 80),
        blk("X-300.00", 300, 100), blk("1ST FLOOR\n2 OF 12", 400, 100),
        blk("X-302.00", 300, 120), blk("X-301.00", 300, 140),
    ]


def layout(blocks):
    return {"width": W, "height": H, "blocks": blocks, "text": ""}


class OwnTitleBlockBeatsTheDrawingList(unittest.TestCase):

    def test_the_title_block_strip_wins_over_a_list_that_lists_this_sheet(self):
        t = pt.title_region(layout(own_title_block() + drawing_list_on_top()))
        self.assertEqual(pt.sheet_ids(t), ["X-100.00"])

    def test_the_number_is_the_own_one_not_the_id_before_the_stray_place(self):
        t = pt.title_region(layout(own_title_block() + drawing_list_on_top()))
        n, flag = pt.validate_sheet_number(None, pt.sheet_ids(t), [], None,
                                           pt.sheet_position(t), t)
        self.assertEqual(n, "X-100.00")

    def test_a_model_reading_of_the_own_id_is_not_flagged_corrected(self):
        t = pt.title_region(layout(own_title_block() + drawing_list_on_top()))
        n, flag = pt.validate_sheet_number("X-100.00", pt.sheet_ids(t), [], None,
                                           pt.sheet_position(t), t)
        self.assertEqual((n, flag), ("X-100.00", None))

    def test_a_list_printed_along_the_bottom_edge_loses_too(self):
        lst = [dict(b, bbox=[b["bbox"][0], 1500 + i * 12, b["bbox"][2], 1512 + i * 12])
               for i, b in enumerate(drawing_list_on_top())]
        lst = [dict(b, bbox=[b["bbox"][0] - 2000, b["bbox"][1], b["bbox"][2] - 2000, b["bbox"][3]])
               if b["bbox"][0] > 2000 else b for b in lst]
        t = pt.title_region(layout(own_title_block() + lst))
        self.assertEqual(pt.sheet_ids(t), ["X-100.00"])


class TheOldBehaviourIsKept(unittest.TestCase):

    def test_a_list_that_does_not_name_the_title_blocks_id_is_not_trusted_to_lose(self):
        # the single id on the right is not in the list: nothing says the list
        # is a list OF this set, so the old scoring stands.
        t = pt.title_region(layout(own_title_block("Y-900.00") + drawing_list_on_top()))
        self.assertIn("X-200.00", pt.sheet_ids(t))

    def test_a_strip_without_title_block_captions_does_not_displace_the_winner(self):
        bare = [blk("X-100.00", 2312, 1589), blk("1 OF 12", 2474, 1665)]
        t = pt.title_region(layout(bare + drawing_list_on_top()))
        self.assertIn("X-200.00", pt.sheet_ids(t))

    def test_a_title_block_with_two_decimal_ids_is_not_displaced(self):
        tb = own_title_block() + [blk("X-200.00", 2400, 1600)]
        t = pt.title_region(layout(tb + drawing_list_on_top()))
        self.assertIn("X-300.00", pt.sheet_ids(t))

    def test_a_page_with_only_a_title_block_reads_as_before(self):
        t = pt.title_region(layout(own_title_block()))
        self.assertEqual(pt.sheet_ids(t), ["X-100.00"])


if __name__ == "__main__":
    unittest.main()
