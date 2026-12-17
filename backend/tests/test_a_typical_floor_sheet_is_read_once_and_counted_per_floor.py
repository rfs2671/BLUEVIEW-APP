"""A TYPICAL-FLOOR SHEET IS READ ONCE AND COUNTED FOR EACH FLOOR ITS TITLE NAMES.

Operator ruling 2026-12-17 ("count once per floor"): when ONE drawing's own
title names several floors - Baily A-105.00, "PROPOSED 5TH, 6TH, 7TH FLOOR
PLAN", apartments "APT 5A,6A,7A" - it is read once and counted for EACH floor
it names. Before, the pairing refused it ("names 3 levels (5, 6, 7) and its
drawings are not separated with proof ... 1 titled drawing(s) were found"),
floors 5 to 7 had no door, window, area or stair row, and every building total
was refused.

Every line says "typical floor - drawn once, counted for floors 5, 6, 7"; a
building total is the sum over floors; only a drawing whose OWN title names the
floors is typical (never inferred from similarity); two titled drawings keep
the per-drawing logic.

Synthetic inputs only: no drawing content.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_areas as A  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_scale as ps  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_sheet_roles as R  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
import tests.test_a_door_is_counted_by_its_tag as D  # noqa: E402

LABEL = "typical floor - drawn once, counted for floors 5, 6, 7"
TITLE = "PROPOSED 5TH, 6TH, 7TH FLOOR PLAN"


def _vp(title, box=(45.0, 18.0, 2421.0, 1623.0), note=True):
    return SimpleNamespace(title=title, drawing_bbox=box, note=object() if note else None)


def _page(number, title, page=1):
    return {"sheet_number": number, "sheet_title": title, "page_number": page, "page_id": f"pg{page}",
            "file_id": "f1", "file_name": "AR.pdf", "discipline": "AR"}


class _Pg:
    width, height, rotation, _box = 2592.0, 1728.0, 0, None
    frame_refusal = None


def _resolve(pages, viewports):
    paired = R.pair_generic(pages)
    with patch.object(ps, "read_sheet", return_value=SimpleNamespace(viewports=viewports)):
        return GP.resolve_arch_only(paired, lambda p: _Pg())


# ══════════════════════════════════════════════════════════════════════════
# 1. When a sheet is typical
# ══════════════════════════════════════════════════════════════════════════

class WhenASheetIsTypical(unittest.TestCase):

    def test_one_drawing_titled_for_the_floors_the_sheet_names(self):
        info = R.classify_sheet(_page("A-105.00", TITLE))
        self.assertEqual(R.typical_floors(info, [_vp("5TH, 6TH, 7TH FLOOR")]), (["5", "6", "7"], ""))

    def test_the_label_is_the_rulings_words(self):
        self.assertEqual(R.typical_label(["5", "6", "7"]), LABEL)

    def test_no_titled_drawing_is_not_typical(self):
        info = R.classify_sheet(_page("A-105.00", TITLE))
        got, why = R.typical_floors(info, [_vp("", note=False)])
        self.assertIsNone(got)
        self.assertIn("0 titled drawing", why)

    def test_a_drawing_whose_own_title_names_other_floors_is_not_typical(self):
        info = R.classify_sheet(_page("A-105.00", TITLE))
        got, why = R.typical_floors(info, [_vp("2ND, 3RD FLOOR")])
        self.assertIsNone(got)
        self.assertIn("names levels", why)

    def test_a_drawing_whose_title_names_one_floor_is_not_typical(self):
        info = R.classify_sheet(_page("A-105.00", TITLE))
        self.assertIsNone(R.typical_floors(info, [_vp("5TH FLOOR")])[0])

    def test_two_titled_drawings_are_left_to_the_per_drawing_logic(self):
        info = R.classify_sheet(_page("A-105.00", TITLE))
        got, why = R.typical_floors(info, [_vp("5TH FLOOR"), _vp("6TH FLOOR")])
        self.assertIsNone(got)
        self.assertIn("2 titled drawing", why)

    def test_a_title_naming_one_floor_or_a_named_level_is_not_typical(self):
        for title in ("PROPOSED 4TH FLOOR PLAN", "PROPOSED ROOF AND BULKHEAD PLAN"):
            info = R.classify_sheet(_page("A-104.00", title))
            self.assertIsNone(R.typical_floors(info, [_vp(title)])[0], title)


class ThePairingKeepsTheSheetOnce(unittest.TestCase):

    def test_a_typical_sheet_is_one_architectural_plan_not_a_refusal(self):
        out, paired, _framed = _resolve([_page("A-105.00", TITLE)], [_vp("5TH, 6TH, 7TH FLOOR")])
        self.assertEqual(len(out), 1, "the sheet is read ONCE")
        self.assertEqual(out[0]["sheet_number"], "A-105.00")
        self.assertEqual(out[0]["typical_levels"], ["5", "6", "7"])
        self.assertEqual(out[0]["sheet_reading"]["typical_levels"], ["5", "6", "7"])
        self.assertIn(LABEL, out[0]["sheet_reading"]["why"])
        self.assertNotIn("viewport_bbox", out[0], "the one drawing is read whole")
        self.assertEqual([w for _p, w, _r in paired["refused"] if "A-105" in w], [])

    def test_a_sheet_with_no_titled_drawing_is_still_refused_by_name(self):
        out, paired, _ = _resolve([_page("A-105.00", TITLE)], [_vp("", note=False)])
        self.assertEqual(out, [])
        why = [w for _p, w, _r in paired["refused"]]
        self.assertTrue(why and "names 3 levels (5, 6, 7)" in why[0], why)

    def test_two_titled_drawings_still_separate_into_a_floor_each(self):
        vps = [_vp("5TH FLOOR", (0, 0, 1000, 800)), _vp("6TH FLOOR", (1200, 0, 2200, 800))]
        out, _paired, _ = _resolve([_page("A-105.00", "PROPOSED 5TH, 6TH FLOOR PLAN")], vps)
        self.assertEqual(sorted(p["sheet_number"] for p in out),
                         ["A-105.00 [level 5]", "A-105.00 [level 6]"])
        self.assertTrue(all("typical_levels" not in p for p in out))

    def test_the_rows_it_writes_say_which_floors_they_are_counted_for(self):
        rows = [{"page_id": "pg1", "payload": {"x": 1}}, {"page_id": "other", "payload": {}}]
        GP.mark_typical(rows, GP.typical_pages([{"page_id": "pg1", "typical_levels": ["5", "6", "7"]}]))
        self.assertEqual(rows[0]["payload"]["typical_levels"], ["5", "6", "7"])
        self.assertNotIn("typical_levels", rows[1]["payload"])

    def test_the_set_health_says_it_in_the_rulings_words(self):
        items = GP.typical_health([{"sheet_number": "A-105.00", "sheet_title": TITLE,
                                    "typical_levels": ["5", "6", "7"]}], "filed")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["sheet"], "A-105.00")
        self.assertIn(LABEL, items[0]["detail"])


# ══════════════════════════════════════════════════════════════════════════
# 2. The takeoff: a line per floor, a building total over floors
# ══════════════════════════════════════════════════════════════════════════

FLOORS = {"100": ("FIRST FLOOR PLAN", ["1A"]),
          "101": ("SECOND FLOOR PLAN", ["2A"]),
          "105": (TITLE, ["5A", "6A", "7A"])}


def _world(typical=True):
    """A: 2 on the first floor, 3 on the second, 4 on the one typical sheet."""
    with patch.dict(D.FLOORS, FLOORS):
        rows = (D._rows("filed", "100", D.INT, [("A", "non-unit:PUBLIC")] * 2)
                + D._rows("filed", "101", D.INT, [("A", "non-unit:PUBLIC")] * 3)
                + D._rows("filed", "105", D.INT, [("A", "non-unit:PUBLIC")] * 4))
    for r in rows:
        r["payload"].update(count_confirmed=True, count_basis="tag_symbol")
        if typical and r["sheet_number"] == "A-105.00":
            r["payload"]["typical_levels"] = ["5", "6", "7"]
    rows = D._numbered(rows)
    return rows + D._census(rows, tracks=("filed",), fams=(D.INT,))


def _a_lines(lines, scope):
    return [ln for ln in lines if ln.trade == TX.DOORS_WINDOWS and ln.tag == "type A" and ln.scope == scope]


class TheTakeoffCountsItOncePerFloor(unittest.TestCase):

    def setUp(self):
        self.records = _world()
        self.t = TX.build(self.records, [], {})

    def test_a_floor_line_for_each_floor_the_title_names(self):
        floors = {ln.level: ln for ln in _a_lines(self.t.lines, TX.FLOOR)}
        for lv in ("fifth floor", "sixth floor", "seventh floor"):
            self.assertIn(lv, floors)
            self.assertEqual(floors[lv].qty, 4)
            self.assertIn(LABEL, floors[lv].check)
        self.assertEqual(sum(1 for ln in _a_lines(self.t.lines, TX.FLOOR) if "typical" in ln.check), 3)

    def test_each_floor_sentence_is_bound_by_the_gate(self):
        floors = {ln.level: ln.sentence for ln in _a_lines(self.t.lines, TX.FLOOR)}
        self.assertEqual(floors["sixth floor"], "The sixth floor has 4 type A doors.")
        for s in floors.values():
            self.assertTrue(S.answer_is_grounded(s, self.records, intent="count")[0], s)

    def test_the_building_total_is_the_sum_over_floors(self):
        (b,) = _a_lines(self.t.lines, TX.BUILDING)
        self.assertEqual(b.qty, 2 + 3 + 3 * 4)
        self.assertEqual(b.sentence, "There are 17 type A doors.")
        self.assertTrue(S.answer_is_grounded(b.sentence, self.records, intent="count")[0])
        self.assertIn(LABEL, b.check)

    def test_the_sheet_is_never_counted_once_more_as_well(self):
        floors = _a_lines(self.t.lines, TX.FLOOR)
        self.assertEqual(sum(ln.qty for ln in floors), _a_lines(self.t.lines, TX.BUILDING)[0].qty)
        for wrong in (9, 21):
            self.assertFalse(S.answer_is_grounded(f"There are {wrong} type A doors.", self.records,
                                                  intent="count")[0], wrong)

    def test_a_floor_the_title_does_not_name_is_unknown(self):
        self.assertFalse(S.answer_is_grounded("The fourth floor has 4 type A doors.", self.records,
                                              intent="count")[0])

    def test_without_the_mark_a_sheet_is_one_floor_as_before(self):
        records = _world(typical=False)
        t = TX.build(records, [], {})
        (b,) = _a_lines(t.lines, TX.BUILDING)
        self.assertEqual(b.qty, 2 + 3 + 4)
        self.assertTrue(all("typical" not in ln.check for ln in _a_lines(t.lines, TX.FLOOR)))


class AnAreaOfATypicalFloor(unittest.TestCase):

    def _row(self, unit, name, status="refused"):
        return {"record_type": "area", "unit": unit, "status": status, "sheet_number": "A-105.00",
                "quote": f"{name} 100 SF",
                "payload": {"scope": "room", "name": name, "printed_sf": 100.0, "computed_sf": None,
                            "why": "stated once, on the plan, for the floor: no apartment is named. Not checked",
                            "stated_by": ["plan label"], "track": "filed",
                            "typical_levels": ["5", "6", "7"]}}

    def test_a_room_with_no_apartment_is_a_line_for_each_floor(self):
        t = TX.build([], [self._row(None, "BATHROOM")], {})
        lines = [ln for ln in t.refused if ln.trade == TX.AREAS]
        self.assertEqual([ln.level for ln in lines], ["fifth floor", "sixth floor", "seventh floor"])
        self.assertTrue(all(LABEL in ln.check for ln in lines))
        self.assertTrue(all(ln.qty is None for ln in lines), "a stated figure is never a quantity here")

    def test_an_apartment_named_per_floor_is_one_line_with_the_label(self):
        t = TX.build([], [self._row("6A", "BEDROOM #1")], {})
        lines = [ln for ln in t.refused if ln.trade == TX.AREAS]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].tag, "6A")
        self.assertIn(LABEL, lines[0].check)


# ══════════════════════════════════════════════════════════════════════════
# 3. The A-104 table line "APT 5K,6K.7K" is floors 5 to 7's
# ══════════════════════════════════════════════════════════════════════════

def _table():
    T = A.TableRow
    return [T("4K", "BEDROOM #2", 214.0, "BEDROOM #2 214 SF", (0, 500, 100, 510), ("4K",)),
            T(None, "BEDROOM #2", 214.0, "BEDROOM #2 214 SF", (0, 900, 100, 910), ("5K", "6K", "7K"))]


class TheTableLineForOtherFloors(unittest.TestCase):

    BOXES = [("BEDROOM", 100, 100, 150, 110, "ltr"), ("#2", 155, 100, 170, 110, "ltr"),
             ("214SF", 100, 112, 140, 122, "ltr")]

    def _stated(self, **kw):
        class Pg:
            directed_word_boxes = self.BOXES
        with patch.object(A, "light_air_rows", return_value=_table()):
            return A.stated_only(Pg(), "why", **kw)

    def test_it_is_not_stored_as_three_rows_of_the_fourth_floor(self):
        left = []
        rows = self._stated(sheet_levels=["4"], set_levels=["1", "2", "3", "4", "5", "6", "7"], left_out=left)
        self.assertEqual([r["unit"] for r in rows], ["4K"])
        self.assertEqual(left[0]["units"], ["5K", "6K", "7K"])
        self.assertEqual(left[0]["floors"], ["5", "6", "7"])

    def test_the_real_4k_row_is_stated_twice_not_refused(self):
        (row,) = self._stated(sheet_levels=["4"], set_levels=["4", "5", "6", "7"])
        self.assertTrue(row["why"].startswith("stated twice, agree"), row["why"])

    def test_with_no_other_floor_in_the_set_nothing_is_left_out(self):
        rows = self._stated(sheet_levels=["4"], set_levels=["4"])
        self.assertEqual(sorted(r["unit"] for r in rows), ["4K", "5K", "6K", "7K"])

    def test_a_unit_whose_number_is_no_floor_of_the_set_stays(self):
        T = A.TableRow
        kept, left = A.table_for_floors([T("12B", "BEDROOM #1", 99.0, "x", (0, 0, 1, 1), ("12B",)),
                                         T("A1", "BEDROOM #1", 99.0, "x", (0, 0, 1, 1), ("A1",))],
                                        ["4"], ["4", "5", "6", "7"])
        self.assertEqual((len(kept), left), (2, []))

    def test_the_typical_sheets_own_table_keeps_its_floors(self):
        T = A.TableRow
        row = T(None, "BEDROOM #2", 214.0, "x", (0, 0, 1, 1), ("5K", "6K", "7K"))
        kept, left = A.table_for_floors([row], ["5", "6", "7"], ["1", "2", "3", "4", "5", "6", "7"])
        self.assertEqual((kept, left), ([row], []))


# ══════════════════════════════════════════════════════════════════════════
# 4. Other disciplines: refused in plain words, not silently
# ══════════════════════════════════════════════════════════════════════════

class AStackPlanOfTypicalFloorsIsRefusedPlainly(unittest.TestCase):

    def test_p305_style_title(self):
        from lib import plan_stacks
        tok, why = plan_stacks.title_level("5TH, 6TH, 7TH FLOOR PLUMBING PLAN")
        self.assertIsNone(tok)
        self.assertIn("does not name one floor", why)
        self.assertIn("floors 5, 6, 7", why)
        self.assertIn("typical floor", why)


if __name__ == "__main__":
    unittest.main()
