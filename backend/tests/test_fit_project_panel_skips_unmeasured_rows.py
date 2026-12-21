"""THE NIGHTLY REFIT DOES NOT DIE ON A ROW WITH AN UNMEASURED FEATURE.

daily_panels stores schedule_position_ratio = None for a cohort member whose BIN has no Initial Permit
in socrata_permits_historical (lib.statistical_engine.baselines._schedule_position_for_member_on_day).
fit_project_panel did float(None) on it: TypeError, the whole refit for that project lost every night.

None is "not measured", not 0.0 and not the mean: the row is left out of the fit (one log line with
the count) and nothing else moves. The proof is the identity: fitting rows-with-Nones equals fitting
only the complete rows.
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("QWEN_API_KEY", "")
_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE))

from bson import ObjectId  # noqa: E402

from lib.statistical_engine.live_mutation import fit_project_panel  # noqa: E402
from _pr14b_fixtures import seed_daily_panels_fixture  # noqa: E402
from _pr15a_panel_fixtures import _StubDb, _StubProjectsForCache  # noqa: E402

try:
    import sklearn  # noqa: F401
    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

NOW = datetime(2026, 5, 15, tzinfo=timezone.utc)
PROJECT = {"_id": ObjectId("69e7c10013506cc459fcd046"), "bbl": "3033040024", "nyc_bin": "3325703",
           "pluto_snapshot": {"borough": "BK"}}


def _db():
    db = _StubDb(projects=_StubProjectsForCache([PROJECT]))
    seed_daily_panels_fixture(db, project_id=str(PROJECT["_id"]),
                              cohort_bbls=[f"3{i:09d}" for i in range(40)], n_days=120, now=NOW)
    for row in db.daily_panels.docs:
        row["project_id"] = PROJECT["_id"]
    return db


def _fit(db):
    return asyncio.run(fit_project_panel(db, PROJECT, now=NOW))


def _measured(row):
    return (row.get("outcome_violation_d_to_d_plus_7") is not None
            and row["x_features"].get("schedule_position_ratio") is not None)


@unittest.skipIf(not HAS_SKLEARN, "sklearn not installed")
class AnUnmeasuredFeatureIsLeftOutNotInvented(unittest.TestCase):

    def test_rows_with_a_none_feature_do_not_sink_the_fit_and_are_counted(self):
        db = _db()
        members = sorted({r["cohort_member_bbl"] for r in db.daily_panels.docs})[:13]
        for r in db.daily_panels.docs:
            if r["cohort_member_bbl"] in members:
                r["x_features"]["schedule_position_ratio"] = None
        usable = sum(_measured(r) for r in db.daily_panels.docs)
        had_outcome = sum(r.get("outcome_violation_d_to_d_plus_7") is not None for r in db.daily_panels.docs)
        self.assertLess(usable, had_outcome)

        with self.assertLogs("lib.statistical_engine.live_mutation", level="INFO") as logs:
            out = _fit(db)
        self.assertIsNotNone(out)
        self.assertEqual(out["training_n_observations"], usable)
        said = [m for m in logs.output if "skipped" in m]
        self.assertEqual(len(said), 1)
        self.assertIn(f"skipped {had_outcome - usable} of {had_outcome}", said[0])

    def test_the_fit_equals_the_fit_on_only_the_measured_rows(self):
        full = _db()
        for i, r in enumerate(full.daily_panels.docs):
            if i % 5 == 0:
                r["x_features"]["schedule_position_ratio"] = None
        only = _db()
        only.daily_panels.docs[:] = [r for r, f in zip(only.daily_panels.docs, full.daily_panels.docs)
                                     if f["x_features"]["schedule_position_ratio"] is not None]
        a, b = _fit(full), _fit(only)
        self.assertIsNotNone(a)
        self.assertEqual(a["beta_coefficients"], b["beta_coefficients"])
        self.assertEqual(a["panel_mu"], b["panel_mu"])
        self.assertEqual(a["panel_sigma"], b["panel_sigma"])
        self.assertEqual(a["training_n_observations"], b["training_n_observations"])

    def test_a_project_with_no_measured_rows_falls_back_instead_of_raising(self):
        db = _db()
        for r in db.daily_panels.docs:
            r["x_features"]["schedule_position_ratio"] = None
        self.assertIsNone(_fit(db))          # the nightly job then takes its cold-start path

    def test_nan_and_a_missing_key_are_not_measured_either(self):
        db = _db()
        db.daily_panels.docs[0]["x_features"]["complaint_velocity_14d"] = float("nan")
        del db.daily_panels.docs[1]["x_features"]["days_since_last_violation"]
        out = _fit(db)
        self.assertIsNotNone(out)
        self.assertTrue(all(v == v for v in out["panel_mu"].values()))


if __name__ == "__main__":
    unittest.main()
