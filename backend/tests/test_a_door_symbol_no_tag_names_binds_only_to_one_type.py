"""Ruling 137/152: a door symbol no tag names is bound only to the ONE schedule
type its printed reading leaves; otherwise it stays unread and listed."""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_door_symbols as pds  # noqa: E402
from lib import plan_openings as popen  # noqa: E402


def door(x, y, hinge_right=True, r=54.0):
    """A door in a horizontal wall line y: two jamb boxes, the thin open leaf
    from the hinge going south, the quarter arc from the closed end."""
    j = 3.0
    left, right = x, x + r
    objs = [
        {"layer": "A-Door", "points": [(left + j, y), (left, y), (left, y + 7.5), (left + j, y + 7.5), (left + j, y)]},
        {"layer": "A-Door", "points": [(right - j, y + 7.5), (right, y + 7.5), (right, y), (right - j, y), (right - j, y + 7.5)]},
    ]
    if hinge_right:
        objs.append({"layer": "A-Door", "points": [(right, y), (right - j, y), (right - j, y + r), (right, y + r), (right, y)]})
        objs.append({"layer": "A-Door", "points": [(left, y), (left, y + r * 0.55), (right - r * 0.45, y + r), (right, y + r)]})
    return objs, [left - 1, y - 1, right + 1, y + r + 1]


SCHED = {"columns": [{"header": "NUMBER A"}, {"header": ""}, {"header": "NUMBER B"}, {"header": ""},
                     {"header": "NUMBER C"}, {"header": ""}],
         "rows": [["SIZE", "3'-0\" X 7'-0\"", "SIZE", "3'-0\" X 7'-0\"", "SIZE", "4'-0\" X 7'-0\""]]}


class Reader(unittest.TestCase):
    def test_the_leaf_hinge_and_swing_are_read(self):
        objs, box = door(100.0, 200.0)
        r = pds.read_symbol(objs, box)
        self.assertEqual(r["leaf_radius_pt"], 54.0)
        self.assertEqual(r["swing_toward"], "south")
        self.assertEqual(r["closed_leaf_runs"], "west")

    def test_no_leaf_is_no_reading(self):
        objs, box = door(100.0, 200.0, hinge_right=False)
        self.assertIsNone(pds.read_symbol(objs, box))

    def test_printed_widths_only(self):
        w = pds.schedule_widths(SCHED, ["A", "B", "C", "D"])
        self.assertEqual(w, {"A": 36.0, "B": 36.0, "C": 48.0, "D": None})


class Match(unittest.TestCase):
    W = {"A": 36.0, "B": 36.0, "C": 48.0, "D": None}

    def test_types_with_one_printed_size_are_not_told_apart(self):
        typ, keep, _ = pds.unique_type({"leaf_radius_pt": 54.0}, 1.5, self.W)
        self.assertIsNone(typ)
        self.assertEqual(keep, ["A", "B", "D"])      # D prints no width: never excluded

    def test_one_candidate_binds(self):
        typ, keep, _ = pds.unique_type({"leaf_radius_pt": 72.0}, 1.5, {"A": 36.0, "C": 48.0})
        self.assertEqual(typ, "C")

    def test_no_printed_scale_excludes_nothing(self):
        typ, keep, why = pds.unique_type({"leaf_radius_pt": 72.0}, None, {"A": 36.0, "C": 48.0})
        self.assertIsNone(typ)
        self.assertEqual(keep, ["A", "C"])
        self.assertIn("no printed scale", why)


class Floor(unittest.TestCase):
    def _page(self, objs):
        return types.SimpleNamespace()

    def test_an_untagged_symbol_binds_through_floor_records_only_when_unique(self):
        from lib import plan_scale, plan_sheet
        objs, box = door(100.0, 200.0, r=72.0)
        for o in objs:
            o["layer"] = "A-Door"
        old_sym, old_tags, old_scale = plan_sheet.symbol_objects, popen.read_tags, plan_scale.read_sheet
        vp = types.SimpleNamespace(verified=True, pt_per_in=1.5, borrowed=None, recorded=None,
                                   bbox=(0, 0, 1000, 1000))
        try:
            plan_sheet.symbol_objects = lambda page: objs
            popen.read_tags = lambda page: []
            plan_scale.read_sheet = lambda page: types.SimpleNamespace(viewports=[vp])
            fams = {"INTERIOR DOOR SCHEDULE": {"tags": ["A", "C"], "kind": "door",
                                               "widths": {"A": 36.0, "C": 48.0}}}
            got = popen.floor_records(self._page(objs), fams, units=None, unplaced_reason="x")
            recs = got["records"]["INTERIOR DOOR SCHEDULE"]
            self.assertEqual([(r["tag"], r["glyph_status"]) for r in recs], [("C", "resolved")])
            # the same symbol on a sheet with no printed scale stays unread
            vp.verified = False
            got = popen.floor_records(self._page(objs), fams, units=None, unplaced_reason="x")
            recs = got["records"]["INTERIOR DOOR SCHEDULE"]
            self.assertEqual([(r["tag"], r["glyph_status"]) for r in recs], [(None, "unread")])
        finally:
            plan_sheet.symbol_objects, popen.read_tags, plan_scale.read_sheet = old_sym, old_tags, old_scale


if __name__ == "__main__":
    unittest.main()
