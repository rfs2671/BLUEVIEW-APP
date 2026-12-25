"""When a re-read resolves EVERY refusal the item list comes back empty. That is a finished reading with zero refusals
(the app reads every tag itself): the old READY groups are retired and the screen says so. An UNAVAILABLE or not yet
assessed reading says nothing about the tags: nothing is retired (Codex review of #1136). Synthetic fixtures only."""
import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_a_person_confirms_what_the_drawing_read_cannot_settle import (  # noqa: E402
    PID, MARIA, _evidence, _groups, _no_blockers)
import server  # noqa: E402
from lib import plan_set_health as H  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)


def _list(markers):
    gs = _groups()
    db, _ = _evidence(groups=gs)
    db.plan_set_health.docs[:] = [dict(m, project_id=PID) for m in markers]
    with patch.object(server, "db", db), patch.object(server, "_spot_blockers", _no_blockers):
        return asyncio.run(server.list_spot_questions(PID, current_user=MARIA)), gs


def test_a_finished_reading_with_no_refusals_retires_every_old_group():
    out, gs = _list([H.clean(NOW)])
    assert out["questions"] == [], [q.get("tag") for q in out["questions"]]
    assert len(out["summary"]["read_by_app"]) == len(gs)


def test_a_finished_reading_that_holds_only_other_findings_retires_them_too():
    other = {"kind": "schedule_tag_not_proven", "sheet": "A-402.00", "subject": "F4", "detail": "x", "track": "filed"}
    out, gs = _list([other])
    assert out["questions"] == []


def test_an_unavailable_reading_retires_nothing():
    out, gs = _list([H.unavailable(RuntimeError("x"), NOW)])
    assert out["questions"], "groups were retired on a reading that failed"
    assert out["summary"]["read_by_app"] == []


def test_a_project_never_assessed_retires_nothing():
    out, gs = _list([H.not_assessed()])
    assert out["questions"] and out["summary"]["read_by_app"] == []
