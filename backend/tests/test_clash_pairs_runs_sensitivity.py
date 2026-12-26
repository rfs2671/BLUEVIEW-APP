"""CLASH: which sheets belong together, runs and risers, the 3-sigma line, and the thin route.

Lane CLASH, 2026-12-14. Pure tests (no drawings) except the one marked FIXTURE.

THE FINDING (follow_ups/STWINDOW/DIAG_REPORT.md): registration "confirms" 28 of 30
deliberately WRONG structure-to-architecture sheet pairs on 588. So a pair that registers is
not shown to be one floor. `plan_clash.check_gated` refuses every pair whose printed
titles do not name the same level, whose series offset breaks the track's, or whose
registration does not meet the shared confidence floors; `check` alone does not.
"""
from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

from lib import plan_clash as C  # noqa: E402
from tests import test_clash_is_a_list_for_an_engineer as T  # noqa: E402
from tests.fixture_pdfs import require as require_pdf  # noqa: E402

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)

#: a registration that meets the shared floors (anchor fraction >= 0.10, margin >= 1.30) and
#: carries the numbers the gate re-reads
GOOD = {"anchors": 209, "best_peak_anchors": 209, "second_peak_anchors": 80, "margin": 2.6,
        "corners_arch": 900, "corners_other": 800, "anchor_fraction": 0.26, "usable": True,
        "wall_share_best": 0.71, "wall_share_second": 0.22, "wall_check": True, "independently_confirmed": True}

S_TITLE = "4TH FLOOR FRAMING PLAN"
P_TITLE = "FOURTH FLOOR SANITARY & STORM PLAN"


def pages(a_title="FOURTH FLOOR PLAN", s_title=S_TITLE, p_title=P_TITLE, a="a103", a_sheet="A-103.00"):
    return [{"page_id": a, "sheet_number": a_sheet, "sheet_title": a_title},
            {"page_id": "s104", "sheet_number": "S-104.00", "sheet_title": s_title},
            {"page_id": "p204", "sheet_number": "P-204.00", "sheet_title": p_title}]


def srows(a="a103", a_title="FOURTH FLOOR PLAN", s_title=S_TITLE, a_sheet="A-103.00", reg=None, **kw):
    rows = T.structure(a=a, **kw)
    for r in rows:
        r["s_sheet"] = dict(T.S_REF, sheet_title=s_title)
        r["a_sheet"] = dict(T.A_REF, page_id=a, sheet_title=a_title, sheet_number=a_sheet)
        r["registration"] = dict(r["registration"], **(GOOD if reg is None else reg))
    return rows


def prows(rows, a="a103", a_title="FOURTH FLOOR PLAN", a_sheet="A-103.00", reg=None):
    for r in rows:
        r["a_sheet"] = dict(T.A_REF, page_id=a, sheet_title=a_title, sheet_number=a_sheet)
        r["registration"] = dict(r["registration"], **{k: v for k, v in (GOOD if reg is None else reg).items()
                                                       if k not in ("wall_share_best", "wall_share_second",
                                                                    "wall_check")})
    return rows


THROUGH = [(1631.0, 705.0, 1631.0, 790.0, "vent")]


def plumbing(**kw):
    return prows([T.pipes(THROUGH, p_max=0.4, p_rms=0.1), T.stack(1630.3, 736.4, p_max=0.4, p_rms=0.1)], **kw)


class TheGateKeepsAGoodPair(unittest.TestCase):

    def test_a_pair_with_matching_printed_levels_is_checked_and_says_why(self):
        res = C.check_gated(srows(s_max=0.5), plumbing(), pages())
        self.assertTrue(res["flags"] or res["within_tolerance"])
        self.assertEqual(res["summary"]["pairs_refused"], 0)
        it = (res["flags"] + res["within_tolerance"])[0]
        self.assertEqual(it["pair_basis"]["level"], "FLOOR_4")
        self.assertIn("walls standing in the architect's", it["pair_basis"]["s_basis"])
        self.assertIn("a second reading of both drawings", it["pair_basis"]["p_basis"])


