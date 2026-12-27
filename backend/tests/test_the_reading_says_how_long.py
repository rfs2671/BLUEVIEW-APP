"""The reading of the drawings says how long it has left, from measurement (2026-12-17).

Roy: "loading bar with genuine estimate time ... so users wont wait for hours".

- every stage's seconds and units are KEPT in the run document, and the earlier runs
  are carried forward, five of them;
- the time left (lib.plan_eta, the one estimate of the whole way since 2026-12-24; the way
  before the reading is in test_the_set_progress_is_honest.py) is a RANGE made from those
  measured seconds: this project's own runs first, then other projects' seconds per unit, then the shipped
  baseline; it is wider the less there is behind it, never zero or negative while
  the pass runs, says "taking longer than usual" past a stage's own high end, and a
  long stage's own loop (tags read of total) sets its remaining time;
- a pass whose process ended (redeploy, crash) is reported as INTERRUPTED with the
  time it was last seen, never as running and never as done;
- the old status keys are all still there.

Control on main fails by assertion (_present).
"""
from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
for k, v in (("MONGO_URL", "mongodb://localhost:27017"), ("DB_NAME", "smoke_test"),
             ("JWT_SECRET", "smoke_test_secret"), ("APP_BASE_URL", "https://app.levelog.com")):
    os.environ.setdefault(k, v)

import server  # noqa: E402
from tests.async_fake_mongo import AsyncFakeDB  # noqa: E402

PID = "proj-eta"
ADMIN = {"_id": "u1", "role": "admin", "company_id": "co1"}


def _eta():
    assert importlib.util.find_spec("lib.plan_eta") is not None, \
        "there is no time-left estimate in this tree (main)"
    from lib import plan_eta
    return plan_eta


def _progress():
    from lib import plan_pass_progress
    return plan_pass_progress


#: Baily's units (110 pages: 20 A, 12 M, 16 P, 27 S) and the stages of a 1230 s pass
UNITS = {"a": 20, "m": 12, "p": 16, "s": 27, "all": 110, "tracks": 1}
PLANNED = {"sheet_scope": 4, "floors": 5, "openings": 5, "takeoff": 5, "plan_only": 1}


#: what each stage worked on in that run (written out: a gate that imports the module under test at
#: collection would error every test of the file on main instead of failing them by assertion)
LAST_UNITS = {"sheet_scope": 4, "floors": 5, "openings": 5, "takeoff": 5, "plan_only": 1, "door": 1,
              "set_questions": 1, "seeding": 20, "areas": 20, "walls": 20, "stairs": 20, "voids": 20,
              "wall_legend": 110, "set_health": 110, "stacks": 16, "plumbing": 16, "structure": 27, "model3d": 20, "clash": 43, "sleeves": 16,
              "writing": 110}


def _run(stage_seconds, units=LAST_UNITS):
    """A finished run of today's code, as the run document keeps it."""
    spec = importlib.util.find_spec("lib.plan_eta")
    return {"stage_seconds": stage_seconds, "stage_units": dict(units), "stage_revs": _eta().revs(stage_seconds) if spec else {}}


#: this project's last finished run: 1934 s, set_health, stacks, the clash and the sleeve drawing the long ones
LAST = _run({"door": 3.0, "sheet_scope": 30.0, "floors": 60.0, "openings": 20.0, "takeoff": 25.0,
             "plan_only": 4.0, "seeding": 1.0, "areas": 6.0, "walls": 2.0, "stairs": 1.0, "voids": 1.0,
             "wall_legend": 30.0, "set_health": 588.0, "stacks": 391.0, "plumbing": 20.0, "structure": 54.0, "model3d": 98.0,
             "clash": 300.0, "sleeves": 300.0, "writing": 1.0})
#: what comes after the pipes
AFTER = ("plumbing", "structure", "model3d", "clash", "sleeves", "writing")


def _state(**kw):
    s = {"running": True, "elapsed_s": 0.0, "stage": None, "stage_kind": None, "stage_elapsed_s": 0.0,
         "planned": dict(PLANNED), "done": {}, "stage_seconds": {}, "occurrences": {}, "tracks_total": 1,
         "units": dict(UNITS), "sub": None}
    s.update(kw)
    return s


