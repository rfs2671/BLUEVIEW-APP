"""A stored structure row carries its pair's registration residual (rms_in, max_in), the A page and the verdict.

The walls lane proves columns against the registration residual, and only the in-memory pairing carried it.
A row from a pair that did not register carries None, never 0. A refused pair writes no rows at all.
All drawings are synthetic (the repo is public)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_structural as ST  # noqa: E402
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import FakePage, Typical, column_at  # noqa: E402


def _run(reg):
    pages = Typical._pages(["4TH FLOOR FRAMING PLAN"], ["PROPOSED 4TH FLOOR PLAN"], s0=3, a0=4)
    page = FakePage(column_at(100, 100))
    ok = {"wall_share_best": 0.9, "wall_share_second": 0.2, "wall_length_pt": 100.0, "ok": True, "why": None}
    with patch.object(ST.PS, "load_sheet", return_value={"att": [], "segs": [], "corners": []}), \
            patch.object(ST, "register_pair", return_value=dict(reg)), \
            patch.object(ST, "wall_check", return_value=ok), \
            patch("lib.plan_structural_concrete.underlay_sheet", return_value=None), \
            patch("lib.plan_structural_concrete.dark_ink_points", return_value=[]):
        return ST.run_track(pages, lambda p: page, track="filed")


GOOD = {"dx": 10.0, "dy": -5.0, "usable": True, "anchors": 3000, "best_peak_anchors": 3000,
        "second_peak_anchors": 600, "margin": 5.0, "second_peak": (0.0, 0.0), "corners_arch": 3100,
        "corners_other": 3100, "anchor_fraction": 0.96, "refused": None, "rms_in": 0.42, "max_in": 1.37}


class StoredRowsCarryTheResidual(unittest.TestCase):
    def test_a_registered_pairs_rows_carry_rms_max_the_a_page_and_the_verdict(self):
        rows = _run(GOOD)["rows"]
        self.assertTrue(rows)
        for r in rows:
            rg = r["registration"]
            self.assertEqual((rg["rms_in"], rg["max_in"]), (0.42, 1.37))
            self.assertEqual(rg["a_sheet"], r["a_sheet"])
            self.assertEqual(rg["verdict"], "usable")

    def test_an_unregistered_pairs_rows_carry_none_never_zero(self):
        bad = {"dx": None, "dy": None, "usable": False, "refused": "too few corners to register (3 / 9)",
               "second_peak": None}
        rows = _run(bad)["rows"]
        self.assertTrue(rows)
        for r in rows:
            rg = r["registration"]
            self.assertIsNone(rg["rms_in"])
            self.assertIsNone(rg["max_in"])
            self.assertIn("too few corners", rg["verdict"])
            self.assertEqual(rg["a_sheet"], r["a_sheet"])

    def test_a_refused_pair_writes_no_rows(self):
        pages = Typical._pages(["4TH FLOOR FRAMING PLAN"], ["PROPOSED 4TH FLOOR PLAN"], s0=3, a0=4)
        pages = [p for p in pages if p["sheet_number"].startswith("S-")]
        res = ST.run_track(pages, lambda p: FakePage([]), track="filed")
        self.assertEqual(res["rows"], [])

    def test_a_registration_that_gave_no_residual_is_none_not_zero(self):
        reg = {k: v for k, v in GOOD.items() if k not in ("rms_in", "max_in")}
        for r in _run(reg)["rows"]:
            self.assertIsNone(r["registration"]["rms_in"])
            self.assertIsNone(r["registration"]["max_in"])


if __name__ == "__main__":
    unittest.main()