class TheWrongPairMustRefuse(unittest.TestCase):
    """The negative test. A THIRD-floor sheet registered perfectly to the FOURTH-floor
    structure: every registration number is as good as a true pair's (the DIAG finding)."""

    def test_control_check_alone_flags_a_wrong_pair_registration_cannot_tell(self):
        """CONTROL: the ungated check takes the pair on its registration and flags."""
        res = C.check(srows(a_title="THIRD FLOOR PLAN", a_sheet="A-102.00"),
                      plumbing(a_title="THIRD FLOOR PLAN", a_sheet="A-102.00"))
        self.assertTrue(res["flags"] or res["within_tolerance"], "the wrong pair is checked as if it belonged")

    def test_wrong_structure_pair_is_refused_by_name_and_makes_nothing(self):
        res = C.check_gated(srows(a_title="THIRD FLOOR PLAN", a_sheet="A-102.00"),
                            plumbing(a_title="THIRD FLOOR PLAN", a_sheet="A-102.00"),
                            pages(a_title="THIRD FLOOR PLAN", a_sheet="A-102.00"))
        self.assertEqual(res["flags"] + res["within_tolerance"] + res["inconsistencies"], [])
        sp = [n for n in res["not_checked"] if n["what"] == "structure pair"]
        self.assertEqual(len(sp), 1)
        self.assertIn("FLOOR_4", sp[0]["reason"])
        self.assertIn("FLOOR_3", sp[0]["reason"])
        self.assertIn("not the same floor", sp[0]["reason"])
        self.assertEqual(sp[0]["status"], "not checked")
        self.assertEqual(sp[0]["rows_held_back"], 3)

    def test_wrong_plumbing_pair_is_refused_even_with_a_right_structure_pair(self):
        res = C.check_gated(srows(), plumbing(),
                            pages(p_title="THIRD FLOOR SANITARY & STORM PLAN"))
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        pp = [n for n in res["not_checked"] if n["what"] == "plumbing pair"]
        self.assertEqual(len(pp), 1)
        self.assertIn("FLOOR_3", pp[0]["reason"])

    def test_a_title_that_names_no_level_is_refused_not_guessed(self):
        res = C.check_gated(srows(s_title="FRAMING PLAN"), plumbing(), pages(s_title="FRAMING PLAN"))
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("does not say plainly which floor it is", [n for n in res["not_checked"]
                                                  if n["what"] == "structure pair"][0]["reason"])

    def test_a_plumbing_sheet_absent_from_the_index_cannot_be_shown_to_belong(self):
        res = C.check_gated(srows(), plumbing(), [p for p in pages() if p["page_id"] != "p204"])
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("not in the track's index", [n for n in res["not_checked"]
                                                  if n["what"] == "plumbing pair"][0]["reason"])

    def test_a_pair_whose_number_contradicts_its_title_is_refused(self):
        """Titles agree (FLOOR_2 both) but the sheet stands after the third and the fourth floor of its series."""
        rows = srows() + srows(a="a101", a_title="SECOND FLOOR PLAN", a_sheet="A-101.00", s_title="2ND FLOOR FRAMING PLAN", level="FLOOR_2")
        for r in rows[3:]:
            r["s_sheet"] = dict(r["s_sheet"], page_id="s106", sheet_number="S-106.00")    # S-106 on A-101: +5
        extra = [{"page_id": "a101", "sheet_number": "A-101.00", "sheet_title": "SECOND FLOOR PLAN"},
                 {"page_id": "s106", "sheet_number": "S-106.00", "sheet_title": "2ND FLOOR FRAMING PLAN"}]
        rows += srows(a="a102", a_title="THIRD FLOOR PLAN", a_sheet="A-102.00", s_title="3RD FLOOR FRAMING PLAN", level="FLOOR_3")
        for r in rows[6:]:
            r["s_sheet"] = dict(r["s_sheet"], page_id="s103", sheet_number="S-103.00")    # +1... A-102 -> S-103
        extra += [{"page_id": "a102", "sheet_number": "A-102.00", "sheet_title": "THIRD FLOOR PLAN"},
                  {"page_id": "s103", "sheet_number": "S-103.00", "sheet_title": "3RD FLOOR FRAMING PLAN"}]
        g = C.pair_gate(rows, [], pages() + extra)
        why = [n["reason"] for n in g["refused"]]
        self.assertEqual(len(why), 1, why)
        self.assertIn("S-106.00 prints", why[0])
        self.assertIn("its number contradicts its title", why[0])
        self.assertEqual(len(g["structure"]), 6)