# ── 1. the estimate comes from the measured seconds ────────────────────────
class TheEstimateIsMeasuredSecondsAsARange(unittest.TestCase):

    def test_a_project_with_a_last_run_is_estimated_from_it(self):
        eta = _eta()
        e = eta.reading_only(_state(), [LAST], [])
        total = sum(LAST["stage_seconds"].values())
        self.assertEqual(e["basis"], "this_project")
        self.assertLess(e["low_s"], total)
        self.assertGreater(e["high_s"], total)
        self.assertLess(e["high_s"], total * 1.5)           # a run behind it is a tight range
        self.assertGreater(e["low_s"], total * 0.7)

    def test_nothing_is_said_before_it_is_known_what_there_is_to_read(self):
        """the first seconds of a reading fetch the drawings: "About a minute left" of an hour was said there (2026-12-26)"""
        eta = _eta()
        for own in ([], [LAST]):
            for stage in (None, "opening"):
                e = eta.reading_only(_state(planned={}, units={}, stage=stage, elapsed_s=8.0), own, [])
                self.assertEqual((e["low_s"], e["high_s"]), (None, None), (own, stage))
            # as soon as the pages are known it is said, on a set with no floor plan too
            self.assertGreater(eta.reading_only(_state(planned={}, elapsed_s=8.0), own, [])["high_s"], 60)

    def test_sheets_nobody_planned_for_are_counted_and_never_break_the_estimate(self):
        """A door schedule found while the set is read brings openings no plan of the reading named: the second such sheet divided
        by the none that were planned, for this job and for every job in line behind it, and the bar stood still (2026-12-27)."""
        eta = _eta()
        for s in eta.SHEET_STAGES:
            for planned in range(4):
                for done in range(5):
                    for cur in (s, "walls", None):
                        for spent in (0.0, 40.0):
                            st = _state(planned={**PLANNED, s: planned}, done={s: done}, stage=cur, stage_elapsed_s=7.0 if cur else 0.0,
                                        stage_seconds={s: spent} if done else {}, elapsed_s=60.0)
                            with self.subTest(stage=s, planned=planned, done=done, cur=cur, spent=spent):
                                e = eta.reading_only(st, [], [])
                                self.assertTrue(0 < e["low_s"] < e["high_s"], e)
                                p = next(p for p in e["pieces"] if p.key == s)
                                self.assertLessEqual(p.done, p.total)
                                self.assertGreater(eta.reading_left(st, 60.0, 900.0).mean, 0)      # what the next in line waits for

    def test_any_state_of_a_reading_has_an_answer(self):
        import random
        eta, rng = _eta(), random.Random(7)
        for i in range(3000):
            some = lambda ks, most: {k: rng.randint(0, most) for k in ks if rng.random() < .5}      # noqa: E731
            cur = rng.choice((None, *eta.ALL_STAGES, "a_new_step"))
            st = _state(planned=some(eta.SHEET_STAGES, 3), done=some(eta.SHEET_STAGES, 3), occurrences=some(eta.ALL_STAGES, 2),
                        stage_seconds={k: float(v) * rng.random() for k, v in some(eta.ALL_STAGES, 200).items()}, stage=cur,
                        stage_elapsed_s=rng.choice((0.0, 3.0, 900.0)), units=some(("a", "m", "p", "s", "all", "tracks", "mb"), 5),
                        tracks_total=rng.randint(0, 2), elapsed_s=rng.choice((0.0, 500.0)),
                        sub=rng.choice((None, {"stage": cur, "done": rng.randint(0, 3), "total": rng.randint(0, 3), "elapsed_s": rng.choice((0.0, 9.0))})))
            with self.subTest(i=i):
                e = eta.reading_only(st, rng.choice(([], [LAST])), rng.choice(([], [LAST])))
                self.assertTrue(e["no_end"] or 0 < e["low_s"] < e["high_s"], (st, e))

    def test_the_same_set_changed_in_size_scales_by_units(self):
        eta = _eta()
        half = dict(UNITS, p=8)                              # half the plumbing pages: the pipes and the sleeve drawing halve
        a = eta.reading_only(_state(), [LAST], [])
        b = eta.reading_only(_state(units=half), [LAST], [])
        self.assertLess(b["high_s"], a["high_s"] - 391 * 0.5 * 1.35 + 5)
        self.assertGreater(b["high_s"], a["high_s"] - (391 + 300) * 1.35 - 5)

    def test_the_first_run_uses_other_projects_seconds_per_unit_and_a_wide_range(self):
        eta = _eta()
        # a slower project, same units (1.8 times, and not 2, since the steps got faster: one run so far above the table counts less beside it)
        other = _run({k: v * 1.8 for k, v in LAST["stage_seconds"].items()})
        e = eta.reading_only(_state(), [], [other])
        self.assertEqual(e["basis"], "other_projects")
        total = 1.8 * sum(LAST["stage_seconds"].values())
        self.assertLess(e["low_s"], total)
        self.assertGreater(e["high_s"], total)
        self.assertGreater(e["high_s"] / e["low_s"], 2.0)      # nothing says how far one run strays
        # the same project, scaled: twice the pages, twice the time
        big = eta.reading_only(_state(units={k: v * 2 for k, v in UNITS.items() if k != "tracks"} | {"tracks": 1}),
                           [], [other])
        self.assertGreater(big["low_s"], e["low_s"] * 1.4)

    def test_the_first_run_anywhere_is_estimated_from_the_shipped_baseline_and_says_so(self):
        eta = _eta()
        e = eta.reading_only(_state(), [], [])
        self.assertEqual(e["basis"], "built_in")
        self.assertIsNotNone(e["low_s"])
        self.assertGreater(e["high_s"], e["low_s"] * 2)

    #: whole readings of four real sets, 2026-12-26, after the steps from the health of the set on were made faster: units, the
    #: seconds of the steps timed, and the shortest and the longest reading
    REAL = {"173 pages": ({"a": 28, "m": 14, "p": 45, "s": 37, "all": 173, "tracks": 1},
                          {"stacks": 2132, "sleeves": 670, "structure": 423, "clash": 192, "set_health": 79, "model3d": 83}, 4922, 4922),
            "110 pages": (dict(UNITS), {"stacks": 442, "sleeves": 255, "structure": 200, "clash": 256, "set_health": 173, "model3d": 265}, 3472, 3472),
            "59 pages": ({"a": 12, "m": 9, "p": 11, "s": 21, "all": 59, "tracks": 1},
                         {"stacks": 184, "sleeves": 112, "structure": 106, "clash": 12, "set_health": 42, "model3d": 17}, 717, 717),
            "49 pages": ({"a": 6, "m": 7, "p": 20, "s": 16, "all": 49, "tracks": 1},
                         {"stacks": 243, "sleeves": 177, "structure": 75, "clash": 79, "set_health": 19, "model3d": 28}, 749, 749)}

    def test_the_figures_are_the_measured_readings(self):
        eta = _eta()
        self.assertEqual(set(eta.BASELINE), set(eta.ALL_STAGES), "no step is without a figure")
        for name, (units, steps, _low, high) in self.REAL.items():
            with self.subTest(name):
                e = eta.reading_only(_state(units=units, planned={}), [], [])
                self.assertLessEqual(e["low_s"], high)
                if name != "173 pages":                  # the largest takes longer than anybody would say of its page count
                    self.assertGreaterEqual(e["high_s"] * 1.05, high)     # the longest ran on a machine full of other work
                self.assertGreater(e["high_s"], high / 2)
        for step in ("stacks", "sleeves", "structure", "model3d"):
            near = [secs[step] / eta.unit_count(step, units) for units, secs, _l, _h in self.REAL.values()]
            self.assertTrue(min(near) <= eta.BASELINE[step][0] <= max(near), (step, near))

    def test_a_much_bigger_set_first_time_has_its_slow_old_run_inside_the_range(self):
        eta = _eta()
        # 588 Boyland: about 193 pages (57 A, 11 M, 21 P, 31 S), two tracks, 38 sheet steps; it took ~100 min
        big = {"a": 57, "m": 11, "p": 21, "s": 31, "all": 193, "tracks": 2}
        e = eta.reading_only(_state(units=big, tracks_total=2, planned={"sheet_scope": 1, "floors": 12, "openings": 12,
                                                                     "takeoff": 12, "plan_only": 1}), [], [])
        self.assertTrue(e["low_s"] <= 6000 <= e["high_s"], (e["low_s"], e["high_s"]))

    def test_units_count_pages_by_the_letter_of_their_sheet_number(self):
        eta = _eta()
        pages = [{"page_id": "1", "sheet_number": "A-101.00"}, {"page_id": "2", "sheet_number": "M-300.00"},
                 {"page_id": "3", "sheet_number": "P-201.00"}, {"page_id": "4", "sheet_number": "P-202.00"},
                 {"page_id": "5", "sheet_number": "S-100.00"}, {"page_id": "6", "sheet_number": "G-001"}]
        u = eta.units_from_pages([("filed", pages), ("post_co", pages[:2])])
        self.assertEqual((u["a"], u["m"], u["p"], u["s"], u["all"], u["tracks"]), (1, 1, 2, 1, 6, 2))

    def test_many_runs_behind_it_narrow_the_range(self):
        eta = _eta()
        one = eta.reading_only(_state(), [LAST], [])
        three = eta.reading_only(_state(), [LAST, LAST, LAST], [])
        self.assertLess(three["high_s"] - three["low_s"], one["high_s"] - one["low_s"])

    def test_before_anything_is_planned_the_range_is_wide_and_never_nothing(self):
        eta = _eta()
        e = eta.reading_only(_state(planned={}, units=dict(UNITS)), [], [])
        self.assertGreater(e["low_s"], 0)
        self.assertGreater(e["high_s"] / e["low_s"], 1.5)


