"""THE NET SAYS THE DOORWAYS IT STILL HOLDS (ruled 2026-12-23).

Net sheetrock deducts only an opening whose door or window symbol was read and matched by position. A doorway the
wall step bridged with no symbol is drawn as wide as it is, but its height is not known: it is not deducted - and the
net line has to say so itself, with how many and how many feet, beside its own figure (and so in the export, which writes every line's note: lib.plan_takeoff_export): "still
includes N doorways (X LF), not deducted". Windows cut from the wall are not doorways."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_takeoff_trades as T  # noqa: E402
from tests.test_takeoff_trade_sheets import by, opening, wall  # noqa: E402

# 18 pt per foot: three pieces with two 3 ft doorways between them
PIECES = [[100.0, 100.0, 244.0, 116.0], [298.0, 100.0, 442.0, 116.0], [496.0, 100.0, 640.0, 116.0]]


def net(rows, ops=()):
    return by(T.build(wall_rows=rows, opening_rows=list(ops)).lines, "Net", item="Wall type P2")[0]


class TheNetSaysItsDoorways(unittest.TestCase):

    def test_two_doorways_no_symbol_holds_are_counted_on_the_net_line(self):
        n = net([wall("w1", "P2", 24.0, opening=6.0, pieces=PIECES)])
        self.assertEqual(n.qty, 30.0)
        self.assertIn("still includes 2 doorways (6 LF), not deducted", n.note)

    def test_a_matched_doorway_is_deducted_and_not_said(self):
        n = net([wall("w1", "P2", 24.0, opening=6.0, pieces=PIECES)], [opening("B", [244.0, 100.0, 298.0, 160.0])])
        self.assertEqual(n.qty, 27.0)
        self.assertIn("still includes 1 doorway (3 LF), not deducted", n.note)

    def test_a_window_cut_from_the_wall_is_not_a_doorway(self):
        w = wall("w1", "P2", 24.0, opening=6.0, pieces=PIECES)
        w["payload"]["window_lf"] = 3.0
        self.assertIn("still includes 1 doorway (3 LF), not deducted", net([w]).note)

    def test_no_doorway_says_nothing(self):
        self.assertNotIn("still includes", net([wall("w1", "P2", 24.0)]).note)


if __name__ == "__main__":
    unittest.main()
