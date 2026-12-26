"""A TAG THE LEGEND DOES NOT DEFINE IS NAMED, NEVER READ AS ITS NEIGHBOUR (ruled 2026-12-23, walls on any set).

Layered set A tags a corridor wall "14A" on every floor (36 ft each); its legend defines 14, not 14A. The diamonds were
dropped without a word (a symbol-layer diamond is read only when its text is a legend tag) and the wall sat untyped
beside walls that were. A diamond whose text is a legend tag and one letter (14A beside 14) is read as a tag the legend
does not define: the wall it reaches stays untyped, NAMED with that tag and the tag the legend has - never typed 14,
and never given a neighbour's type across an opening. When the legend defines 14A, 14A is its type.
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
import test_a_wall_broken_by_its_openings_is_one_wall as O  # noqa: E402

Q = G.Q
Y = O.Y
SYMBOLS = "XR FLOOR PLANS|SYMBOLS"


def sym_tag(text, x, t=6.0):
    d, w = G.tag(text, x, Y - 50, leader_to=(x, Y + t * Q / 2))
    return dict(d, layer=SYMBOLS), w


def read(drawings, words, legend):
    return O.read(drawings, words, legend_tags=legend)


def by_x(res):
    return [(round(min(r[0] for r in w["pieces"])), w["status"], w.get("type")) for w in O.walls(res)]


class ATagTheLegendDoesNotDefine(unittest.TestCase):

    def plan(self, text="14A", legend=None, window=False):
        dr = [O.piece(100, 300)]
        d, w = sym_tag(text, 200)
        dr.append(d)
        ws = [w]
        if window:                         # a typed 2 past a window on the same line
            dr += [O.window(300, 380), O.piece(380, 480)]
            d2, w2 = sym_tag("2", 430)
            dr.append(d2)
            ws.append(w2)
        return read(dr, ws, legend or {"14": 6.0, "2": 6.0})

    def test_it_is_named_and_left_untyped(self):
        res = self.plan()
        w = O.walls(res)[0]
        self.assertEqual((w["status"], w.get("type")), ("untyped", None))
        self.assertEqual(w.get("unknown_tags"), ["14A"])
        self.assertIn("14A", w["why"])
        self.assertIn("14", w["why"].replace("14A", ""))

    def test_it_is_never_read_as_the_tag_the_legend_has(self):
        self.assertNotEqual(O.walls(self.plan())[0].get("type"), "14")

    def test_a_neighbour_past_a_window_does_not_type_it(self):
        got = by_x(self.plan(window=True))
        self.assertEqual(got[0][1:], ("untyped", None), got)
        self.assertEqual(got[1][1:], ("typed", "2"), got)

    def test_when_the_legend_defines_it_it_is_the_type(self):
        w = O.walls(self.plan(legend={"14": 6.0, "14A": 6.0, "2": 6.0}))[0]
        self.assertEqual((w["status"], w.get("type")), ("typed", "14A"))

    def test_the_vocabulary_is_closed(self):
        # only a legend tag and ONE letter: 14AB, A14, 14-A and 5" are not tags at all
        for text in ("14AB", "A14", "14-A", '5"', "15A"):
            res = self.plan(text=text)
            w = O.walls(res)[0]
            self.assertEqual((w["status"], w.get("unknown_tags")), ("untyped", None), text)


if __name__ == "__main__":
    unittest.main()
