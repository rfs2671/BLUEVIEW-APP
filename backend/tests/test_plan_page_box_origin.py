"""A page whose box does not start at (0, 0): its title strip is found by
subtracting the origin, and a choice between printed ids is the model's."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class AnOffsetPageBoxMovesTheTitleStrip(unittest.TestCase):
    """AR.pdf's mediabox starts at (-1296, 864): every char is that far from the
    origin, so its title block sat 'below the page' in no edge strip."""

    def _layout(self, origin):
        ox, oy = origin or (0, 0)
        blocks = [
            {"bbox": [100 + ox, 400 + oy, 900 + ox, 700 + oy], "lines": ["NOTES", "SEE A-301.00"],
             "text": "NOTES\nSEE A-301.00"},
            {"bbox": [2450 + ox, 1500 + oy, 2580 + ox, 1560 + oy],
             "lines": ["DRAWING NAME:", "PROPOSED 1ST FLOOR PLAN SHEET"],
             "text": "DRAWING NAME:\nPROPOSED 1ST FLOOR PLAN SHEET"},
            {"bbox": [2450 + ox, 1600 + oy, 2580 + ox, 1640 + oy], "lines": ["A-101.00"],
             "text": "A-101.00"},
        ]
        L = {"width": 2592.0, "height": 1728.0, "blocks": blocks}
        if origin:
            L["origin"] = list(origin)
        return L

    def test_with_the_origin_it_is(self):
        from lib import plan_text as pt
        t = pt.title_region(self._layout((-1296.0, 864.0)))
        self.assertIn("A-101.00", t)
        self.assertNotIn("A-301.00", t)

    def test_a_page_at_the_origin_reads_as_before(self):
        from lib import plan_text as pt
        self.assertIn("A-101.00", pt.title_region(self._layout(None)))

    def test_strict_never_takes_the_first_of_two_ids(self):
        from lib import plan_text as pt
        ids = ["A-301.00", "A-101.00"]
        self.assertEqual(pt.validate_sheet_number(None, ids, [])[0], "A-301.00")      # today
        self.assertEqual(pt.validate_sheet_number_checked(None, ids, [], strict=True)[0], None)
        self.assertEqual(pt.validate_sheet_number_checked("A-101.00", ids, [], strict=True)[0],
                         "A-101.00")

    def test_strict_refuses_when_the_model_names_another_id(self):
        from lib import plan_text as pt
        self.assertEqual(pt.validate_sheet_number_checked("A-102.00", ["A-101.00"], [], strict=True)[0],
                         None)
        self.assertEqual(pt.validate_sheet_number_checked("2", ["A-101.00"], [], strict=True)[0],
                         "A-101.00")

    def test_strict_off_is_the_old_function(self):
        from lib import plan_text as pt
        self.assertEqual(pt.validate_sheet_number_checked("A-102.00", ["A-101.00"], []),
                         pt.validate_sheet_number("A-102.00", ["A-101.00"], []))


if __name__ == "__main__":
    unittest.main()
