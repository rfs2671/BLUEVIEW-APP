"""A plan titled for floors 5, 6 and 7 counts its walls once per named floor (ruling 2026-12-17), as the doors do; a painted
piece under 2.5 inches is never its own line. Synthetic rows only."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from lib import plan_takeoff_export as TX, plan_takeoff_plain as PL, plan_takeoff_trades as T  # noqa: E402


def row(i, page, sheet, title, wt, lf, thick=4.0, typical=None, status="typed"):
    p = {"kind": "wall", "track": "filed", "source": "unlayered", "lf": lf, "opening_lf": 0.0, "thick_in": thick, "axis": "h",
         "rect": [0, 0, 100, 4], "pieces": [[0, 0, 100, 4]], "scale_text": '3/16" = 1\'-0"', "wall_type": wt,
         "proof_by": "the architect's wall shading", "wall_kind": "partition", "type_by": "tag" if wt else None, "why": "", "tags": []}
    if not wt:
        p["type_options"] = [{"tag": "P2", "says": "4 INCH"}]
    if typical:
        p["typical_levels"] = list(typical)
    return {"_id": f"r{i}", "page_id": f"pg{page}", "page_number": page, "file_id": "F", "file_name": "AR.pdf", "sheet_number": sheet,
            "sheet_title": title, "record_type": "wall", "status": status, "ordinal": i, "payload": p}


def rows():
    return [row(1, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "P2", 100.0),
            row(2, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "P1A", 40.0),
            row(3, 2, "A-105.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", "P2", 200.0, typical=["5", "6", "7"]),
            row(4, 2, "A-105.00", "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN", None, 30.0, typical=["5", "6", "7"], status="untyped")]


#: the walls with no type on the 5th to 7th floors are drawn as thick as P2: its number is the least there is (2026-12-26)
P2 = "Wall type P2 (length) (at least)"


class ATypicalSheetIsCountedOncePerNamedFloor(unittest.TestCase):
    def setUp(self):
        self.t = TX.build([], wall_rows=rows(), sources={})
        self.p = PL.plain(self.t)

    def test_the_wall_lines_of_the_typical_sheet_carry_the_floors_it_stands_for(self):
        lines = [l for l in self.t.trades.lines if l.sheet.startswith("A-105") and l.basis.startswith("Gross")]
        self.assertTrue(lines)
        # one line for each floor the plan stands for, and every type on each of the three
        for item in {(l.item, l.basis) for l in lines}:
            self.assertEqual(sorted(f for l in lines if (l.item, l.basis) == item for f in l.typical), ["5", "6", "7"])

    def test_the_building_counts_the_sheet_for_floors_5_6_and_7(self):
        r = [x for x in self.p.rows if x.what == P2][0]
        self.assertEqual(dict(r.floors), {"1": 100.0, "5": 200.0, "6": 200.0, "7": 200.0})
        self.assertEqual(r.qty, 700.0)
        ns = [x for x in self.p.rows if x.what.startswith("4 inch partitions")][0]
        self.assertEqual((dict(ns.floors), ns.qty), ({"5": 30.0, "6": 30.0, "7": 30.0}, 90.0))

    def test_by_floor_names_the_typical_columns_with_their_sheet(self):
        self.assertEqual([self.p.floor_heading(f) for f in self.p.floors_used()],
                         ["Floor 1", "Floor 5 - typical (A-105)", "Floor 6 - typical (A-105)", "Floor 7 - typical (A-105)"])

    def test_for_every_line_the_floors_add_up_to_the_building(self):
        for r in self.p.rows:
            if r.floors and r.qty is not None:
                self.assertAlmostEqual(sum(v for _f, v in r.floors), r.qty, places=2, msg=r.what)

    def test_the_totals_by_drawing_set_weight_a_typical_sheet_by_its_floors(self):
        tot = [x for x in self.t.trades.totals if x.item == "Wall type P2" and x.basis.startswith("Gross LF")][0]
        self.assertEqual(tot.qty, 700.0)

    def test_a_plan_whose_rows_do_not_name_floors_is_counted_once_even_if_its_title_does(self):
        rs = rows()
        for r in rs:
            r["payload"].pop("typical_levels", None)
        r = [x for x in PL.plain(TX.build([], wall_rows=rs, sources={})).rows if x.what == P2][0]
        self.assertEqual(r.qty, 300.0)


class FurringAndTheConcreteUnderItAreTwoLinesAndNoTotalAddsThem(unittest.TestCase):
    def test_lines_rows_and_totals_keep_them_apart(self):
        rs = [row(1, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "W2", 50.0, thick=10.0),
              row(2, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "furring", 50.0, thick=2.5)]
        rs[0]["payload"]["wall_kind"] = "concrete"
        rs[1]["payload"]["wall_kind"] = "furring"
        t = TX.build([], wall_rows=rs, sources={})
        gross = {l.item: l.qty for l in t.trades.lines if l.basis.startswith("Gross")}
        # (ruling 2026-12-23: a wall filled as concrete is the concrete trade's, not a framing type)
        self.assertEqual(gross, {"Concrete walls, 10 in": 50.0, "Wall type furring": 50.0})
        tot = {(x.item, x.basis): x.qty for x in t.trades.totals if x.basis.startswith("Gross")}
        self.assertEqual(sorted(tot.values()), [50.0])                             # no total of 100
        rows_ = {r.what: r.qty for r in PL.plain(t).rows}
        self.assertEqual((rows_["Concrete walls, 10 in (length)"], rows_["Wall type furring (length)"]), (50.0, 50.0))
        self.assertNotIn(100.0, rows_.values())


class TheDrawingsThatDisagreeAreListedOncePerBuilding(unittest.TestCase):
    def test_one_entry_for_many_walls_and_sheets(self):
        rs = []
        for i, (pg, sh, ti) in enumerate([(1, "A-102.00", "PROPOSED 2ND FLOOR PLAN"), (2, "A-103.00", "PROPOSED 3RD FLOOR PLAN")]):
            for k in range(2):
                r = row(10 * i + k, pg, sh, ti, None, 16.0, thick=10.0, status="untyped")
                r["payload"]["wall_kind"] = "concrete"
                r["payload"]["tag_conflict"] = {"tag": "W1", "legend_in": [12.0], "legend_kind": "framed", "measured_in": 10.0}
                rs.append(r)
        t = TX.build([], wall_rows=rs, sources={})
        got = [l for l in t.trades.refused if l.item.startswith("Drawings disagree")]
        self.assertEqual(len(got), 1)
        self.assertIn("tag W1 points at concrete walls, but the legend gives W1 as a 12 inch framed wall and these walls are 10 inch concrete "
                      "(4 walls, 64.0 LF on A-102.00, A-103.00): type not chosen, ask the architect", got[0].reason)


class ASliverIsNeverALine(unittest.TestCase):
    def test_a_painted_piece_under_2_5_inches_is_shown_in_the_detail_not_as_a_line_to_order_from(self):
        rs = rows() + [row(9, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "P2", 7.0, thick=2.0),
                       row(10, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", None, 3.0, thick=1.0, status="untyped")]
        t = TX.build([], wall_rows=rs, sources={})
        plain = PL.plain(t)
        p2 = [x for x in plain.rows if x.what == P2][0]
        self.assertEqual(dict(p2.floors)["1"], 100.0)                       # the 7 ft sliver is not in the type
        self.assertFalse([x for x in plain.rows if x.what.startswith("1 inch") or x.what.startswith("2 inch")])
        thin = [l for l in t.trades.lines if l.basis == "Thin paint pieces (LF)"]
        self.assertEqual([(l.item, l.qty) for l in thin], [("Paint pieces too thin to be a wall", 10.0)])
        self.assertFalse([l for l in t.trades.refused if l.qty is None and "2 inch" in l.item])

    def test_a_2_5_inch_piece_is_still_a_wall(self):
        rs = [row(1, 1, "A-101.00", "PROPOSED 1ST FLOOR PLAN", "P2", 10.0, thick=2.5)]
        plain = PL.plain(TX.build([], wall_rows=rs, sources={}))
        self.assertEqual([x.qty for x in plain.rows if x.what == "Wall type P2 (length)"], [10.0])


if __name__ == "__main__":
    unittest.main()
