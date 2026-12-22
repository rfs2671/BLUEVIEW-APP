"""Every entry of a pair's `skipped` list carries `box` [x0,y0,x1,y1] (the structural sheet's coordinates) and `size_in`
[w,h] inches at the drawing's verified scale, or None when the scale is not verified. Nothing else about an entry changes.
All drawings are synthetic (the repo is public)."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from lib import plan_structural as ST
from lib import plan_structural_concrete as SC
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import (
    PPI, FakePage, Typical, below_box, column_at, rect_path, speckle)


class SkippedEntries(unittest.TestCase):
    def test_an_outline_neither_column_nor_wall_carries_box_and_size(self):
        w, h = 36 * PPI, 152 * PPI
        d = [rect_path(100, 100, 100 + w, 100 + h)] + speckle(100, 100, 100 + w, 100 + h, 30)
        k = SC.read_concrete(FakePage(d))["skipped"][0]
        self.assertEqual(k["box"], [100.0, 100.0, round(100 + w, 1), round(100 + h, 1)])
        self.assertEqual(k["size_in"], [36.0, 152.0])

    def test_a_member_dropped_for_standing_inside_another_carries_box_and_size(self):
        wall = (100.0, 100.0, 100.0 + 164 * PPI, 100.0 + 10 * PPI)
        band = (100.0, 99.0, 100.0 + 567 * PPI, 99.0 + 12 * PPI)
        d = [rect_path(*band)] + speckle(*band, 40) + [rect_path(*wall)] + speckle(*wall, 20)
        k = [k for k in SC.read_concrete(FakePage(d))["skipped"] if "inside a column or wall" in k["why"]][0]
        self.assertEqual(k["size_in"], [164.0, 10.0])
        self.assertEqual(len(k["box"]), 4)

    def test_without_a_verified_scale_size_is_none_never_a_guess(self):
        k = SC.read_concrete(FakePage(column_at(100, 100), words=[]))["skipped"][0]
        self.assertIn("no single scale", k["why"])
        self.assertIsNone(k["size_in"])
        self.assertEqual(len(k["box"]), 4)

    def test_the_below_slab_drop_in_the_pair_summary_carries_them_too(self):
        res = Typical_RunTrack()._two_floors(upper_extra=below_box(300.0, 300.0, 164 * PPI, 10 * PPI), lower_extra=[])
        sk = [p for p in res["summary"]["pairs"] if p["level"] == "FLOOR_4"][0]["skipped"]
        k = [k for k in sk if "does not draw it solid" in k["why"]][0]
        self.assertEqual(len(k["box"]), 4)
        self.assertEqual(k["size_in"], [164.0, 10.0])

    def test_every_entry_of_every_pair_has_both_keys(self):
        res = Typical_RunTrack()._two_floors(upper_extra=below_box(300.0, 300.0, 164 * PPI, 10 * PPI), lower_extra=[])
        for p in res["summary"]["pairs"]:
            for k in p.get("skipped") or []:
                self.assertIn("box", k)
                self.assertIn("size_in", k)


def Typical_RunTrack():
    from tests.test_a_concrete_frame_is_read_from_its_own_geometry import RunTrack
    return RunTrack()


if __name__ == "__main__":
    unittest.main()