class TheSharedConfidenceFloorsAreReadFromTheRow(unittest.TestCase):

    def _gate(self, **reg):
        bad = dict(GOOD, **reg)
        return C.check_gated(srows(reg=bad), plumbing(), pages())

    def test_a_margin_under_the_shared_floor_is_refused(self):
        from lib import plan_registration_confidence as conf
        res = self._gate(margin=conf.MIN_MARGIN - 0.01)
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("margin", res["not_checked"][0]["reason"])

    def test_an_anchor_fraction_under_the_shared_floor_is_refused(self):
        from lib import plan_registration_confidence as conf
        res = self._gate(best_peak_anchors=int(800 * (conf.MIN_ANCHOR_FRACTION - 0.01)))
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("anchor fraction", res["not_checked"][0]["reason"])

    def test_a_row_stored_without_corner_counts_fails_closed(self):
        res = self._gate(corners_arch=None, corners_other=None)
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("run the pass again", res["not_checked"][0]["reason"])

    def test_the_wall_check_must_choose_the_offset(self):
        res = self._gate(wall_share_best=0.30, wall_share_second=0.40)
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("wall check", res["not_checked"][0]["reason"])

    def test_the_wall_check_must_be_on_the_row(self):
        res = self._gate(wall_share_best=None, wall_share_second=None, wall_check=None)
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        self.assertIn("not on the row", res["not_checked"][0]["reason"])


def piece(kind, pts_, i=0):
    return {"piece": kind, "index": i, "points": pts_, "hold_down_end": None, "hold_down_in": None}


def _circle():
    import math
    out = []
    for i, a in enumerate(range(0, 360, 45)):
        p0 = [1630 + 2.25 * math.cos(math.radians(a)), 700 + 2.25 * math.sin(math.radians(a))]
        p1 = [1630 + 2.25 * math.cos(math.radians(a + 45)), 700 + 2.25 * math.sin(math.radians(a + 45))]
        out.append(piece("curved", [p0, p1], i))
    return out


class RunsAndRisers(unittest.TestCase):
    # one riser circle drawn as eight arcs, 3 in across (4.5 pt), all touching end to end
    CIRCLE = _circle()

    def test_eight_arcs_round_one_riser_are_one_riser_not_eight_pipes(self):
        c = C.run_riser_counts(self.CIRCLE)
        self.assertEqual(c, {"runs": 0, "risers": 1})
        self.assertEqual(C._counts(self.CIRCLE, 2.0)["curved"], 8)

    def test_a_run_and_a_riser_and_a_second_run_are_counted_apart(self):
        run1 = [piece("straight", [[1600, 790], [1620, 790]], 10), piece("straight", [[1620, 790], [1660, 790]], 11)]
        run2 = [piece("straight", [[1600, 800], [1660, 800]], 12)]
        c = C.run_riser_counts(self.CIRCLE + run1 + run2)
        self.assertEqual(c, {"runs": 2, "risers": 1})

    def test_a_long_curved_pipe_is_a_run_not_a_riser(self):
        arc = [piece("curved", [[1600 + i * 3.0, 800 + i] for i in range(20)])]
        self.assertEqual(C.run_riser_counts(arc), {"runs": 1, "risers": 0})

    def test_flags_carry_runs_and_risers_beside_the_piece_count(self):
        res = C.check_gated(srows(s_max=0.5), plumbing(), pages())
        f = [x for x in res["flags"] + res["within_tolerance"] if x["kind"] != C.KIND_STACK and x["of_kind"] != C.KIND_STACK]
        self.assertTrue(f)
        for x in f:
            self.assertIn("runs", x["counts"])
            self.assertIn("risers", x["counts"])