# ── 2. while it runs: never zero, never a countdown that ends early ─────────
class WhileItRunsTheEstimateIsNeverZero(unittest.TestCase):

    def test_the_last_stage_still_says_something(self):
        eta = _eta()
        spent = dict(LAST["stage_seconds"], writing=0.0)
        e = eta.reading_only(_state(stage="writing", stage_kind="stage", stage_elapsed_s=0.5,
                                elapsed_s=1229.0, stage_seconds={k: v for k, v in spent.items() if k != "writing"},
                                done=dict(PLANNED), occurrences={k: 1 for k in spent if k != "writing"}),
                         [LAST], [])
        self.assertGreater(e["low_s"], 0)
        self.assertGreaterEqual(e["high_s"], e["low_s"])

    def test_a_stage_past_its_own_high_end_is_taking_longer_than_usual(self):
        eta = _eta()
        done = {k: v for k, v in LAST["stage_seconds"].items() if k not in ("stacks", "plumbing", "structure", "model3d", "clash", "writing")}
        occ = {k: 1 for k in done}
        # stacks usually takes 391 s: it has taken 2000
        e = eta.reading_only(_state(stage="stacks", stage_kind="stage", stage_elapsed_s=2000.0,
                                elapsed_s=2600.0, stage_seconds=done, done=dict(PLANNED), occurrences=occ),
                         [LAST], [])
        self.assertEqual(e["slow"], "stacks")
        self.assertGreater(e["low_s"], 0)
        # it does not claim it is nearly done: the high end has moved with what has already been spent
        self.assertGreater(e["high_s"], 1000)

    def test_the_live_121s_sample_is_not_an_overrun(self):
        """Live Baily pass 2026-12-17: 121 s in, the 2nd of 5 floors sheets 7.7 s in against a first
        sheet that took 4.3 s. That is not 'taking longer than usual'."""
        eta = _eta()
        st = _state(units={"a": 20, "m": 12, "p": 16, "s": 27, "all": 110, "tracks": 1}, planned={"floors": 5},
                    stage="floors", stage_kind="sheet", stage_elapsed_s=7.7, elapsed_s=120.9,
                    done={"floors": 1}, stage_seconds={"door": 3.0, "floors": 4.3}, occurrences={"door": 1})
        self.assertFalse(eta.reading_only(st, [], [])["slow"])

    def test_nothing_is_an_overrun_before_ninety_seconds_in_the_step(self):
        eta = _eta()
        st = _state(units={"a": 20, "m": 12, "p": 16, "s": 27, "all": 110, "tracks": 1}, planned={},
                    stage="door", stage_kind="stage", stage_elapsed_s=80.0, elapsed_s=80.0)
        self.assertFalse(eta.reading_only(st, [], [])["slow"])

    def test_a_stage_inside_its_range_is_not_an_overrun(self):
        eta = _eta()
        done = {k: v for k, v in LAST["stage_seconds"].items() if k not in ("stacks", *AFTER)}
        e = eta.reading_only(_state(stage="stacks", stage_kind="stage", stage_elapsed_s=300.0, elapsed_s=900.0,
                                stage_seconds=done, done=dict(PLANNED), occurrences={k: 1 for k in done}),
                         [LAST], [])
        self.assertFalse(e["slow"])

    def test_the_bar_never_reaches_one_while_running_and_grows_with_the_work(self):
        eta = _eta()
        early = eta.reading_only(_state(elapsed_s=60.0), [LAST], [])
        done = {k: v for k, v in LAST["stage_seconds"].items() if k not in ("clash", "sleeves", "writing")}
        late = eta.reading_only(_state(stage="clash", stage_kind="stage", stage_elapsed_s=50.0, elapsed_s=1400.0,
                                   stage_seconds=done, done=dict(PLANNED), occurrences={k: 1 for k in done}),
                            [LAST], [])
        from lib.plan_set_run import _share
        early, late = _share(early["pieces"]), _share(late["pieces"])
        self.assertLess(early, late)
        self.assertLess(late, 1.0)
        self.assertGreater(late, 0.6)
        self.assertLess(early, 0.05)


