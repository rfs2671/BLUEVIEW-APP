"""A PRINTED DIMENSION THE COUNT MISSES IS A LINE TO CHECK (ruled 2026-12-23; lib.plan_walls_dimcheck.checks).

Where a printed dimension and the counted run disagree, the disagreement is a line for the person beside the wall
total and in the export ("The plan prints 8'-1" here, the app counts 5'-6"; check"). It adds no question and never
changes a number. Only 3 in or more becomes a line. A place the drawing itself explains gives none: a gap between two
walls where nothing wall-like is drawn (no wall layer, no hatch) is open - the plan's dimension runs across an opening
the reader rightly did not count. A gap holding wall hatch is not open: it is a line."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_printed_dimension_and_the_measured_run_agree as D  # noqa: E402

G, Q, Y, T = D.G, D.Q, D.Y, D.T


def checks(dr, boxes):
    from lib import plan_walls as pw
    from lib import plan_walls_dimcheck as dc
    sheet = G.Sheet(G.VP((0, 0, 2000, 1500)))
    page = D.Page(dr, boxes)
    res = pw.floor_walls(page, scale_sheet=sheet, widest_door_in=36.0, legend_thickest_in=12.0)
    return dc.checks(page, sheet, res), res


def gapped(gap_in, *, inside=()):
    g0 = D.X0 + 12 * 12 * Q
    g1 = g0 + gap_in * Q
    d, b = D.dimension(D.X0, D.X1, Y + 60, '28\'-4"')
    return [D.wall(D.X0, g0), D.wall(g1, D.X1), d, *[G._draw(lay, G._seg(g0 + 3, Y + 1, g1 - 3, Y + T * Q - 1))
                                                    for lay in inside]], [b]


class APrintedDimensionTheCountMisses(unittest.TestCase):

    def test_a_gap_holding_wall_hatch_is_a_line_to_check(self):
        got, _ = checks(*gapped(8, inside=("A-WALL-PATT",)))
        self.assertEqual(len(got), 1, got)
        self.assertIn("The plan prints 28'-4\" here", got[0]["say"])
        self.assertTrue(got[0]["say"].endswith("check."))

    def test_an_open_gap_nothing_wall_like_is_drawn_in_gives_no_line(self):
        got, _ = checks(*gapped(30, inside=("A-FLOR-FIXT",)))
        self.assertEqual(got, [])
        got, _ = checks(*gapped(30))
        self.assertEqual(got, [])

    def test_under_three_inches_gives_no_line(self):
        got, _ = checks(*gapped(2, inside=("A-WALL-PATT",)))
        self.assertEqual(got, [])

    def test_the_walls_step_writes_it_and_never_moves_a_number(self):
        from lib import plan_walls as pw
        dr, b = gapped(8, inside=("A-WALL-PATT",))
        got, res = checks(dr, b)
        self.assertEqual(len(res.get("dim_checks") or []), 1)
        rows = pw.wall_rows(res, {"sheet_title": "SECOND FLOOR PLAN", "sheet_number": "A-102"})
        ck = [r for r in rows if r["payload"]["kind"] == "dim_check"]
        self.assertEqual([r["status"] for r in ck], ["check"])
        self.assertEqual(ck[0]["payload"]["say"], got[0]["say"])
        bare = dict(res); bare.pop("dim_checks")
        self.assertEqual([r for r in rows if r["payload"]["kind"] != "dim_check"], pw.wall_rows(bare, {
            "sheet_title": "SECOND FLOOR PLAN", "sheet_number": "A-102"}))


class TheTakeoffSaysItBesideTheTotal(unittest.TestCase):

    def rows(self, sheet):
        from tests.test_takeoff_trade_sheets import wall
        w = wall("w" + sheet, "P2", 24.0, sheet=sheet, page=sheet)
        ck = {"_id": "c" + sheet, "record_type": "wall", "status": "check", "page_id": sheet, "file_id": "f1",
              "file_name": "AR.pdf", "page_number": 1, "sheet_number": sheet, "sheet_title": "FLOOR " + sheet,
              "payload": {"kind": "dim_check", "track": "filed", "drawing_track": "filed", "types": ["P2"],
                          "text": "8'-1\"", "a": 100.0, "b": 245.5, "line_at": 108.0, "axis": "h",
                          "measured_in": 66.0, "say": "The plan prints 8'-1\" here; the app counts 5'-6\" ...; check."}}
        return [w, ck]

    def test_beside_the_wall_total_once_for_the_floors_it_repeats_on(self):
        from lib import plan_takeoff_trades as T
        from tests.test_takeoff_trade_sheets import by
        r = T.build(wall_rows=self.rows("A-102") + self.rows("A-103"), opening_rows=[])
        gross = by(r.lines, "Gross", item="Wall type P2")
        said = [g for g in gross if "check: The plan prints 8'-1\" here" in g.note]
        self.assertEqual([g.sheet for g in said], ["A-102"])
        self.assertIn("the same on A-103", said[0].note)
        self.assertEqual(sorted(g.qty for g in gross), [24.0, 24.0])          # no number moves
        self.assertFalse(any("8'-1" in str(q) for q in getattr(r, "refused", [])))


if __name__ == "__main__":
    unittest.main()
