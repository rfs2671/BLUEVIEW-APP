"""A PRINTED DIMENSION AND THE MEASURED RUN AGREE (2026-12-23, walls on any set; lib.plan_walls_dimcheck).

Where a plan prints a wall's dimension and the reader measured the same run, they agree within the drawing's tolerance.
On the reference set a demising wall printed 28'-4" was read as 12 + 16 ft with a gap counted nowhere: nothing said so.
This is the instrument that says so, on any set: a dimension agreeing with the scale, the counted walls on one line
standing on its two ends, their gross against the printed inches.

  * It must FAIL where the run is short (a gap counted nowhere), and say the run was read in pieces.
  * A gap a crossing counted wall stands in is that wall's square: the run agrees.
  * A dimension that disagrees with the scale is never used.

The real-drawing run over the four sets is a scratch report (the coordinator's table), not a gate.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_layer_is_named_or_asked as G  # noqa: E402

Q = G.Q
Y, T = 300.0, 6.0
DIM = "A-ANNO-DIMS"


class Page(G.Page):
    def __init__(self, drawings, boxes):
        super().__init__(drawings, [])
        self.directed_word_boxes = boxes


def dimension(x0, x1, y, text):
    """A dimension line at y from x0 to x1, a 45-degree tick at each end, extension lines up from the wall, the text
    above the line's middle."""
    tick = lambda x: G._seg(x - 2, y + 2, x + 2, y - 2)
    dr = G._draw(DIM, G._seg(x0 - 4, y, x1 + 4, y), tick(x0), tick(x1), G._seg(x0, Y + T * Q + 2, x0, y + 4),
                 G._seg(x1, Y + T * Q + 2, x1, y + 4))
    mid = (x0 + x1) / 2
    return dr, (text, mid - 14, y - 9, mid + 14, y - 1, "ltr")


def wall(x0, x1, t=T, y=Y):
    return G._draw("A-WALL", G._seg(x0, y, x1, y), G._seg(x0, y + t * Q, x1, y + t * Q))


def check(dr, boxes):
    from lib import plan_walls as pw
    from lib import plan_walls_dimcheck as dc
    sheet = G.Sheet(G.VP((0, 0, 2000, 1500)))
    page = Page(dr, boxes)
    res = pw.floor_walls(page, scale_sheet=sheet, widest_door_in=36.0, legend_thickest_in=12.0)
    return dc.compare(page, sheet, res)


L_IN = 28 * 12 + 4                                     # 28'-4"
X0 = 100.0
X1 = X0 + L_IN * Q


class APrintedDimensionAndTheMeasuredRun(unittest.TestCase):

    def test_one_wall_as_printed_agrees(self):
        d, b = dimension(X0, X1, Y + 60, '28\'-4"')
        got = check([wall(X0, X1), d], [b])
        self.assertEqual(len(got), 1, got)
        self.assertTrue(got[0]["agrees"], got)
        self.assertFalse(got[0]["split"])
        self.assertAlmostEqual(got[0]["measured_in"], L_IN, delta=0.6)

    def test_a_run_read_short_with_a_gap_counted_nowhere_disagrees_and_says_so(self):
        # the run broken 8" short of continuous: two walls, the gap between them counted by nothing
        gap0, gap1 = X0 + 12 * 12 * Q, X0 + (12 * 12 + 8) * Q
        d, b = dimension(X0, X1, Y + 60, '28\'-4"')
        got = check([wall(X0, gap0), wall(gap1, X1), d], [b])
        self.assertEqual(len(got), 1, got)
        self.assertFalse(got[0]["agrees"], got)
        self.assertTrue(got[0]["split"])
        self.assertAlmostEqual(got[0]["uncounted_gap_in"], 8.0, delta=0.6)
        self.assertAlmostEqual(got[0]["diff_in"], -8.0, delta=0.6)

    def test_a_gap_a_crossing_wall_stands_in_is_that_walls_square(self):
        gap0, gap1 = X0 + 12 * 12 * Q, X0 + (12 * 12 + T) * Q
        cross = G._draw("A-WALL", G._seg(gap0, Y - 150, gap0, Y + 150), G._seg(gap1, Y - 150, gap1, Y + 150))
        d, b = dimension(X0, X1, Y + 200, '28\'-4"')
        got = [g for g in check([wall(X0, gap0), wall(gap1, X1), cross, d], [b]) if g["axis"] == "h"]
        self.assertEqual(len(got), 1, got)
        self.assertTrue(got[0]["agrees"], got)

    def test_a_square_the_stem_of_a_T_took_is_the_stems_not_a_gap(self):
        # the run steps from 4" to 6" thick at a 6" stem below it: the stem's faces stop at the 6" wall's lower face
        # (below the 4" wall's band) and
        # the corner rule gives it the square - the run's line is measured through that wall, never a gap
        gap0, gap1 = X0 + 12 * 12 * Q, X0 + (12 * 12 + T) * Q
        stem = G._draw("A-WALL", G._seg(gap0, Y + T * Q, gap0, Y + 200), G._seg(gap1, Y + T * Q, gap1, Y + 200))
        d, b = dimension(X0, X1, Y - 40, '28\'-4"')
        got = [g for g in check([wall(X0, gap0, t=4.0), wall(gap1, X1), stem, d], [b]) if g["axis"] == "h"]
        self.assertEqual(len(got), 1, got)
        self.assertTrue(got[0]["agrees"], got)
        self.assertEqual(got[0]["uncounted_gap_in"], 0.0)

    def test_a_dimension_that_disagrees_with_the_scale_is_never_used(self):
        d, b = dimension(X0, X1, Y + 60, '30\'-0"')             # drawn 28'-4" long at the verified scale
        self.assertEqual(check([wall(X0, X1), d], [b]), [])


if __name__ == "__main__":
    unittest.main()