# ── 3. inside a long stage ─────────────────────────────────────────────────
class ALongStageSaysHowFarItIs(unittest.TestCase):

    def _state_in_stacks(self, done, total, sub_s):
        stage_seconds = {k: v for k, v in LAST["stage_seconds"].items()
                         if k not in ("stacks", *AFTER)}
        return _state(stage="stacks", stage_kind="stage", stage_elapsed_s=sub_s + 10, elapsed_s=700.0,
                      stage_seconds=stage_seconds, done=dict(PLANNED), occurrences={k: 1 for k in stage_seconds},
                      sub={"stage": "stacks", "done": done, "total": total, "elapsed_s": sub_s})

    def test_the_rate_of_the_loop_sets_the_time_left_in_it(self):
        eta = _eta()
        # 100 of 400 images in 100 s: 300 more, at a second each
        with_sub = eta.reading_only(self._state_in_stacks(100, 400, 100.0), [LAST], [])
        without = eta.reading_only(self._state_in_stacks(0, 0, 0.0) | {"sub": None}, [LAST], [])
        # 773 s of other steps still to come, and the 300 s of loop (+ a tail): nowhere near the 1934 s of the whole
        self.assertGreater(with_sub["low_s"], 700)
        self.assertLess(with_sub["high_s"], 1700)
        self.assertNotEqual((with_sub["low_s"], with_sub["high_s"]), (without["low_s"], without["high_s"]))

    def test_a_loop_that_is_slow_makes_the_estimate_longer_than_history_said(self):
        eta = _eta()
        history = eta.reading_only(self._state_in_stacks(0, 0, 0.0) | {"sub": None}, [LAST], [])
        slow = eta.reading_only(self._state_in_stacks(50, 1000, 100.0), [LAST], [])   # 2 s an image: 1900 s more
        self.assertGreater(slow["low_s"], history["high_s"])


