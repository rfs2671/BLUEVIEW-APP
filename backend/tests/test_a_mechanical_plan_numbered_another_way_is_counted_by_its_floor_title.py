"""A MECHANICAL PLAN NUMBERED ANOTHER WAY IS COUNTED BY ITS PRINTED FLOOR TITLE.

Baily's mechanical plans are M-300.00 .. M-305.00, titled "MECHANICAL 1ST FLOOR"
.. "MECHANICAL ROOF"; the set's own drawing list names them as its floor plans.
They were refused "not in the plan series M-1xx.yy", with a second reason that
placing a symbol "assumes 1/4in = 1ft" (these sheets print 3/16in = 1ft, and
counting a tag needs no scale at all). So every mechanical tag was uncounted.

Now (operator ruling 2026-12-17, "count once per floor"):
  - a mechanical plan whose title names a floor is read by that title and counted
    at BUILDING scope - "count confirmed from tag symbols; placement not proven" -
    never placed, and no scale is assumed;
  - one drawing titled for floors 5, 6 and 7 is counted once per named floor,
    labelled typical, and only on the proof that the ONE drawing's own title
    names them (the same proof as the architectural twin);
  - a title that names no floor, or a multi-floor sheet without that proof, is
    refused by name and blocks the building total;
  - the schedule's QTY against the printed count: both are stated, and when they
    disagree the total is refused, never hidden.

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

from lib import plan_derive as D  # noqa: E402
from lib import plan_emit as E  # noqa: E402
from lib import plan_glyph_pass as GP  # noqa: E402
from lib import plan_scale as ps  # noqa: E402
from lib import plan_search as S  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from lib import plan_sheet_roles as R  # noqa: E402
from lib import plan_takeoff_export as TX  # noqa: E402
from tests.test_a_located_count_is_complete_or_refused import PID, _census, _numbered, _pages  # noqa: E402

LABEL = "typical floor - drawn once, counted for floors 5, 6, 7"
PTAC = "PTAC HEAT PUMP SCHEDULE"


def _pg(num, title, page, disc="ME"):
    return {"sheet_number": num, "sheet_title": title, "page_number": page, "page_id": f"m{page}",
            "file_id": "f-mh", "file_name": "MH.pdf", "discipline": disc}


SET = ([_pg(f"A-10{k}.00", t, 13 + k, "AR") for k, t in
        ((1, "PROPOSED 1ST FLOOR PLAN"), (2, "PROPOSED 2ND FLOOR PLAN"))]
       + [_pg(n, t, 3 + k) for k, (n, t) in enumerate(
           (("M-300.00", "MECHANICAL 1ST FLOOR"), ("M-301.00", "MECHANICAL 2ND FLOOR"),
            ("M-302.00", "MECHANICAL 3RD FLOOR"), ("M-303.00", "MECHANICAL 4TH FLOOR"),
            ("M-304.00", "MECHANICAL 5TH, 6TH, 7TH FLOOR"), ("M-305.00", "MECHANICAL ROOF")))]
       + [_pg("M-100.00", "NOTES AND LIST", 1), _pg("M-600.00", "SCHEDULE", 11)])


def _vp(title, note=True, box=(45.0, 18.0, 2421.0, 1623.0)):
    return SimpleNamespace(title=title, drawing_bbox=box, note=object() if note else None)


class _Pg:
    width, height, rotation, _box = 2592.0, 1728.0, 0, None
    frame_refusal = None


def _resolve(pages, viewports):
    with patch.object(ps, "read_sheet", return_value=SimpleNamespace(viewports=viewports)):
        return GP.resolve_arch_only(R.pair_generic(pages), lambda p: _Pg())


# ══════════════════════════════════════════════════════════════════════════
# 1. The pairing
# ══════════════════════════════════════════════════════════════════════════

class TheFloorPlansAreReadByTheirPrintedTitle(unittest.TestCase):

    def setUp(self):
        self.got = D.pair_plan_sheets(SET)

    def test_the_six_mechanical_plans_are_handed_on_not_refused(self):
        self.assertEqual([p["sheet_number"] for p in self.got["unpaired_mech"]],
                         [f"M-30{k}.00" for k in range(6)])
        self.assertEqual([r for r in self.got["refused"] if r[2] == D.ROLE_MECHANICAL], [])

    def test_notes_and_schedules_are_no_plan(self):
        self.assertNotIn("M-100.00", [p["sheet_number"] for p in self.got["unpaired_mech"]])
        self.assertNotIn("M-600.00", [p["sheet_number"] for p in self.got["unpaired_mech"]])

    def test_each_names_its_floors_and_says_it_is_not_placed(self):
        lv = {p["sheet_number"]: p["sheet_reading"]["levels"] for p in self.got["unpaired_mech"]}
        self.assertEqual(lv["M-304.00"], ["5", "6", "7"])
        self.assertEqual(lv["M-305.00"], ["roof"])
        why = self.got["unpaired_mech"][0]["sheet_scope_why"]
        self.assertIn("verified scale", why)
        self.assertNotIn("1/4", why)             # no scale is assumed, and counting needs none

    def test_a_title_naming_no_floor_is_refused_by_name_and_blocks(self):
        got = D.pair_plan_sheets(SET + [_pg("M-309.00", "MECHANICAL PLAN", 12)])
        ref = [r for r in got["refused"] if r[2] == D.ROLE_MECHANICAL]
        self.assertEqual(len(ref), 1)
        self.assertIn("M-309.00", ref[0][1])
        self.assertIn("names no floor", ref[0][1])

    def test_a_set_with_an_m1xx_series_keeps_the_old_reading(self):
        got = D.pair_plan_sheets([_pg("A-101.00", "FIRST FLOOR PLAN", 1, "AR"),
                                  _pg("M-101.00", "FIRST FLOOR HVAC PLANS", 2),
                                  _pg("M-300.00", "MECHANICAL 2ND FLOOR", 3)])
        self.assertEqual(got["unpaired_mech"], [])
        self.assertNotIn("arch_only", got)                    # the strict reading, not the title reading
        self.assertEqual([(a["sheet_number"], m["sheet_number"]) for a, m in got["pairs"]],
                         [("A-101.00", "M-101.00")])

    def test_a_notes_sheet_numbered_m_1xx_does_not_force_the_strict_reading(self):
        # Baily's first MH page prints M-100.00 (a notes sheet): once the index reads it so,
        # the six floor plans must still be read by their titles
        got = D.pair_plan_sheets(SET)
        self.assertIn("M-100.00", [p["sheet_number"] for p in SET])
        self.assertEqual(len(got["unpaired_mech"]), 6)


# ══════════════════════════════════════════════════════════════════════════
# 2. A typical mechanical plan
# ══════════════════════════════════════════════════════════════════════════

class ATypicalMechanicalPlanIsCountedOncePerNamedFloor(unittest.TestCase):

    def _m304(self, viewports):
        _a, paired, _f = _resolve(SET, viewports)
        return paired

    def test_one_drawing_titled_for_the_floors_is_typical(self):
        paired = self._m304([_vp("5TH, 6TH, 7TH FLOOR")])
        m = {p["sheet_number"]: p for p in paired["unpaired_mech"]}
        self.assertEqual(m["M-304.00"]["typical_levels"], ["5", "6", "7"])
        self.assertNotIn("typical_levels", m["M-300.00"])
        self.assertIn(LABEL, m["M-304.00"]["sheet_reading"]["why"])
        self.assertEqual([r for r in paired["refused"] if r[2] == D.ROLE_MECHANICAL], [])

    def test_three_titled_drawings_are_not_typical_and_are_refused_by_name(self):
        # (each of the six sheets reads the same viewports here: only M-304 names several floors)
        paired = self._m304([_vp("5TH FLOOR"), _vp("6TH FLOOR"), _vp("7TH FLOOR")])
        self.assertNotIn("M-304.00", [p["sheet_number"] for p in paired["unpaired_mech"]])
        ref = [r for r in paired["refused"] if r[2] == D.ROLE_MECHANICAL]
        self.assertEqual(len(ref), 1)
        self.assertIn("M-304.00", ref[0][1])
        self.assertIn("3 floors", ref[0][1])

    def test_a_drawing_whose_title_names_other_floors_is_refused(self):
        paired = self._m304([_vp("2ND, 3RD FLOOR")])
        self.assertEqual(len([r for r in paired["refused"] if r[2] == D.ROLE_MECHANICAL]), 1)

    def test_the_rows_carry_the_floors_and_the_numbering_flag(self):
        paired = self._m304([_vp("5TH, 6TH, 7TH FLOOR")])
        m = next(p for p in paired["unpaired_mech"] if p["sheet_number"] == "M-304.00")
        rows = _rows(m, PTAC, [("PTAC-7", 4)])
        self.assertTrue(all(r["payload"]["typical_levels"] == ["5", "6", "7"] for r in rows))
        self.assertTrue(all(r["payload"]["generic_numbering"] is True for r in rows))
        self.assertTrue(all(r["payload"]["placement"] == "refused" for r in rows))

    def test_a_row_of_an_ordinary_sheet_is_unchanged(self):
        rows = _rows({"sheet_number": "M-106.00", "page_id": "pg", "project_id": PID, "page_number": 2,
                      "sheet_title": "BULKHEAD HVAC PLANS", "file_id": "f", "file_name": "MH.pdf"},
                     "FAN SCHEDULE", [("SAF-1", 1)])
        self.assertNotIn("typical_levels", rows[0]["payload"])
        self.assertNotIn("generic_numbering", rows[0]["payload"])


# ══════════════════════════════════════════════════════════════════════════
# 3. The takeoff
# ══════════════════════════════════════════════════════════════════════════

def _rows(page, family, tags_n):
    mech = dict(page, project_id=PID, company_id="c1", file_hash="h")
    recs = [{"tag": t, "unit": None, "glyph_status": "resolved", "placement": "refused",
             "how": "refused: counted at sheet scope, not placed", "reason": "refused: not placed",
             "label_text": t, "label_box": (1, 2, 3, 4), "symbol_bbox": (5, 6, 7, 8),
             "symbol_at": (6, 7), "at_arch": None, "label_at": (2, 3 + i)}
            for t, n in tags_n for i in range(n)]
    return E.glyph_rows({"records": recs, "method": None,
                         "registration": {"usable": False, "sheet_scope": True}},
                        mech=mech, arch=None, family=family, pass_key=f"{page['sheet_number']}|{family}",
                        units={"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}},
                        widest_door={"inches": 56.0})


def _world(qty="52", typical=True, per_floor=10, typical_n=4):
    """PTAC-7: 10 on each of four floors, 4 on the one typical sheet (x3)."""
    paired = _resolve(SET, [_vp("5TH, 6TH, 7TH FLOOR")] if typical else [_vp("x", note=False)])[1]
    rows = []
    for p in paired["unpaired_mech"]:
        n = typical_n if p["sheet_number"] == "M-304.00" else (0 if p["sheet_number"] == "M-305.00" else per_floor)
        if n:
            rows += _rows(dict(p, project_id=PID), PTAC, [("PTAC-7", n)])
    rows += [E.sheet_refusal(dict(p, project_id=PID), why, pass_key="k", role=role)
             for p, why, role in paired["refused"]]
    rows = _numbered(rows)
    pages = _pages(rows)
    fams = {PTAC: ["PTAC-7"]}
    census = []
    for c in _census(rows, pages, fams):
        if c.get("kind") == "family":
            c = S.glyph_census("family", PID, pages, c["count"], family=c["family"], tags=c["tags"],
                               qty={"PTAC-7": qty})
        census.append(c)
    return rows + census


def _building(t):
    return [ln for ln in t.lines + t.refused if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING]


class TheBuildingCountIsTheSumOverFloors(unittest.TestCase):

    def test_the_count_stands_when_the_schedule_agrees(self):
        recs = _world(qty="52")                      # 4 x 10 + 3 x 4
        t = TX.build(recs, [], {})
        (b,) = [ln for ln in t.lines if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING]
        self.assertEqual(b.qty, 52)
        self.assertIn("count confirmed from tag symbols; placement not proven", b.check)
        self.assertIn(LABEL, b.check)
        self.assertTrue(S.answer_is_grounded("There are 52 PTAC-7.", recs, intent="count")[0])
        self.assertFalse(S.answer_is_grounded("There are 44 PTAC-7.", recs, intent="count")[0])

    def test_the_typical_sheet_is_never_counted_once_more_or_once_less(self):
        recs = _world(qty="52")
        for wrong in (44, 40 + 4 * 4, 56):
            self.assertFalse(S.answer_is_grounded(f"There are {wrong} PTAC-7.", recs, intent="count")[0], wrong)

    def test_printed_and_scheduled_disagreeing_states_both_and_refuses_the_total(self):
        recs = _world(qty="51")                       # 52 printed, the schedule prints 51
        t = TX.build(recs, [], {})
        self.assertEqual([ln for ln in t.lines if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING], [])
        (b,) = [ln for ln in t.refused if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING]
        self.assertIsNone(b.qty)
        self.assertIn("52", b.reason)
        self.assertIn("51", b.reason)
        self.assertIn("disagree", b.reason)
        self.assertFalse(S.answer_is_grounded("There are 52 PTAC-7.", recs, intent="count")[0])
        self.assertFalse(S.answer_is_grounded("There are 51 PTAC-7.", recs, intent="count")[0])

    def test_a_multi_floor_sheet_without_proof_blocks_the_building(self):
        recs = _world(qty="52", typical=False)
        t = TX.build(recs, [], {})
        self.assertEqual([ln for ln in t.lines if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING], [])
        self.assertTrue(_building(t))
        self.assertFalse(S.answer_is_grounded("There are 40 PTAC-7.", recs, intent="count")[0])


class TheSetHealthSaysHowItWasRead(unittest.TestCase):

    def test_it_names_the_printed_title_reading_and_not_a_missing_partner(self):
        got = D.pair_plan_sheets(SET)["unpaired_mech"]
        (item,) = [i for i in H.unpaired_mechanical("filed", got) if i["sheet"] == "M-304.00"]
        self.assertIn("printed floor title", item["detail"])
        self.assertIn("placement not proven", item["detail"])
        self.assertNotIn("no architectural partner", item["detail"])

    def test_an_ordinary_unpaired_sheet_keeps_its_words(self):
        (item,) = H.unpaired_mechanical("filed", [{"sheet_number": "M-106.00"}])
        self.assertIn("has no architectural partner", item["detail"])


# ══════════════════════════════════════════════════════════════════════════
# 4. A tag counts only when it IS the schedule's tag (CRITICAL: ED-1 was CD-1)
# ══════════════════════════════════════════════════════════════════════════

class OnlyATagThatIsTheSchedulesCounts(unittest.TestCase):
    """Baily's ED-1 grilles print ONE letter from the schedule's CD-1; with no rating to
    corroborate a near miss, all of them counted as CD-1 (206, for 17 printed). A plan that
    prints ERF-1 is not proven to be the schedule's ERV-1 either."""
    CLOSED = ["CD-1", "ED-1/RG-1"]

    def test_the_old_reading_still_snaps_a_near_miss(self):
        from lib import plan_symbols as psym
        got = psym.labels_in([("ED-1", 10.0, 10.0)], self.CLOSED)
        self.assertEqual([g[0] for g in got], ["CD-1"])            # unchanged for every other set

    def test_exact_only_counts_the_tag_and_not_its_neighbour(self):
        from lib import plan_symbols as psym
        reads = [("ED-1", 10.0, 10.0), ("CD-1", 500.0, 500.0), ("ED-1 50", 900.0, 100.0),
                 ("ERF-1", 100.0, 900.0)]
        got = psym.labels_in(reads, self.CLOSED + ["ERV-1"], exact_only=True)
        self.assertEqual([g[0] for g in got], ["CD-1"])

    def test_the_sweep_and_the_takeoff_apply_it(self):
        from lib import plan_takeoff as pt
        reads = [("ED-1", 10.0, 10.0, (0, 0, 1, 1)), ("CD-1", 500.0, 500.0, (0, 0, 1, 1))]
        self.assertEqual(len(pt.located_labels(reads, self.CLOSED, {})), 2)
        self.assertEqual([t for t, _x, _y in pt.located_labels(reads, self.CLOSED, {}, True)], ["CD-1"])
        self.assertTrue(pt.tag_only("ED-1", self.CLOSED, {}))
        self.assertFalse(pt.tag_only("ED-1", self.CLOSED, {}, True))

    def _asked(self, pages):
        got = []
        schedules = [{"name": "FAN SCHEDULE", "tier": "ocr_grid_cell", "sheet_number": "M-600.00",
                      "columns": [{"header": "TAG", "role": "identifier"}], "rows": [["EF-1"]]}]

        def fake_run(arch, mech, tags, corr, units, door, **kw):
            got.append(kw.get("exact_only"))
            return {"records": [], "method": None, "registration": {"usable": False, "sheet_scope": True},
                    "total": 0}

        class Pg:
            directed_words = []
            width, height, rotation, _box = 2592.0, 1728.0, 0, None
            frame_refusal = None
        with patch("lib.plan_takeoff.run_takeoff", side_effect=fake_run), \
                patch("lib.plan_sheet.load_sheet", return_value={"segs": []}), \
                patch("lib.plan_takeoff.sweep", return_value=[]):
            GP.run_pass(pages, lambda p: Pg(), schedules, [])
        return got

    def test_the_pass_asks_for_it_on_a_floor_title_sheet(self):
        self.assertEqual(self._asked([_pg("M-300.00", "MECHANICAL 1ST FLOOR", 3)]), [True])

    def test_and_on_no_sheet_of_a_set_with_an_m1xx_series(self):
        self.assertEqual(self._asked([_pg("M-106.00", "BULKHEAD HVAC PLANS", 9)]), [False])


