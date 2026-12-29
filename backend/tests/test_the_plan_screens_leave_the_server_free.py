"""The heavy sums behind the plan screens run beside the server's loop, never on it: while one is made everybody else is answered.

Each sum is replaced by one that notes the thread it runs on. On the loop's own thread it would hold every other request."""
import asyncio
import sys
import threading
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]

from plan_run_harness import YieldingDB, server  # noqa: E402

PID = "5f0000000000000000000001"


@pytest.fixture
def db(monkeypatch):
    fake = YieldingDB()
    monkeypatch.setattr(server, "db", fake)
    return fake


def _where(monkeypatch, module, name, answer):
    seen = []

    def noted(*a, **k):
        seen.append(threading.get_ident())
        return answer(*a, **k) if callable(answer) else answer
    monkeypatch.setattr(module, name, noted)
    return seen


def _beside(coro, seen):
    async def go():
        loop = threading.get_ident()
        await coro
        return loop
    loop = asyncio.run(go())
    assert seen, "the sum was not made at all"
    assert loop not in seen, "it was made on the server's own loop"


def test_which_walls_are_asked_about(db, monkeypatch):
    from lib import plan_layer_questions as lq
    seen = _where(monkeypatch, lq, "asked", {"units": [], "not_asked": []})
    _beside(server._layer_inputs(PID), seen)


def test_the_wall_questions(db, monkeypatch):
    from lib import plan_wall_confirm as wc
    seen = _where(monkeypatch, wc, "questions", {"questions": [], "not_asked": []})
    _beside(server._wall_inputs(PID), seen)


def test_the_wall_list(db, monkeypatch):
    from lib import plan_wall_confirm as wc
    seen = _where(monkeypatch, wc, "takeoff", {"apartments": 0, "apartments_settled": 0, "floors": []})
    _beside(server._wall_confirm_progress(PID), seen)


def test_whether_anything_changed_since(db, monkeypatch):
    from lib import plan_takeoff_cache as tc
    seen = _where(monkeypatch, tc, "digest", "x")
    _beside(server._takeoff_summary_fingerprint(PID), seen)


def test_the_floor_marks_of_the_section(db, monkeypatch):
    from lib import plan_floor_to_floor as f2f

    async def ids(*_a, **_k):
        return ["p1"]

    async def rows(*_a, **_k):
        return [{"page_id": "p1", "ordinal": 0}]
    monkeypatch.setattr(server, "_current_record_page_ids", ids)
    monkeypatch.setattr(server, "_section_mark_rows", rows)
    seen = _where(monkeypatch, f2f, "page_marks", [])
    _beside(server._level_evidence(PID, False), seen)


def test_the_counted_places(db, monkeypatch):
    from lib import plan_sheet_check as sc
    from lib import plan_spot_questions as psq
    db[psq.COLLECTION].docs.append({"_id": "g", "project_id": PID, "status": psq.UNASKABLE})
    seen = _where(monkeypatch, psq, "apply_to_records", lambda records, *_a: (records, []))
    monkeypatch.setattr(sc, "mark_open", lambda r: r)
    _beside(server._apply_tag_answers(PID, [], [{"record_type": "glyph"}]), seen)