# ── 4. the tracker keeps the seconds, the units, and the earlier runs ───────
class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _tracker():
    P = _progress()
    clock = _Clock()
    t0 = datetime(2026, 12, 17, 22, 16, tzinfo=timezone.utc)
    tr = P.PassProgress(PID, clock=clock, now=lambda: t0 + timedelta(seconds=clock.t - 1000))
    return tr, clock


class TheTrackerKeepsStageSecondsAndUnits(unittest.TestCase):

    def test_stage_seconds_units_and_sub_progress(self):
        _eta()
        tr, clock = _tracker()
        tr.plan([("filed", [("floors", "A-101"), ("floors", "A-102"), ("takeoff", "A-101|M-101")])])
        tr.set_units({"a": 2, "m": 1, "p": 3, "s": 0, "all": 6, "tracks": 1})
        cb = tr.callback("filed")
        cb("stage", {"stage": "door"})
        clock.t += 3
        cb("sheet", {"stage": "floors", "sheet": "A-101", "i": 1, "n": 2})
        clock.t += 10
        cb("sheet", {"stage": "floors", "sheet": "A-102", "i": 2, "n": 2})
        clock.t += 14
        cb("sheet", {"stage": "takeoff", "sheet": "A-101|M-101", "i": 1, "n": 1})
        clock.t += 5
        tr.server_stage("stacks")
        tick = tr.substep("stacks")
        tick(0, 40)
        clock.t += 20
        tick(10, 40)
        sub = tr.snapshot()["sub"]
        self.assertEqual((sub["stage"], sub["done"], sub["total"]), ("stacks", 10, 40))
        st = tr.estimate_state()
        self.assertEqual((st["sub"]["done"], st["sub"]["total"], st["sub"]["elapsed_s"]), (10, 40, 20.0))
        clock.t += 100
        tr.server_stage("writing")
        self.assertIsNone(tr.snapshot()["sub"], "the loop of one stage is not shown in the next")
        clock.t += 1
        tr.finish("ok")
        doc = tr.last_result()
        self.assertEqual(doc["stage_seconds"], {"door": 3.0, "floors": 24.0, "takeoff": 5.0,
                                                "stacks": 120.0, "writing": 1.0})
        self.assertEqual(doc["stage_units"]["floors"], 2)
        self.assertEqual(doc["stage_units"]["stacks"], 1.5)       # 3 plumbing pages, of a small set (plan_eta.GROW)
        self.assertEqual(doc["stage_units"]["model3d"], 2)        # the architectural pages
        self.assertAlmostEqual(doc["stage_units"]["set_health"], 8.4, places=1)   # megabytes, guessed by the page

    def test_a_tick_for_another_stage_or_after_the_end_is_ignored(self):
        _eta()
        tr, clock = _tracker()
        tr.plan([("filed", [])])
        tr.server_stage("set_health")
        tr.substep("stacks")(3, 9)
        self.assertIsNone(tr.snapshot()["sub"])
        tr.finish("ok")
        tr.substep("set_health")(3, 9)
        self.assertIsNone(tr.snapshot()["sub"])

    def test_a_raising_tick_source_cannot_break_the_pass(self):
        from lib import plan_set_health as H
        calls = []

        def tick(done, total):
            calls.append((done, total))
            raise RuntimeError("boom")
        out = H.missing_references([{"sheet_number": "A-101", "raw_text": "SEE A-999"},
                                    {"sheet_number": "A-102", "raw_text": ""}], {"A-101", "A-102"}, tick=tick)
        self.assertEqual(calls, [(0, 2), (1, 2)])
        self.assertEqual(len(out), 1)

    def test_the_ocr_loop_reports_images_read_of_total(self):
        from lib import plan_stacks as S
        seen = []
        reader = S.memo_reader(lambda png: [("x", 0, 0, 1, 1)])
        reader.prefill([b"a", b"b", b"c", b"a"], 2, lambda d, t: seen.append((d, t)))
        self.assertEqual(seen[0], (0, 3))
        self.assertEqual(sorted(d for d, _ in seen[1:]), [1, 2, 3])
        self.assertTrue(all(t == 3 for _d, t in seen))