class ACountTheScheduleDoesNotConfirmIsAMinimum(unittest.TestCase):
    """The labels are read by OCR and one it misses is never counted: PTAC-7 read 118 of 135
    printed. A figure the schedule's QTY agrees with stands; any other says it is at least."""

    def test_no_qty_means_at_least(self):
        recs = _world(qty="")
        t = TX.build(recs, [], {})
        (b,) = [ln for ln in t.lines if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING]
        self.assertEqual(b.qty, 52)
        self.assertIn("at least 52", b.sentence)
        self.assertIn(TX.MECH_MINIMUM_UNREADABLE, b.check)   # the QTY cell is there and empty
        self.assertTrue(S.answer_is_grounded(b.sentence, recs, intent="count")[0])

    def test_a_qty_that_agrees_stands_as_a_plain_count(self):
        recs = _world(qty="52")
        (b,) = [ln for ln in TX.build(recs, [], {}).lines if ln.tag == "PTAC-7" and ln.scope == TX.BUILDING]
        self.assertEqual(b.sentence, "There are 52 PTAC-7.")
        self.assertNotIn("at least", b.check)


class AJoinedMarkIsNotReportedAsUnlisted(unittest.TestCase):
    def test_ed_1_of_ed_1_slash_rg_1(self):
        from lib import plan_set_health as H
        fams = {"GRILLE SCHEDULE": {"tags": ["CD-1", "ED-1/RG-1"], "sheet": "M-600.00"}}
        got = H.tag_reads("M-301.00", [("ED-1", 1.0, 1.0), ("ZZ-9", 2.0, 2.0)], fams)
        by = {g["subject"]: g["detail"] for g in got}
        self.assertNotIn("no schedule lists it", by["ED-1"])
        self.assertIn("only joined", by["ED-1"])
        self.assertIn("no schedule lists it", by["ZZ-9"])


if __name__ == "__main__":
    unittest.main()
