"""One progress bar from the tap on Upload to the last result, and it is honest (2026-12-24).

Roy: "Just need to have realistic progress bar how long it actually gonna take".

THE TEST OF THE BAR (the first class): whole runs of many sizes and speeds are replayed on a stand-in clock
(tests/set_run_world.py, which does not know the estimate's own figures). At 10, 25, 50 and 75 in 100 of the
way the real end lies inside the range on the screen in at least 8 of 10 runs, and from 25 on the middle of the
range is off by no more than a quarter for the middle run (30 in 100 at 75) and for 6 of 10 (4 at 75). A plain "time a page so far"
does not pass, so the test can fail.
"""
from __future__ import annotations

import copy
import random
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import page_clock, plan_eta, plan_set_run as R  # noqa: E402
from set_run_world import World, replay, score, situation  # noqa: E402

T0 = datetime(2027, 3, 1, 14, 0, tzinfo=timezone.utc)
RUNS = 90


def _s(iso):
    return (datetime.fromisoformat(iso) - T0).total_seconds()


class TheRealEndIsInsideTheRange(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.worlds = [World(1000 + s, history=s % 3, workers=1 + 2 * (s % 2)) for s in range(RUNS)]
        cls.seen = [replay(w)[0] for w in cls.worlds]

    def _at(self, mark):
        inside, off = [], []
        for w, seq in zip(self.worlds, self.seen):
            t, v = [x for x in seq if x[0] <= w.end * mark][-1]
            lo, hi, left = _s(v["ready_from"]) - t, _s(v["ready_to"]) - t, w.end - t
            inside.append(lo <= left <= hi)
            off.append(abs((lo + hi) / 2 - left) / left)
        return sum(inside) / len(inside), sorted(off)

    def test_the_real_end_is_inside_in_eight_of_ten(self):
        for mark in (.10, .25, .50, .75):
            with self.subTest(at=mark):
                self.assertGreaterEqual(self._at(mark)[0], .80)

    def test_the_middle_is_off_by_no_more_than_a_quarter(self):
        # four real sets took from 0.7 to 15 seconds for one and the same page of the comparison and 27 to 96 for a page of
        # pipes (2026-12-26): the middle cannot be nearer than sets differ, so it is the range that has to hold
        for mark, share in ((.25, .60), (.50, .60), (.75, .40)):
            with self.subTest(at=mark):
                off = self._at(mark)[1]
                self.assertLessEqual(off[len(off) // 2], .30 if mark == .75 else .25)
                self.assertGreaterEqual(sum(o <= .25 for o in off) / len(off), share)

    def test_the_range_is_not_right_by_being_endless(self):
        widths = []
        for w, seq in zip(self.worlds, self.seen):
            t, v = [x for x in seq if x[0] <= w.end * .25][-1]
            widths.append((_s(v["ready_to"]) - t) / max(1.0, _s(v["ready_from"]) - t))
        self.assertLess(sorted(widths)[len(widths) // 2], 3.0)

    def test_a_wrong_figure_in_the_table_corrects_itself_in_the_same_run(self):
        """each step's figure off by a factor of its own, up to twice or half, in twelve tables: what the run has done so
        far says what the rest takes, and how sure that is"""
        worlds = [World(5000 + s) for s in range(30)]

        def held():
            n = {m: 0.0 for m in (.50, .75)}
            for k in range(12):
                r = random.Random(100 + k)
                wrong = {s: w._replace(seconds=w.seconds * 2 ** r.uniform(-1, 1)) for s, w in plan_eta.WEIGHTS.items()}
                with patch.dict(plan_eta.WEIGHTS, wrong):
                    got = score(worlds, lambda f: (lambda e: (e["low_s"], e["high_s"]))(plan_eta.estimate(f)), tuple(n))
                n = {m: n[m] + got[m]["inside"] / 12 for m in n}
            return n
        learned = held()
        self.assertTrue(all(share >= .80 for share in learned.values()), learned)
        with patch.object(plan_eta, "TAUGHT", {k: (0.0, 0.0) for k in plan_eta.TAUGHT}), patch.object(plan_eta, "STRAY_MOST", 1.0):
            taken = held()
        self.assertTrue(all(taken[m] < learned[m] for m in learned), (taken, learned))

    def test_a_step_with_nothing_to_do_does_not_make_the_server_fast(self):
        """a set with no wall legend was through its six floor sheets in no time: "one to six minutes left" of 37 (2026-12-26; the same set takes 749 s since the steps were made faster)"""
        st = {"running": True, "units": {"a": 6, "m": 7, "p": 20, "s": 16, "all": 49, "tracks": 1}, "planned": {"floors": 6, "takeoff": 6},
              "tracks_total": 1, "elapsed_s": 5.0, "stage": "wall_legend", "stage_elapsed_s": 5.0, "occurrences": {}, "done": {}, "stage_seconds": {}}
        before = plan_eta.reading_only(st)
        after = plan_eta.reading_only({**st, "done": {"floors": 6, "takeoff": 6}, "stage_seconds": {"floors": 0.1, "takeoff": 0.1}})
        self.assertGreater(after["low_s"], .7 * before["low_s"])
        self.assertGreater(after["high_s"], 749)

    def test_time_a_page_so_far_does_not_pass(self):
        def naive(f):
            read = sum(len(x.get("timed") or []) for x in f["files"])
            left = sum(len(x.get("to_read") or []) + len(x.get("going") or []) for x in f["files"])
            spent = max([p["at"] for x in f["files"] for p in x.get("timed") or []] or [60.0])
            mid = left * spent / max(read, 1)
            return .8 * mid, 1.2 * mid
        got = score(self.worlds, naive)
        self.assertTrue(any(got[m]["inside"] < .8 for m in got), got)

    def test_the_bar_goes_back_only_with_a_word_about_why(self):
        for w, seq in zip(self.worlds, self.seen):
            for (_t, a), (t, b) in zip(seq, seq[1:]):
                if b["bar"] < a["bar"] - 1e-9:
                    self.assertNotEqual(a["notes"], b["notes"], (w.end, t))

    def test_the_bar_does_not_stand_still_at_the_end(self):
        for seq in self.seen:
            still = 0.0
            for (t, a), (t2, b) in zip(seq, seq[1:]):
                still = still + t2 - t if b["bar"] <= a["bar"] + 1e-6 and a["bar"] > .9 else 0.0
                self.assertLess(still, 300, "over five minutes with a bar that looks finished")
                self.assertLessEqual(b["bar"], R.BAR_MOST)

    def test_when_the_end_moves_much_later_the_reason_is_said(self):
        for seq in self.seen:
            told = _s(seq[0][1]["ready_to"])
            for (t, a), (t2, b) in zip(seq, seq[1:]):
                end = _s(b["ready_to"])
                if b["bar"] < R.FIRST_SHARE:        # hardly anything done: the screen says it is a first estimate
                    self.assertTrue(b["rough"])
                    told = end
                elif end > told + max(300, .25 * (end - t2)):
                    since = [n for n in b["notes"] if n not in seq[0][1]["notes"]]
                    self.assertTrue(since, (t2, told, end))
                    told = end


class TheBarIsWhereTheWorkIs(unittest.TestCase):
    """Control on 521c5e60: the bar took every dip in the share of work done as a new start and ran ahead of it (at
    half time 68 to 80 in 100 in two whole runs), then stood; the first minutes said twice why it takes longer."""

    @classmethod
    def setUpClass(cls):
        cls.runs = []
        real = R._share
        for seed in range(8000, 8024):
            w = World(seed, restart=False, added=False, ahead=0, workers=3)
            shares = []
            with patch.object(R, "_share", lambda p, s=shares: (s.append(real(p)), s[-1])[1]):
                seq, _ = replay(w, 60.0)
            each = len(shares) // len(seq)
            cls.runs.append((w, seq, shares[::each]))

    def test_it_is_never_far_from_the_share_of_work_done(self):
        for w, seq, shares in self.runs:
            for (t, v), share in zip(seq, shares):
                if v["bar"] <= R.BAR_SLOW_FROM:
                    self.assertLess(abs(v["bar"] - share), .12, (t, w.end))

    def test_at_half_time_it_is_about_half_way(self):
        for mark in (.25, .5, .75):
            off = sorted([x for x in seq if x[0] <= w.end * mark][-1][1]["bar"] - mark for w, seq, _ in self.runs)
            self.assertLess(off[-1], .15, "ahead of the time")
            self.assertLess(abs(off[len(off) // 2]), .10)

    def test_another_idea_of_the_work_left_does_not_move_it(self):
        P = plan_eta.Piece
        rest = plan_eta.Rest(100.0, 1.0)
        run = {"bar": None}
        bar, run["bar"] = R._bar(run, [P("pages", 30, 100, 1.0, rest)], False)
        for unit in (4.0, .2, 9.0, 1.0) * 20:                       # the pace swings, nothing is finished
            again, run["bar"] = R._bar(run, [P("pages", 30, 100, 1.0, rest), P("clash", 0, 100, unit, rest)], False)
            self.assertEqual(again, bar)

    def test_the_first_minutes_do_not_explain_a_guess(self):
        for w, seq, _ in self.runs:
            for t, v in seq:
                if v["bar"] < R.FIRST_SHARE:
                    self.assertTrue(v["rough"])
                    self.assertFalse([n for n in v["notes"] if n["words"] in R.LATER_WHY.values()], (t, v["notes"]))


class TheBarIsWorkAndNeverATimer(unittest.TestCase):

    def test_time_alone_does_not_move_it(self):
        w = World(7, restart=False, added=False)
        sit = situation(w, w.index_end * .5)
        run = {"run_id": "r", "opened_at": T0}
        bars = []
        for minutes in range(0, 40, 5):
            v, kept = R.look(run, copy.deepcopy(sit), T0 + timedelta(seconds=w.index_end * .5, minutes=minutes))
            run.update(kept)
            bars.append(v["bar"])
        self.assertLess(max(bars) - min(bars), 1e-9)

    def test_a_step_that_hangs_says_so_and_its_time_never_ends(self):
        w = World(7, restart=False, added=False)
        step, a, _b, _i = next(s for s in w.steps if s[0] == "clash")
        run = {"run_id": "r", "opened_at": T0}
        sit = situation(w, a + 5)
        view = None
        for minutes in (0, 10, 30, 60, 90):
            s2 = copy.deepcopy(sit)
            s2["facts"]["reading"]["pass"]["stage_elapsed_s"] = 60.0 * minutes + 5
            now = T0 + timedelta(seconds=a + 5, minutes=minutes)
            view, kept = R.look(run, s2, now)
            run.update(kept)
            self.assertGreater(_s(view["ready_from"]), (now - T0).total_seconds())
        self.assertTrue(any("longer than usual" in n["words"] for n in view["notes"]), view["notes"])

    def test_a_reading_started_again_goes_back_and_says_it(self):
        w = World(7, restart=False, added=False)
        run = {"run_id": "r", "opened_at": T0}
        t = w.read0 + .8 * (w.read_end - w.read0)
        before, kept = R.look(run, situation(w, t), T0 + timedelta(seconds=t))
        run.update(kept)
        sit = situation(w, w.read0 + 1)
        sit["events"].append(("again:read:2", "The server restarted, so the floor plans are being read again from the start."))
        after, kept = R.look(run, sit, T0 + timedelta(seconds=t + 60))
        self.assertLess(after["bar"], before["bar"])
        self.assertIn("read again", after["notes"][-1]["words"])
        run.update(kept)
        again, _ = R.look(run, sit, T0 + timedelta(seconds=t + 70))
        self.assertGreaterEqual(again["bar"], after["bar"], "it goes back once, not on every look")

    def test_a_file_added_later_is_said(self):
        w = next(World(s, added=True, restart=False) for s in range(50) if len(World(s, added=True).files) > 3)
        seq, _ = replay(w)
        self.assertTrue(any("added" in n["words"] for n in seq[-1][1]["notes"]) or
                        any("added" in n["words"] for _t, v in seq for n in v["notes"]))


class TheWordsArePlain(unittest.TestCase):
    BANNED = re.compile(r"\b(track|registration|residual|glyphs?|stage|tolerance|post-CO|index(ed|ing)?|queue\w*|worker\w*|"
                        r"vision|model call|provider|token|OCR|layout|timeout)\b|\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|\bETA\b|None|nan", re.I)

    def test_no_jargon_anywhere(self):
        said = set(R.LATER_WHY.values()) | {w for _k, w, _p in R.STEPS}
        for s in range(12):
            for _t, v in replay(World(s), every=120)[0]:
                said |= {v["words"], v["detail"]} | {n["words"] for n in v["notes"]} | {p["words"] for p in v["parts"]}
        for w in said:
            self.assertIsNone(self.BANNED.search(w), w)

    def test_every_part_says_when_it_is_there(self):
        w = World(7, restart=False, added=False, questions=3)
        for t in (w.index_end * .5, (w.read0 + w.read_end) / 2, (w.read_end + w.end) / 2):
            v, _ = R.look({"run_id": "r", "opened_at": T0}, situation(w, t), T0 + timedelta(seconds=t))
            self.assertEqual([p["key"] for p in v["parts"]], ["sheets", "results", "questions"])
            self.assertEqual([p["ready"] for p in v["parts"]], [t >= w.index_end, t >= w.read_end, False])
            for p in v["parts"]:
                self.assertEqual(p["ready"], p["ready_to"] is None)

    def test_a_view_nobody_renews_is_not_shown_as_live(self):
        v, kept = R.look({"run_id": "r", "opened_at": T0}, situation(World(7), 100.0), T0)
        run = {"run_id": "r", "state": R.OPEN, **kept}
        self.assertFalse(R.served(run, T0 + timedelta(seconds=30))["asleep"])
        late = R.served(run, T0 + timedelta(seconds=120))
        self.assertTrue(late["asleep"])
        self.assertIn("Nothing is lost", late["asleep_words"])
        self.assertIsNone(R.served(None, T0))


class WhatAPhoneSaysIsMadeSafe(unittest.TestCase):

    def test_names_and_sizes(self):
        got = R.clean_files([{"name": " A\n.pdf ", "size": 10, "sent": 99}, {"name": "", "size": 1}, "x", {"name": "b" * 900, "size": "7"},
                             {"name": "c", "size": "many"}, {"name": "d", "size": -5, "sent": -1}, {"name": "e", "size": float("inf")}])
        self.assertEqual([(len(f["name"]), f["size"], f["sent"]) for f in got], [(6, 10, 10), (200, 7, 0), (1, 0, 0)])
        self.assertEqual(R.clean_files("no"), [])
        self.assertEqual(len(R.clean_files([{"name": str(i), "size": 1} for i in range(1000)])), R.MOST_FILES)


class AFileIsWeighed(unittest.TestCase):

    def test_the_content_is_counted_without_holding_it(self):
        import io
        import zlib
        from pypdf import PdfWriter
        from pypdf.generic import NameObject, StreamObject
        w = PdfWriter()
        for body in (b"BT (words) Tj ET\n" + b"0 0 m 5 5 l S\n" * 200_000, b"q Q"):
            page = w.add_blank_page(612, 792)
            s = StreamObject()
            s._data = zlib.compress(body)
            s[NameObject("/Filter")] = NameObject("/FlateDecode")
            page[NameObject("/Contents")] = w._add_object(s)
        out = io.BytesIO()
        w.write(out)
        got = page_clock.weigh(io.BytesIO(out.getvalue()))
        self.assertAlmostEqual(got[0][0], 2.8, delta=.05)
        self.assertEqual(got[0][1], page_clock.DRAWING)
        self.assertLess(got[1][0], .01)
        self.assertEqual(page_clock.weigh(io.BytesIO(b"not a pdf")), [])


class FewerAtOnceWhenTheServiceTurnsUsAway(unittest.TestCase):

    def test_it_goes_down_and_comes_back(self):
        s = page_clock.SideBySide(3)
        self.assertEqual([s.page(True) for _ in range(4)], [2, 1, 1, 1])
        self.assertEqual([s.page(False) for _ in range(9)], [1, 1, 1, 2, 2, 2, 2, 3, 3])

    def test_never_above_three_nor_below_one(self):
        r, s = random.Random(3), page_clock.SideBySide(3)
        for _ in range(2000):
            self.assertIn(s.page(r.random() < .3), (1, 2, 3))


class HowManyPagesReallyOpenSideBySide(unittest.TestCase):
    """The machine may give less than its processes promise (memory, other work): what was seen counts."""

    def _seen(self, cpu, wall, workers=3, **k):
        return page_clock.side_by_side_opened([{"open_cpu_s": cpu, "open_wall_s": wall, "opened_pages": 50, **k}], workers)

    def test_one_process_is_one(self):
        self.assertEqual(self._seen(900, 300, workers=1), 1)
        self.assertEqual(page_clock.side_by_side_opened([], 1), 1)

    def test_what_was_seen_is_believed_more_the_longer_it_was_seen(self):
        self.assertAlmostEqual(self._seen(6000, 6000), 1.0, delta=.02)
        self.assertAlmostEqual(self._seen(18000, 6000), 3.0, delta=.02)
        self.assertGreater(self._seen(10, 10), self._seen(1000, 1000))

    def test_never_below_one_nor_above_the_processes(self):
        r = random.Random(7)
        for _ in range(500):
            w = r.randint(2, 3)
            n = self._seen(r.uniform(0, 5000), r.uniform(0, 2000), workers=w, opening=r.random() < .5)
            self.assertTrue(1 <= n <= w, n)


class TheTimeLeftOfAStepNeverRunsOut(unittest.TestCase):

    def test_for_any_usual_time_and_any_time_spent(self):
        r = random.Random(5)
        for _ in range(3000):
            mean, spread = 10 ** r.uniform(0, 4), r.uniform(.05, .9)
            spent = mean * 10 ** r.uniform(-3, 2)
            rest = plan_eta.rest_of(mean, spread, spent)
            self.assertGreater(rest.mean, 0)
            self.assertGreaterEqual(rest.var, 0)
            if spent > 3 * mean:
                self.assertGreater(rest.mean, .05 * spent, (mean, spread, spent))


if __name__ == "__main__":
    unittest.main()
