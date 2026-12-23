"""Four things seen on the real screens (2026-12-22): an answer dated in UTC, "agrees" written over two different
structural thicknesses, and answer buttons too long to show both choices."""
from __future__ import annotations

from datetime import date, datetime, timezone

import re
import pytest

from lib import plan_dates
from lib import plan_deck_height as dh
from lib import plan_disagree as pdis
from lib import plan_spot_questions as spots
from lib import plan_wall_confirm as walls
from tests.test_deck_review_1133g import S3, Job, arch, iv, note, rec

U = timezone.utc


@pytest.mark.parametrize("moment,day", [
    (datetime(2026, 12, 23, 4, 0, tzinfo=U), date(2026, 12, 22)),          # 11 PM on the 22nd, winter
    (datetime(2026, 7, 2, 3, 0, tzinfo=U), date(2026, 7, 1)),              # 11 PM on the 1st, summer
    (datetime(2026, 3, 8, 4, 30, tzinfo=U), date(2026, 3, 7)),             # 11:30 PM before the clocks go forward
    (datetime(2026, 3, 9, 4, 30, tzinfo=U), date(2026, 3, 9)),             # 12:30 AM after: still winter time would say the 8th
    (datetime(2026, 11, 2, 4, 30, tzinfo=U), date(2026, 11, 1)),           # 11:30 PM after the clocks go back
    (datetime(2026, 12, 23, 4, 0), date(2026, 12, 22)),                    # a stored time with no zone is UTC
    ("2026-12-23T04:00:00Z", date(2026, 12, 22)),
    ("2026-12-23", date(2026, 12, 23)),                                    # a day with no time stays that day
    (date(2026, 12, 23), date(2026, 12, 23)),
])
def test_a_stored_time_prints_the_day_it_was_where_the_job_is(moment, day):
    assert plan_dates.local_day(moment) == day


def test_a_project_zone_is_used_when_given_and_a_bad_one_is_new_york():
    late = datetime(2026, 12, 23, 4, 0, tzinfo=U)
    assert plan_dates.local_day(late, "Europe/London") == date(2026, 12, 23)
    assert plan_dates.local_day(late, "Nowhere/Else") == date(2026, 12, 22)
    assert plan_dates.local_day("not a date") is None and plan_dates.local_day(None) is None


LATE = datetime(2026, 12, 23, 4, 0, tzinfo=U)


def test_slab_wall_and_spot_answers_print_the_local_day():
    assert dh.when(LATE) == "Dec 22, 2026"
    assert "Dec 22, 2026" in walls.provenance({"answered_by_name": "Ann", "answered_by_role": "admin", "answered_at": LATE})
    assert spots.when(LATE) == "22 Dec 2026" and spots.when(LATE.isoformat()) == "22 Dec 2026"


# ── two printed thicknesses: the stored note never says "agrees" ────────────────────────────────────────────────

def _two():
    recs = [arch(8.5), rec("S-202", "3RD FLOOR FRAMING PLAN", 'SLAB THICKNESS AT FLOOR, U.O.N.: 8"', "p2"),
            rec(*S3[:2], 'SLAB THICKNESS AT FLOOR, U.O.N.: 10"', "p3")]
    j = Job().build(recs, [iv(2, 3)])
    j.recs = recs
    return j


@pytest.mark.parametrize("chosen", ["8", "10"])
def test_a_pick_between_two_structural_thicknesses_is_recorded_as_a_contradiction(chosen):
    j = _two()
    ask = j.plan()["asks"][0]
    opt = next(o for o in ask["options"] if o["slab_in"] == float(chosen))
    j.answer(ask, opt["id"], name="Ann")
    prov = j.applied()[0]["provenance"]
    assert f'S-202 prints 8", S-203 prints 10". Ann chose {chosen}".' in prov, prov
    assert not re.search(r"\bagrees\b", prov), prov
    lv = {"sheet": "A-301", "title": "S", "levels": [], "intervals": [iv(2, 3)], "proof": True}
    facts, _un = dh.slab_facts_ex(j.recs, storeys=["FLOOR_3"])
    items = pdis.slab_findings(lv, facts, j.qs, j.a)
    said = " ".join(i["sentence"] for i in items if "S-203" in i["sentence"])
    assert f'S-202 prints 8", S-203 prints 10". Ann chose {chosen}".' in said and not re.search(r"\bagrees\b", said), [i["sentence"] for i in items]


# ── short buttons: the slab on the button, the source in the line under it ──────────────────────────────────────

def test_a_button_says_the_slab_and_the_line_under_it_says_where_it_is_printed():
    j = Job().build([arch(8), rec("A-401", "ASSEMBLIES", 'FLOOR TYPE: REGULAR FLOOR | DESCRIPTION: 8.5" IN-CAST MONOLITHIC SLAB', "a4",
                                  disc="AR", rt="schedule")], [iv(2, 3)])
    options = j.screen()[0]["options"]
    assert [o["label"] for o in options] == ['8" slab', '8.5" slab']
    for o in options:
        assert o["source"].startswith("architect's A-") and o["detail"].startswith("Architect's A-")
        assert o["detail"].endswith('.') and ". Walls would be 9'-" in o["detail"], o["detail"]
