"""A plan titled as the existing building's, or as an alternate, is compared when it is the only one, and never makes a place for the engineer."""
import importlib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _t():
    try:
        return importlib.import_module("lib.plan_clash_titles")
    except ImportError as e:
        raise AssertionError(f"no such rule: {e}")


@pytest.mark.parametrize("title,word", [
    ("EXISTING 3RD FLOOR PLAN", "existing"), ("3RD FLOOR PLAN - EXISTING", "existing"), ("EXIST. 3RD FLOOR PLUMBING PLAN", "existing"), ("AS-BUILT 2ND FLOOR PLAN", "existing"),
    ("3RD FLOOR PLAN - ALTERNATE", "alternate"), ("3RD FLOOR PLAN ALT. NO. 2", "alternate"), ("3RD FLOOR PLAN - OPTION B", "alternate"),
    ("3RD FLOOR PLAN", None), ("EXISTING AND PROPOSED 3RD FLOOR PLAN", None), ("3RD FLOOR PLAN (EXISTING TO REMAIN)", None), ("NEW 3RD FLOOR PLAN AT EXISTING BUILDING", None),
    ("ALTERNATE FLOORS PLAN", None), ("COEXISTENCE HALL PLAN", None), ("", None), (None, None)])
def test_which_titles_say_it(title, word):
    assert _t().other_work(title) == word


def test_removals_are_a_demolition_plan():
    from lib import plan_sheet_kind as K
    from lib.plan_sheet_ledger import purpose_of
    assert K.not_whole_why("A-103", "3RD FLOOR REMOVALS PLAN") and purpose_of("3RD FLOOR PLUMBING REMOVALS PLAN") == "a demolition plan"
    assert K.not_whole_why("A-103", "3RD FLOOR PLAN") is None


def _rows(title):
    from lib import plan_clash_more as M
    job = {"pages": [{"page_id": "a", "sheet_number": "A-103.00", "sheet_title": title}, {"page_id": "x", "sheet_number": "A-104.00", "sheet_title": "EXISTING 4TH FLOOR PLAN"}],
           "plumbing": [{"track": "t", "arch_page_id": "a", "plumbing_page_id": "p"}]}
    item = M.item(kind="k", key=(1,), track="t", floors=["3"], sheets=["P-103", "A-103.00"], title="Roof drain", place="East side",
                  story=["P-103 draws it here.", "Flag for engineer review: which plan is right?"], status=M.FLAG, rank=M.FIXTURE, crop=None)
    other = M.item(kind="k", key=(2,), track="t", floors=["2"], sheets=["P-102", "A-102"], title="Floor drain", place="East side", story=["Ask the engineer."],
                   status=M.FLAG, rank=M.FIXTURE, crop=None)
    lines = _t().lines(job)
    from lib import plan_clash as C
    res = {"items": [], "more": [item, other, *lines]}
    rows = [dict(r) for r in res["more"]] + [{"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": datetime.now(timezone.utc).isoformat(), "summary": {}, "limits": []}]
    return C.route_payload(rows), lines


def test_a_place_on_the_plan_of_the_existing_building_is_one_to_check_on_site():
    out, lines = _rows("EXISTING 3RD FLOOR PLAN")
    assert [l["sheet"] for l in lines] == ["A-103"]                          # not of the sheet that nothing was compared with
    drain, floor = [next(i for i in out["items"] if i["title"] == t) for t in ("Roof drain", "Floor drain")]
    assert drain["status"] == "within_tolerance" and floor["status"] == "flag"
    assert "engineer review" not in " ".join(drain["story"]) and any("existing building" in d["value"] for d in drain["detail"])
    assert any("A-103 as the plan of the new work" in str(n.get("line")) for n in out["not_checked"])


def test_a_plain_title_changes_nothing():
    out, lines = _rows("3RD FLOOR PLAN")
    assert not lines and [i["status"] for i in out["items"]] == ["flag", "flag"]