class TheThreeSigmaLine(unittest.TestCase):

    def _res(self, overlap_ok=True):
        # S->A: rms 0.356, max 1.0; P->A: rms 0.08, max 0.8: residual 1.8, 3-sigma bound ~1.095
        rows = srows(s_max=1.0, s_rms=0.356)
        st = T.stack(1630.3, 736.4, p_max=0.8, p_rms=0.08)
        pp = T.pipes([(1631.0, 705.0, 1631.0, 790.0, "vent")], p_max=0.8, p_rms=0.08)
        return C.check(rows, [pp, st])

    def test_the_line_counts_entries_that_would_flip_and_moves_nothing(self):
        res = self._res()
        before = (len(res["flags"]), len(res["within_tolerance"]))
        s = C.sensitivity(res)
        self.assertEqual((len(res["flags"]), len(res["within_tolerance"])), before)
        self.assertEqual(s["k"], 3.0)
        self.assertAlmostEqual(C.sigma_bound({"p_to_a_rms_in": 0.08, "s_to_a_rms_in": 0.356}), 1.095, places=2)
        # an entry whose overlap is between 1.095 and the worst-case 1.8 is tolerance now and a flag at 3 sigma
        self.assertEqual(s["tolerance_entries_that_would_flip_to_flags"],
                         sum(1 for it in res["within_tolerance"] for e in (it.get("pieces") or it.get("stacks"))
                             if e["overlap_in"] >= 1.095))
        self.assertIn("nothing is dropped", s["text"])

    def test_an_entry_without_rms_keeps_its_status(self):
        res = C.check(srows(), [T.pipes([(1631.0, 705.0, 1631.0, 790.0, "vent")])])
        s = C.sensitivity(res)
        self.assertEqual(s["flag_entries_at_k_sigma"], s["flag_entries_worst_case"])
        self.assertGreater(s["entries_without_rms"], 0)


class ReviewQueueDoesNotDuplicate(unittest.TestCase):

    def test_a_rerun_makes_the_same_queue_ids(self):
        a = C.check_gated(srows(), plumbing(), pages())
        b = C.check_gated(srows(), plumbing(), pages())
        ia = C.review_items(a["flags"], "co", "proj", now=NOW)
        ib = C.review_items(b["flags"], "co", "proj", now=NOW)
        self.assertTrue(ia)
        self.assertEqual([i["_id"] for i in ia], [i["_id"] for i in ib])
        self.assertEqual(len({i["_id"] for i in ia}), len(ia))


class FIXTURE_WrongPairOnTheRealDrawings(unittest.TestCase):
    """FIXTURE (588 drawings; skipped without them). S-104 (4TH FLOOR FRAMING PLAN) registered to A-102
    (THIRD FLOOR PLAN): measured 2026-12-14, the shared rule calls this wrong pair USABLE (margin 1.60,
    anchor fraction 0.136; 24 of the 30 wrong S x A pairs on the filed set register usable). The gate
    refuses it by the printed titles."""

    def test_a_wrong_floor_registers_usable_and_the_gate_refuses_it(self):
        from lib import plan_sheet as PS
        from lib.plan_page import PlanPage
        B = [{"page_id": "s104", "sheet_number": "S-104.00", "sheet_title": "4TH FLOOR FRAMING PLAN",
              "file_name": "ST - 7.29.26.pdf", "file_id": "f-st", "page_number": 8},
             {"page_id": "a102", "sheet_number": "A-102.00", "sheet_title": "THIRD FLOOR PLAN",
              "file_name": "AR - 3.28.25.pdf", "file_id": "f-ar", "page_number": 13}]
        sh = []
        for b in B:
            pg = PlanPage(str(require_pdf(b["file_name"])), b["page_number"])
            try:
                sh.append(PS.load_sheet(pg))
            finally:
                pg.close()
        reg = PS.register_offset(sh[1], sh[0])
        self.assertTrue(reg["usable"], "the premise: registration confirms the wrong floor")
        rg = dict(reg, wall_share_best=0.7, wall_share_second=0.2, wall_check=True)   # give the S check its pass
        row = {"element": "shear_wall", "track": "filed", "level": "FLOOR_4", "registration": rg,
               "s_sheet": B[0], "a_sheet": B[1]}
        g = C.pair_gate([row], [], B)
        self.assertEqual(g["structure"], [])
        self.assertIn("not the same floor", g["refused"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
