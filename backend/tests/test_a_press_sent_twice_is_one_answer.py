"""What a slow phone, a long set and a cold server do to the plan screens. The same press sent twice is saved once and answered as
saved; a long reading that gets further is not stopped, a hung one is; eight pictures asked for at once all come; a day
is New York's; the drawing libraries load beside the server, not in it.
Run alone: python -m pytest tests/test_a_press_sent_twice_is_one_answer.py"""
import asyncio
import hashlib
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
for p in (str(BACKEND), str(BACKEND / "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import server  # noqa: E402
import test_column_questions_routes as C  # noqa: E402
import test_layer_questions_routes as L  # noqa: E402
from lib import plan_dates, plan_pass_progress as PP  # noqa: E402


# ── the same press, sent again ───────────────────────────────────────────────

def _press(mod, path):
    h = mod.Harness()
    q = mod.run(h.send("admin", "GET", path)).json()["questions"][0]
    body = {"answer": "yes", "geometry_hash": q["geometry_hash"], "rev": q["rev"], "evidence_hash": q["evidence_hash"]}
    if q.get("choices"):
        body["choice"] = q["choices"][0]["value"]
    send = lambda who, **over: mod.run(h.send(who, "POST", f"{path}/{q['id']}/answer", json={**body, **over}))  # noqa: E731
    return h, q, send


def _twice(mod, path, collection):
    h, _q, send = _press(mod, path)
    first, again = send("admin"), send("admin")
    assert (first.status_code, again.status_code) == (200, 200), again.text
    assert {k: again.json()[k] for k in ("answer", "rev", "evidence_hash", "provenance")} == {k: first.json()[k] for k in ("answer", "rev", "evidence_hash", "provenance")}
    assert len(h.db[collection].docs) == 1 and h.db[collection].docs[0]["rev"] == 1


def test_a_column_answer_sent_twice_is_saved_once():
    _twice(C, "column-questions", C.cq.COLLECTION)


def test_a_layer_answer_sent_twice_is_saved_once():
    _twice(L, "layer-questions", L.lq.COLLECTION)


def test_another_person_or_another_answer_is_still_refused_and_said_in_plain_words():
    h, _q, send = _press(C, "column-questions")
    assert send("admin", answer="not_sure").status_code == 200
    r = send("admin")
    assert r.status_code == 409
    said = r.json()["detail"]["message"] if isinstance(r.json()["detail"], dict) else str(r.json()["detail"])
    assert "You have" in said and "Not sure" in said and "not_sure" not in said
    other = send("pm_full", answer="not_sure")
    assert other.status_code == 409 and "Admin" in str(other.json()["detail"])


# ── a reading that gets further ──────────────────────────────────────────────

def _capped(monkeypatch, body, *, still, whole):
    monkeypatch.setattr(server, "RUN_LOOK_SECONDS", 0.05, raising=False)
    monkeypatch.setenv("PLAN_RUN_STILL_LIMIT_SECONDS", str(still))
    monkeypatch.setenv("PLAN_RUN_TIME_LIMIT_SECONDS", str(whole))
    monkeypatch.setattr(server, "RUN_STOP_SECONDS", 0.2)

    async def go():
        tracker = PP.PassProgress("p")
        server._GLYPH_PASS_PROGRESS["p"] = tracker
        job = {"_id": "j", "kind": "read", "project_id": "p"}

        async def reading(pid, job):
            await body(tracker)
            return "done", None
        with patch.object(server, "_run_reading", reading):
            try:
                return await server._run_capped(job), job
            finally:
                server._GLYPH_PASS_PROGRESS.pop("p", None)
    return asyncio.run(go())


def test_a_long_reading_that_gets_further_is_not_stopped(monkeypatch):
    async def body(t):
        t.server_stage("walls")
        tick = t.substep("walls")
        for n in range(12):
            await asyncio.sleep(0.05)
            tick(n, 12)
    (status, _why), job = _capped(monkeypatch, body, still=0.3, whole=30)
    assert status == "done" and "timed_out" not in job


def test_a_reading_that_stands_still_is_stopped_and_says_so(monkeypatch):
    async def body(t):
        t.server_stage("walls")
        tick = t.substep("walls")
        for _n in range(100):
            await asyncio.sleep(0.04)
            tick(3, 12)                         # says something, and never gets further
    (status, _why), job = _capped(monkeypatch, body, still=0.2, whole=30)
    assert status == "failed" and "did not get any further" in job["timed_out"]


def test_the_usual_limits_let_a_two_hour_reading_end():
    assert server.RUN_TIME_LIMIT_SECONDS > 7410 * 2 and server.RUN_STILL_LIMIT_SECONDS <= 90 * 60


# ── eight pictures at once ───────────────────────────────────────────────────

class _Store:
    def __init__(self, data):
        self.data, self.asked, self.lock = data, 0, threading.Lock()

    def get_object(self, **_kw):
        with self.lock:
            self.asked += 1
        time.sleep(0.05)

        class Body:
            @staticmethod
            def read():
                return self.data
        return {"Body": Body}


def test_pictures_asked_for_at_once_all_get_the_drawing(tmp_path):
    data = os.urandom(200_000)
    store = _Store(data)
    files = {"f": {"r2_key": "k/plan.pdf"}}

    async def go():
        return await asyncio.gather(*(server._spot_pdf(files, "f", hashlib.md5(data).hexdigest()) for _ in range(8)), return_exceptions=True)
    with patch.object(server, "_r2_client", store), patch.object(tempfile, "gettempdir", lambda: str(tmp_path)):
        got = asyncio.run(go())
    assert all(isinstance(g, str) for g in got), got
    assert store.asked == 1 and Path(got[0]).read_bytes() == data
    assert [p.name for p in Path(got[0]).parent.iterdir()] == [Path(got[0]).name]        # nothing half written is left


# ── days, and the libraries ──────────────────────────────────────────────────

def test_an_evening_answer_carries_new_yorks_day():
    late = datetime(2026, 12, 6, 2, 30, tzinfo=timezone.utc)                   # 9:30 in the evening of December 5 in New York
    assert plan_dates.day_words(late) == "Dec 5, 2026"
    assert "Dec 5, 2026" in L.lq.provenance({"answer": "yes", "answered_by_name": "Ann Lee", "answered_at": late, "kind": "x"})


def test_the_drawing_libraries_load_beside_the_server():
    where = []
    real = __import__("importlib").import_module

    def note(name, *a):
        where.append(threading.current_thread() is threading.main_thread())
        return real(name, *a)
    with patch.object(server, "_PLAN_LIBRARIES_LOADED", False), patch("importlib.import_module", note):
        asyncio.run(server._plan_libraries())
    assert where and not any(where)