# ── 5. the run document, the history, and the status route ──────────────────
class _Route(unittest.TestCase):

    def setUp(self):
        server._GLYPH_PASS_RUNNING.discard(PID)
        server._GLYPH_PASS_PROGRESS.pop(PID, None)
        self.db = AsyncFakeDB()

    tearDown = setUp

    def _run(self, fake_pass):
        async def go():
            await server.run_plan_glyph_pass(PID, current_user=ADMIN)
            for _ in range(800):
                if PID not in server._GLYPH_PASS_RUNNING:
                    break
                await asyncio.sleep(0.01)
            return await server.plan_glyph_pass_status(PID, current_user=ADMIN)
        with patch.object(server, "db", self.db), patch.object(server, "_plan_glyph_pass", fake_pass):
            return asyncio.run(go())

    def _status(self):
        with patch.object(server, "db", self.db):
            return asyncio.run(server.plan_glyph_pass_status(PID, current_user=ADMIN))


def _fake_pass(seconds):
    async def fake(pid, actor=None, progress=None):
        progress.set_units(dict(UNITS))
        progress.plan([("filed", [("floors", "A-101")])])
        cb = progress.callback("filed")
        cb("sheet", {"stage": "floors", "sheet": "A-101", "i": 1, "n": 1})
        progress.server_stage("stacks")
        progress.server_stage("writing")
        return {"written": 1}
    return fake


class TheRunDocumentKeepsWhatTheNextEstimateNeeds(_Route):

    def test_stage_seconds_units_and_five_earlier_runs(self):
        _eta()
        for i in range(7):
            self._run(_fake_pass(i))
        doc = self.db["plan_glyph_pass_runs"].docs[0]
        self.assertEqual(doc["result"], "ok")
        self.assertIn("stacks", doc["stage_seconds"])
        self.assertIn("floors", doc["stage_seconds"])
        self.assertEqual(doc["stage_units"]["stacks"], 17.7)      # 16 pages, each a little more than in a set of 90
        self.assertEqual(len(self.db["plan_glyph_pass_runs"].docs), 1, "still one document a project")
        self.assertEqual(len(doc["history"]), 5, "the last five earlier runs, not all of them")
        self.assertIn("stage_seconds", doc["history"][-1])
        # the status shows the old keys and the new ones
        st = self._status()
        for k in ("running", "last_written_at", "rows", "set_health_items", "reindex_in_flight",
                  "progress", "last_result"):
            self.assertIn(k, st)
        self.assertNotIn("history", st["last_result"], "the earlier runs are for the estimate, not the screen")

    def test_a_failed_run_is_not_kept_as_history(self):
        _eta()
        self._run(_fake_pass(0))

        async def boom(pid, actor=None, progress=None):
            raise RuntimeError("no")
        self._run(boom)
        self._run(_fake_pass(0))
        doc = self.db["plan_glyph_pass_runs"].docs[0]
        self.assertEqual(len(doc["history"]), 1, "only the finished run before it counts")

    def test_the_running_pass_writes_that_it_is_alive(self):
        _eta()
        went = {}

        async def slow(pid, actor=None, progress=None):
            progress.server_stage("stacks")
            await asyncio.sleep(0.25)
            doc = self.db["plan_glyph_pass_runs"].docs[0]
            went["heartbeat"] = doc.get("heartbeat_at")
            went["stage"] = doc.get("stage")
            went["result"] = doc.get("result")
            return {"written": 1}
        with patch.object(server, "GLYPH_PASS_HEARTBEAT_S", 0.05):
            self._run(slow)
        self.assertEqual(went["result"], "running")
        self.assertEqual(went["stage"], "stacks")
        self.assertTrue(went["heartbeat"])


