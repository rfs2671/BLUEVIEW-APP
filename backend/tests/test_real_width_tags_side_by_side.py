"""A real floor plan that tags its doors by width, many of them side by side: which two tags are one pair and which
are two doors, read off the leaves drawn at them. Skipped where the drawing is not on the machine."""
import os
from pathlib import Path

import pytest

from lib import plan_openings as popen
from lib import plan_plan_tags as ppt
from lib.plan_page import PlanPage

PDF = Path(os.environ.get("PLAN_FIXTURE_PDFS", "")) / "plan-set-b-AR.pdf"


@pytest.mark.skipif(not os.environ.get("PLAN_FIXTURE_PDFS") or not PDF.exists(), reason="the drawing is not here")
def test_singles_and_pairs_of_each_width():
    page = PlanPage(str(PDF), 6)
    got = {i["subject"] if i["subject"].endswith("doors") else i["subject"] + " doors": (i["count"], i["counted"]) for i in ppt.page_items(page, [], set())
           if i["class"] == "width"}
    want = {'36" doors': 6, '32" doors': 4, 'pair of 32" doors': 2, 'pair of 26" doors': 4,
            'pair of 27" doors': 2, '30" doors': 11}
    assert {k: got.get(k) for k in want} == {k: (n, True) for k, n in want.items()}


@pytest.mark.skipif(not os.environ.get("PLAN_FIXTURE_PDFS") or not PDF.exists(), reason="the drawing is not here")
def test_each_window_is_one_line():
    fams = {"WINDOW SCHEDULE": {"kind": "window", "tags": ["W1", "W2", "W3"], "widths": {}, "corroborations": {},
                                "qty": {}, "numeric": [], "proof": True, "tier": "schedule_cell", "ambiguous": []}}
    rows = popen.floor_records(PlanPage(str(PDF), 6), fams, None, "sheet scope")["records"]["WINDOW SCHEDULE"]
    assert [r["tag"] for r in rows] == ["W1"] * 12
