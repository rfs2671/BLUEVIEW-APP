"""GET /takeoff-summary carries `left_out`: one {trade, what, count} per Not-checked entry of the plain page,
in the plain short_reason wording (never an internal code). Pure: plan_takeoff_plain.summary()."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402


def _p():
    ref = X.Line("Doors & windows", "DOOR SCHEDULE", "T1", "Building", "", None, "ea", "the filed set", "", "", "", "",
                 "sheets that could carry these symbols could not be read: doors and windows not read: A-105.00 "
                 "(PROPOSED 5TH, 6TH, 7TH FLOOR PLAN) names 3 levels (5, 6, 7) and its drawings are not separated with proof")
    ok = X.Line("Doors & windows", "DOOR SCHEDULE", "T1", "Floor", "PROPOSED 1ST FLOOR PLAN", 4, "ea", "the filed set",
                "A-101.00", "", "", "4 T1", "")
    return PL.plain(X.Takeoff([ok], [ref], None, None), None)


def test_summary_lists_each_not_checked_entry_in_plain_words():
    p = _p()
    s = PL.summary(p)
    assert s["not_checked"] == 1 and s["checked"] == 0
    assert s["left_out"] == [{"trade": "Doors and windows", "count": 1,
                              "what": "not totalled for the building because floors 5-7 could not be counted"}]
    assert sum(e["count"] for e in s["left_out"]) == s["not_checked"]
    assert all(set(e) == {"trade", "what", "count"} for e in s["left_out"])