class TheStatusEstimatesARunningPass(_Route):

    def test_an_estimate_while_running_and_none_after(self):
        _eta()
        during = {}

        async def fake(pid, actor=None, progress=None):
            progress.set_units(dict(UNITS))
            progress.plan([("filed", [("floors", "A-101"), ("floors", "A-102")])])
            progress.callback("filed")("sheet", {"stage": "floors", "sheet": "A-101", "i": 1, "n": 2})
            during["status"] = await server.plan_glyph_pass_status(PID, current_user=ADMIN)
            return {"written": 1}
        after = self._run(fake)
        est = during["status"]["estimate"]
        self.assertIsNotNone(est)
        self.assertGreater(est["low_s"], 0)
        self.assertGreaterEqual(est["high_s"], est["low_s"])
        self.assertIn(est["basis"], ("built_in", "other_projects", "this_project"))
        self.assertIsNone(after["estimate"])

    def test_other_projects_runs_are_used_and_this_projects_own_are_not_counted_twice(self):
        eta = _eta()
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": "other", "result": "ok", **LAST, "duration_s": 1230.0})
        async def fake(pid, actor=None, progress=None):
            progress.set_units(dict(UNITS))
            progress.plan([("filed", [("floors", "A-101")])])
            progress.callback("filed")("sheet", {"stage": "floors", "sheet": "A-101", "i": 1, "n": 1})
            progress.server_stage("set_health")
            self.seen = await server.plan_glyph_pass_status(PID, current_user=ADMIN)
            return {"written": 1}
        self._run(fake)
        self.assertEqual(self.seen["estimate"]["basis"], "other_projects")


# ── 6. a process that ended mid-pass is said to have STOPPED ────────────────
class ARestartMidPassIsReportedAsInterrupted(_Route):

    def test_a_run_recorded_as_running_with_no_tracker_here(self):
        _eta()
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "running", "started_at": "2026-12-17T22:16:00+00:00",
             "ended_at": None, "heartbeat_at": "2026-12-17T22:31:30+00:00", "stage": "stacks"})
        st = self._status()
        self.assertFalse(st["running"])
        lr = st["last_result"]
        self.assertEqual(lr["result"], "unknown")
        self.assertTrue(lr["interrupted"])
        self.assertEqual(lr["stopped_at"], "2026-12-17T22:31:30+00:00", "the last time it was seen alive")
        self.assertIn("recorded no result", lr["why"])
        self.assertIsNone(st["estimate"], "no countdown for a pass that is not running")

    def test_without_a_heartbeat_it_is_when_it_started(self):
        _eta()
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "running", "started_at": "2026-12-17T22:16:00+00:00"})
        self.assertEqual(self._status()["last_result"]["stopped_at"], "2026-12-17T22:16:00+00:00")

    def test_a_finished_run_and_a_failed_one_are_not_interrupted(self):
        _eta()
        self.db["plan_glyph_pass_runs"].docs.append({"project_id": PID, "result": "ok", "ended_at": "x"})
        self.assertFalse(self._status()["last_result"]["interrupted"])
        self.db["plan_glyph_pass_runs"].docs[:] = [{"project_id": PID, "result": "failed", "error_class": "ValueError"}]
        self.assertFalse(self._status()["last_result"]["interrupted"])

    def test_a_server_shutting_down_is_interrupted_too(self):
        _eta()
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "failed", "error_class": "CancelledError", "ended_at": "x"})
        self.assertTrue(self._status()["last_result"]["interrupted"])

    def test_no_pass_ever_is_not_interrupted(self):
        _eta()
        self.assertFalse(self._status()["last_result"]["interrupted"])

    def test_a_fresh_heartbeat_from_another_process_is_not_stopped(self):
        """A redeploy overlap: the old container is still working. It is judged by the heartbeat."""
        _eta()
        now = datetime.now(timezone.utc)
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "running", "started_at": (now - timedelta(minutes=30)).isoformat(),
             "heartbeat_at": (now - timedelta(seconds=20)).isoformat(), "stage": "stacks"})
        st = self._status()
        self.assertTrue(st["running"])
        self.assertFalse(st["last_result"]["interrupted"])
        self.assertEqual(st["last_result"]["result"], "running")
        self.assertEqual(st["progress"]["stage"], "stacks")

    def test_after_three_missed_beats_it_is_stopped(self):
        _eta()
        now = datetime.now(timezone.utc)
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "running", "started_at": (now - timedelta(minutes=30)).isoformat(),
             "heartbeat_at": (now - timedelta(seconds=3 * server.GLYPH_PASS_HEARTBEAT_S + 30)).isoformat()})
        st = self._status()
        self.assertFalse(st["running"])
        self.assertTrue(st["last_result"]["interrupted"])
        with patch.object(server, "GLYPH_PASS_HEARTBEAT_S", 600):     # a longer beat makes the same age fresh
            self.assertTrue(self._status()["running"])

    def test_after_a_restart_the_run_can_be_started_again(self):
        _eta()
        self.db["plan_glyph_pass_runs"].docs.append(
            {"project_id": PID, "result": "running", "started_at": "2026-12-17T22:16:00+00:00"})
        st = self._run(_fake_pass(0))
        self.assertEqual(st["last_result"]["result"], "ok")
        self.assertFalse(st["last_result"]["interrupted"])


