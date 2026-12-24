"""The stored clash list is built once, off the event loop; the comparison itself runs in a process of its own on a real set, and a process
that died is a failure that is said."""
import asyncio
import os
import pickle
import sys
import threading
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import server  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from tests import test_clash_route_and_queue as R  # noqa: E402
from tests import test_clash_steel_buildings as T  # noqa: E402


@pytest.fixture
def built(monkeypatch):
    """Which thread built a list, one entry a build."""
    got, real = [], C.route_payload
    monkeypatch.setattr(C, "route_payload", lambda rows: got.append(threading.current_thread()) or real(rows))
    server._CLASH_LISTS.clear()
    yield got
    server._CLASH_LISTS.clear()


def _rows(n=0):
    return [dict(r, _id=f"r{n}-{i}") for i, r in enumerate(R._stored()[1])]


def test_the_list_and_its_pictures_are_built_once(built):
    rows = _rows()
    first = R._get("plan-clash", rows=rows)
    assert first.status_code == 200 and first.json()["items"]
    item = first.json()["items"][0]["id"]
    for _ in range(3):
        assert R._get("plan-clash", rows=rows).json() == first.json()
        assert R._get(f"plan-clash/{item}/crop", rows=rows).status_code == 404        # a steel item of this fixture has no picture
    assert R._get("plan-clash.xlsx", rows=rows).status_code == 200
    assert len(built) == 1


def test_the_build_is_not_on_the_event_loop(built):
    async def go():
        with R.patch.object(server, "db", R._Db(_rows())):
            await asyncio.gather(*(server._clash_payload("proj1") for _ in range(12)))
        return threading.current_thread()
    loop_thread = asyncio.run(go())
    assert len(built) == 1 and built[0] is not loop_thread


def test_a_new_reading_and_a_failed_one_are_shown_at_once(built):
    a, b = _rows(1), _rows(2)
    b = [r for r in b if r["record_type"] != "clash_flag"]
    assert R._get("plan-clash", rows=a).json()["status"] == "ready"
    n = len(R._get("plan-clash", rows=a).json()["items"])
    assert len(R._get("plan-clash", rows=b).json()["items"]) < n
    failed = a + [dict(C.failure_row("why", project_id="proj1", company_id=None, now=R.datetime.now(R.timezone.utc)), _id="f")]
    assert R._get("plan-clash", rows=failed).json()["status"] == "not_ready"
    assert len(server._CLASH_LISTS) == 1                       # one list a project is held


def test_rows_without_an_id_are_never_held(built):
    rows = R._stored()[1]
    R._get("plan-clash", rows=rows), R._get("plan-clash", rows=rows)
    assert len(built) == 2 and not server._CLASH_LISTS


# ── the comparison ─────────────────────────────────────────────────────────

def _job(n=400):
    from lib import plan_clash_run
    st, pl = T.base()
    for f in "123":
        st += [T.member("beam", f, (100, 100, 300, 108)), T.member("shear_wall", f, (500, 100, 506, 200), "SW 1")]
        pl += [T.pipe(f, 200, 104, "S-3"), T.pipe(f, 503, 150, "S-4")] + [T.pipe(f, 900 + 9 * (k % 40), 300 + 9 * (k // 40), f"V-{k}") for k in range(n // 3)]
    pages = [dict(r(f), file_id="x", page_number=1, file_name="x.pdf") for f in "123" for r in (T.a_ref, T.p_ref, T.s_ref)]
    tracks = {p["page_id"]: "filed" for p in pages}
    return plan_clash_run, {"structure": st, "plumbing": pl, "pages": pages, "sleeves": [], "redraw": [], "sleeve_sheets": [], "scales": {}, "skips": [],
                            "facts": {"labels": {}, "dates": {}, "notes": []}, "walls": [], "areas": [], "doors": [], "structure_results": {},
                            "by_track": [("filed", pages)], "page_tracks": tracks, "floor_tracks": tracks, "pair_refusals": []}


def _no_file(page):
    raise FileNotFoundError("no file")


def _said(out):
    now = R.datetime(2026, 12, 23, tzinfo=R.timezone.utc)
    return C.route_payload(C.pass_rows(out["result"], project_id="p", company_id="c", now=now))


def test_a_process_of_its_own_gives_the_same_list(tmp_path, monkeypatch):
    run, job = _job()
    from lib import plan_set_health as H
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 64 << 30)
    monkeypatch.setattr(run, "compare", lambda *a: pytest.fail("compared in the web process"))
    other = asyncio.run(run.run(job, _no_file, str(tmp_path)))
    monkeypatch.undo()
    here = run.compare(pickle.loads(pickle.dumps(job)), _no_file)
    assert _said(other) == _said(here) and _said(here)["items"]


@pytest.mark.parametrize("why", ["small", "off", "memory", "unpicklable"])
def test_it_is_compared_in_a_thread_when_a_process_is_not_right(why, tmp_path, monkeypatch):
    run, job = _job(30 if why == "small" else 400)
    from lib import plan_set_health as H
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: (1 if why == "memory" else 64) << 30)
    if why == "off":
        monkeypatch.setenv(run.SWITCH, "0")
    if why == "unpicklable":
        job["facts"]["x"] = lambda: 1
    out = asyncio.run(run.run(job, _no_file, str(tmp_path), make_pool=lambda n: pytest.fail("a process was started")))
    assert _said(out)["items"]


def _die(*_a):
    os._exit(3)


def test_a_process_that_died_is_a_failure_and_the_work_is_not_repeated_here(tmp_path, monkeypatch):
    run, job = _job()
    from lib import plan_set_health as H
    monkeypatch.setattr(H, "_memory_headroom_bytes", lambda *a: 64 << 30)
    monkeypatch.setattr(run, "compare", lambda *a: pytest.fail("compared in the web process"))
    monkeypatch.setattr(run, "_in_process", _die)
    with pytest.raises(Exception, match="terminated|abruptly"):
        asyncio.run(run.run(job, _no_file, str(tmp_path), make_pool=lambda n: ProcessPoolExecutor(n)))


def test_a_part_that_failed_is_named_and_does_not_sink_the_rest(monkeypatch):
    run, job = _job(30)
    monkeypatch.setattr(C, "more_checks", lambda *a, **k: 1 / 0)
    out = run.compare(job, _no_file)
    assert [w for w, _e in out["trouble"]] == ["coverage"] and out["result"]["flags"]
    assert any("could not be worked out" in str(n) for n in _said(out)["not_checked"])
