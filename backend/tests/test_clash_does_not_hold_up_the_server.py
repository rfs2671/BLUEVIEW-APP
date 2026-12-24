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


@pytest.mark.parametrize("seed", range(20))
def test_what_is_passed_over_for_its_distance_would_have_given_nothing(seed):
    """The quick test of a pipe or a hole against a member's box never drops a pair the measuring would have found."""
    import random
    from lib import plan_clash_concrete as X
    rnd, near, far = random.Random(seed), 0, 0
    for _ in range(400):
        ppi = rnd.choice([0.75, 1.125, 1.5, 3.0])
        w, h, a = rnd.uniform(2, 60), rnd.uniform(2, 60), rnd.choice([0, 0, 0.3, 1.1])
        turn = lambda x, y: [x * X.math.cos(a) - y * X.math.sin(a), x * X.math.sin(a) + y * X.math.cos(a)]
        poly = [turn(*q) for q in ((0, 0), (w, 0), (w, h), (0, h))]
        x, y = rnd.uniform(-90, 120), rnd.uniform(-90, 120)
        if rnd.random() < 0.5:
            fp = {"type": "circle", "x": x, "y": y, "r": rnd.uniform(1, 12)}
        else:
            p, q = rnd.uniform(2, 40), rnd.uniform(2, 40)
            fp = {"type": "polygon", "x": x, "y": y, "w": p, "h": q, "polygon": [[x + i * p / 2, y + j * q / 2] for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]}
        t = {"footprint_arch": dict(fp, size_confirmed=rnd.random() < 0.3), "source": rnd.choice(["riser", "sleeve"]), "printed_size_in": rnd.choice([None, 6, [12, 30], 48])}
        if X.out_of_reach(t, X.reach_of(t, ppi), [min(q[0] for q in poly), min(q[1] for q in poly), max(q[0] for q in poly), max(q[1] for q in poly)]):
            far += 1
            assert X.vertical_entry(t, poly, ppi, {"residual_in": 1.0}) is None, (t, poly, ppi)
        else:
            near += 1
    assert far > 40 and near > 40


def _rows_plainly(S, x, y, ppi, base, half):
    """The rows of lines, every line looked at for every row: what the quick way has to give."""
    import math
    import numpy as np
    from lib.plan_clash_rooms import _angles
    c, s = math.cos(math.radians(base)), math.sin(math.radians(base))
    q = S[np.abs((_angles(S) - base + 90.0) % 180.0 - 90.0) <= 2.0]
    left = []
    for a, b, e, f in q.tolist():
        u0, u1 = ((a - x) * c + (b - y) * s) / ppi, ((e - x) * c + (f - y) * s) / ppi
        v = (-(a + e - 2 * x) * s + (b + f - 2 * y) * c) / 2.0 / ppi
        if abs(v) <= half:
            left.append((v, min(u0, u1), max(u0, u1)))
    left.sort(key=lambda t: t[1] - t[2])
    out = []
    while left:
        v0 = left[0][0]
        mine, left = [t for t in left if abs(t[0] - v0) <= 0.45], [t for t in left if abs(t[0] - v0) > 0.45]
        runs = []
        for _v, lo, hi in sorted(mine, key=lambda t: t[1]):
            if runs and lo <= runs[-1][1] + 3.0:
                runs[-1][1] = max(runs[-1][1], hi)
            else:
                runs.append([lo, hi])
        out.append((v0, [tuple(r) for r in runs]))
    return sorted(out)


@pytest.mark.parametrize("seed", range(25))
def test_the_rows_of_lines_are_what_a_plain_reading_gives(seed):
    import random
    import numpy as np
    from lib.plan_clash_rooms import _rows
    rnd = random.Random(seed)
    base, ppi = rnd.choice([0, 0, 30, 90]), rnd.choice([1.125, 1.5])
    S = []
    for _ in range(rnd.randint(1, 160)):
        v, u, long = rnd.choice([rnd.uniform(-60, 60), round(rnd.uniform(-60, 60)) * 1.0]), rnd.uniform(-90, 90), rnd.uniform(0.3, 60)
        a = X_turn(base if rnd.random() < 0.8 else base + rnd.uniform(5, 85))
        S.append([*a(u, v), *a(u + long, v)])
    S = np.array(S)
    got, want = _rows(S, 3.0, -2.0, ppi, base, 40.0), _rows_plainly(S, 3.0, -2.0, ppi, base, 40.0)
    assert [(round(v, 6), [(round(a, 6), round(b, 6)) for a, b in r]) for v, r in got] == [(round(v, 6), [(round(a, 6), round(b, 6)) for a, b in r]) for v, r in want]


def X_turn(deg):
    import math
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return lambda u, v: (u * c - v * s, u * s + v * c)