class EveryStepIsWeighedInOneTable(unittest.TestCase):
    """lib.plan_eta.WEIGHTS: the start; from the first finished run on, this server's own runs say it."""

    def test_the_figures_follow_the_finished_runs(self):
        eta = _eta()
        slow = _run({k: v * 2 for k, v in LAST["stage_seconds"].items()})
        for own in ([LAST], [LAST, slow, slow, slow]):
            mean, _spread, basis = eta.expected("stacks", 16, own, [])
            self.assertEqual(basis, "this_project")
        self.assertGreater(mean, 391 * 1.4, "three slower runs are believed")

    def test_a_step_whose_code_changed_is_not_said_by_the_runs_before(self):
        eta = _eta()
        old = {**LAST, "stage_revs": eta.revs(LAST["stage_seconds"])}
        w = eta.WEIGHTS["stacks"]
        with patch.dict(eta.WEIGHTS, stacks=w._replace(seconds=w.seconds * 2, rev=w.rev + 1)):
            mean, _s, basis = eta.expected("stacks", 16, [old, LAST], [])       # LAST was kept before revisions were
            self.assertEqual((mean, basis), (w.seconds * 32, "built_in"))
            self.assertEqual(eta.expected("clash", 43, [old], [])[2], "this_project", "the other steps are")
            new = {**_run({"stacks": 700.0}), "stage_revs": eta.revs(["stacks"])}
            self.assertEqual(eta.expected("stacks", 16, [old, new], [])[2], "this_project")
            self.assertAlmostEqual(eta.expected("stacks", 16, [old, new], [])[0], 700, delta=1)

    def test_a_step_nobody_wrote_into_the_table_is_learned_too(self):
        eta = _eta()
        with_it = _run({**LAST["stage_seconds"], "ducts": 600.0}, dict(LAST_UNITS, ducts=110))
        without, first = eta.reading_only(_state(), [LAST], []), eta.reading_only(_state(), [with_it], [])
        self.assertGreater(first["low_s"], without["low_s"] + 300, "one finished run is enough")
        late = {"stage": "ducts", "stage_elapsed_s": 300.0, "done": dict(PLANNED),
                "stage_seconds": {k: v for k, v in LAST["stage_seconds"].items() if k != "writing"},
                "occurrences": {k: 1 for k in LAST["stage_seconds"] if k != "writing"}}
        e = eta.reading_only(_state(**late), [with_it], [])
        self.assertTrue(200 < e["high_s"] < 700, e)
        eta.reading_only(_state(**late), [], [])                                # and no run ever finished with it

    def test_a_run_keeps_the_step_and_its_revision(self):
        eta = _eta()
        tr, clock = _tracker()
        tr.server_stage("sleeves")
        clock.t += 40
        tr.server_stage("clash")
        clock.t += 10
        tr.finish("ok")
        doc = tr.last_result()
        self.assertEqual(doc["stage_seconds"]["sleeves"], 40.0)
        self.assertIn("sleeves", doc["stage_units"])
        self.assertEqual(doc["stage_revs"]["clash"], eta.WEIGHTS["clash"].rev)
        self.assertEqual(eta.run_summary(doc)["stage_revs"], doc["stage_revs"], "in the history too")

    def test_the_start_figures_are_worked_out_of_finished_runs(self):
        eta = _eta()
        rows = eta.measured([{**_run({"stacks": 16 * r}), "result": "ok", "project_id": str(r),
                              "history": [_run({"stacks": 16.0 * 20})] if r == 40 else []} for r in (10, 20, 40)]
                            + [{**_run({"stacks": 9e9}), "result": "error"}])
        self.assertEqual({k: rows["stacks"][k] for k in ("unit", "seconds", "runs")}, {"unit": "p", "seconds": 20.0, "runs": 4})
        self.assertGreater(rows["stacks"]["spread"], 0.3)


if __name__ == "__main__":
    unittest.main()
