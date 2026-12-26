"""A QUESTION IS WORTH ASKING (2026-12-26): its answer moves a figure, and what it suggests can be right.

  * A concrete wall is counted by the thickness it is drawn: whether it is the tagged type or not, the feet are the same, so
    nobody is asked, whichever reading stored the row (lib.plan_layer_questions.asks_type).
  * The outline of a roof plan is a parapet or the roof's edge drawn like a wall: its thickness alone suggests no wall type
    (lib.plan_layer_questions.roof_edges). A bulkhead's own walls, inside the parapet, are asked as before.
"""
from __future__ import annotations

import random
import unittest

from tests import test_a_stretch_of_wall_is_counted_once as G

lq, tt = G.lq, G.tt


def not_shown(rows, answers=None):
    return [l for l in tt.wall_lines(rows, [], {}, layer_answers=answers or {}).lines if l.item == "Walls, type not shown"]


class ARoofsOutline(unittest.TestCase):

    def roof(self, title="ROOF PLAN", t=10.0):
        """A parapet of `t` inches round 60 x 30 ft, and a bulkhead of the same thickness inside it."""
        T = t * G.IN
        h = lambda n, x, y, ft: self._w(n, "h", (x, y, x + ft * G.FT, y + T), ft, t, title)          # noqa: E731
        v = lambda n, x, y, ft: self._w(n, "v", (x, y, x + T, y + ft * G.FT), ft, t, title)          # noqa: E731
        return [h("n", 100, 100, 60), h("s", 100, 640, 60), v("w", 100 - T, 100 + T, 29), v("e", 100 + 60 * G.FT, 100 + T, 29),
                h("bn", 500, 250, 8), h("bs", 500, 430, 8), v("bw", 500 - T, 250 + T, 9), v("be", 500 + 8 * G.FT, 250 + T, 9)]

    @staticmethod
    def _w(name, axis, box, ft, t, title):
        w = G.wall(name, 0, t, [(0, ft)])
        w["payload"].update(axis=axis, rect=list(box), pieces=[list(box)])
        return {**w, "sheet_title": title}

    LEGEND = [G.entry("5", 10.0, "CAST IN PLACE CONCRETE SHEAR WALL")]

    def test_no_type_is_suggested_for_the_outline(self):
        rows = G.rows_of(self.roof(), self.LEGEND)
        us = G.asked(rows)
        self.assertEqual([u["lf"] for u in us], [34.0])                    # the bulkhead inside it
        said = not_shown(rows)
        self.assertEqual(round(sum(l.qty for l in said), 2), 212.0)        # every foot is still named
        self.assertIn("outline of a roof plan", " ".join(l.note for l in said))

    def test_a_floors_outside_walls_are_asked(self):
        for title in ("2ND FLOOR PLAN", "6TH FLOOR AND ROOF PLAN", "PENTHOUSE PLAN"):
            self.assertEqual([u["lf"] for u in G.asked(G.rows_of(self.roof(title), self.LEGEND))], [212.0], title)

    def test_an_earlier_answer_is_said_when_it_no_longer_counts(self):
        rows = G.rows_of(self.roof(), self.LEGEND)
        real, lq.roof_edges = lq.roof_edges, lambda _rows: {}
        try:
            a = G.say({}, G.asked(rows)[0], "yes", choice="5")
        finally:
            lq.roof_edges = real
        self.assertEqual(G.feet(rows, a), {"5": 34.0})
        self.assertIn("Ann picked type 5 for it, which no longer counts", " ".join(l.note for l in not_shown(rows, a)))

    def test_any_roof_any_size(self):
        rng = random.Random(4)
        for _ in range(60):
            t = rng.choice((6.0, 8.0, 10.0, 12.0))
            ws = self.roof(rng.choice(("ROOF PLAN", "PROPOSED T.O. BULKHEAD PLAN", "ROOF/BULKHEAD PLAN")), t)
            if rng.random() < 0.5:
                ws = ws[:4]
            rng.shuffle(ws)
            us = G.asked(G.rows_of(ws, [G.entry("5", t, "CONCRETE WALL")]))
            self.assertEqual([u["lf"] for u in us], [34.0] if len(ws) > 4 else [])


class AConcreteWallsTag(unittest.TestCase):

    def test_it_is_not_asked_whichever_reading_stored_it(self):
        for wall_kind, legend_kind, asked in (("concrete", "concrete", 0), ("concrete", "", 0), ("", "concrete", 0), ("block", "block", 1)):
            c = {"tag": "S1", "wall_kind": wall_kind, "legend_kind": legend_kind, "legend_in": [10.0], "measured_in": 12.0}
            w = G.wall("w", 100, 12.0, [(0, 40)], source="unlayered", tag_conflict=c, mismatch_key="MISMATCH:S1:12",
                       tag_mismatch={"tag": "S1", "drawn_in": 12.0, "legend": {"sheet": "A-900", "page": 50, "thick_in": 10.0, "thick_from": "x"}})
            self.assertEqual(len(G.asked([w])), asked, (wall_kind, legend_kind))


if __name__ == "__main__":
    unittest.main()
