"""Seals (a drawn door, opening or window closes a gap for the room-area test only) and schedule cells that are not rooms.

Synthetic drawings only. A seal never proves a wall by itself: the room it closes must still measure its PRINTED area to 2%.
Run alone: python -m pytest tests/test_walls_seal.py
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_walls_rooms as R  # noqa: E402
from lib import plan_walls_seal as S  # noqa: E402

PPI = 1.5


def room_grid(gap=None):
    """A 10 x 12 ft room walled in 6" rectangles; `gap` = (y0, y1) cut out of the right wall (a window or door)."""
    g = R.Grid((0.0, 0.0, 1200.0, 1200.0))
    for r in [(100, 100, 109, 334), (100, 100, 298, 109), (100, 325, 298, 334)]:
        g.rect(r)
    if gap is None:
        g.rect((289, 100, 298, 334))
    else:
        g.rect((289, 100, 298, gap[0]))
        g.rect((289, gap[1], 298, 334))
    return g


def label(name, value, at=(200.0, 220.0)):
    return SimpleNamespace(name=name, value=value, at=at, box=(at[0] - 5, at[1] - 3, at[0] + 5, at[1] + 3))


def measure(grid, labels, extra=()):
    pr = {"labels": labels, "rows": [], "oracle": labels, "single": []}
    with mock.patch.object(R, "printed_rooms", return_value=pr):
        return R.measure([], grid, [], PPI, extra_segments=list(extra))


WIN_GAP = (180, 245)            # 65 pt = 58 in
WIN_SEAL = [((293.5, 180.0), (293.5, 245.0), 9.0)]


class SealsCloseTheRoomNotTheWall(unittest.TestCase):
    def test_a_window_gap_leaves_the_room_open_without_a_seal(self):
        row = measure(room_grid(WIN_GAP), [label("BEDROOM", 120.0)])["rooms"][0]
        self.assertEqual(row["status"], "open", row)

    def test_a_window_found_in_the_gap_closes_it_and_the_room_matches(self):
        row = measure(room_grid(WIN_GAP), [label("BEDROOM", 120.0)], WIN_SEAL)["rooms"][0]
        self.assertEqual(row["status"], "matched", row)

    def test_a_seal_does_not_make_a_wrong_room_match(self):
        row = measure(room_grid(WIN_GAP), [label("BEDROOM", 140.0)], WIN_SEAL)["rooms"][0]
        self.assertEqual(row["status"], "disagrees", row)

    def test_a_seal_in_the_wrong_place_leaves_the_gap_open(self):
        away = [((293.5, 100.0), (293.5, 160.0), 9.0)]       # a seal that does not cover the gap
        row = measure(room_grid(WIN_GAP), [label("BEDROOM", 120.0)], away)["rooms"][0]
        self.assertEqual(row["status"], "open", row)

    def test_a_missing_wall_with_nothing_drawn_is_not_sealed(self):
        g = R.Grid((0.0, 0.0, 1200.0, 1200.0))
        for r in [(100, 100, 109, 334), (100, 100, 298, 109), (100, 325, 298, 334)]:
            g.rect(r)
        with mock.patch.object(S, "_find", return_value={"doors": [], "openings": [], "windows": []}):
            segs = S.seal_segments([], [], PPI)["segments"]
        self.assertEqual(segs, [])
        row = measure(g, [label("BEDROOM", 120.0)], segs)["rooms"][0]
        self.assertEqual(row["status"], "open", row)


class SealSegments(unittest.TestCase):
    def found(self, **kw):
        d = {"axis": "v", "c": 293.5, "a0": 180.0, "a1": 245.0, "t": 9.0, "frame_deg": 0.0}
        d.update(kw)
        return d

    def seal(self, doors=(), openings=(), windows=()):
        with mock.patch.object(S, "_find", return_value={"doors": list(doors), "openings": list(openings), "windows": list(windows)}), \
                mock.patch.object(S, "SEAL_KINDS", ("door", "opening", "window")):
            return S.seal_segments([], [], PPI)

    def test_doors_openings_and_windows_become_segments_across_their_gap(self):
        got = self.seal(doors=[self.found()], windows=[self.found(a0=300.0, a1=360.0)])
        self.assertEqual([i["kind"] for i in got["items"]], ["door", "window"])
        self.assertEqual(got["segments"][0], ((293.5, 180.0), (293.5, 245.0), 9.0))

    def test_a_gap_wider_than_any_door_or_window_is_not_sealed(self):
        got = self.seal(windows=[self.found(a0=0.0, a1=400.0)])      # 355 in
        self.assertEqual(got["segments"], [])

    def test_a_door_read_in_a_turned_frame_is_left_to_its_own_frame(self):
        self.assertEqual(self.seal(doors=[self.found(frame_deg=4.0)])["segments"], [])

    def test_a_seal_carries_no_wall_length(self):
        got = self.seal(doors=[self.found()])
        self.assertTrue(all(set(i) == {"kind", "axis", "c", "a0", "a1", "t", "width_in"} for i in got["items"]))


class OnlyWindowsAreSealedByDefault(unittest.TestCase):
    def test_a_door_found_in_a_gap_is_not_sealed_by_default(self):
        d = {"axis": "v", "c": 293.5, "a0": 180.0, "a1": 245.0, "t": 9.0, "frame_deg": 0.0}
        with mock.patch.object(S, "_find", return_value={"doors": [d], "openings": [d], "windows": [d]}):
            got = S.seal_segments([], [], PPI)
        self.assertEqual([i["kind"] for i in got["items"]], ["window"])


class ScheduleCellsAreNotRooms(unittest.TestCase):
    def test_a_window_area_cell_is_not_a_room_name(self):
        for t in ("12.52 SF", "117 SF", "25.00", "TOTAL WINDOW", "WINDOW AREA"):
            self.assertTrue(R.is_figure_name(t), t)

    def test_a_room_name_is_one(self):
        for t in ("BEDROOM #1", "LIVING RM / KITCHEN", "WINDOW SEAT", "CLOSET", ""):
            self.assertFalse(R.is_figure_name(t), t)


if __name__ == "__main__":
    unittest.main()
