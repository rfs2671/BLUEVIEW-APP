"""A made-up building office with a stand-in clock: whole runs, from the tap on Upload to the last
question, of many sizes and speeds. Nothing here reads lib.plan_eta: how long things take in this
world is drawn from the spread of the MEASUREMENTS (live 2026-12-17 to 12-24; the steps of the reading on
four real sets, 2026-12-25 and 26), not from the figures the estimate believes, so the estimate can be wrong here.

World(seed).facts(t) is what a server would know at second t - never what is still to happen."""
from __future__ import annotations

import bisect
import math
import random

LETTERS = ("a", "a", "s", "p", "m", "p", "a", "s")
#: seconds one unit of a reading step took, by sheet, page or megabyte: the middle of the four sets, each set the middle
#: of its runs. From the health of the set on, the whole readings of 2026-12-26 after those steps were made faster (pipes 47, 28, 17 and 12 s
#: a page; structure 11, 7.4, 5 and 4.7; sleeves 16, 15, 10 and 8.9; clash 5.9, 2.3, 2.2 and 0.4; 3D 13, 4.6, 2.9 and 1.4;
#: walls 26, 13, 12 and 6.6)
LIVE = {"door": 3, "sheet_scope": 13, "floors": 15, "openings": 25, "takeoff": 9, "plan_only": 6,
        "areas": 1.9, "wall_legend": 2.1, "walls": 12, "stairs": .8, "voids": 3, "set_questions": 1.0,
        "set_health": 0.53, "stacks": 22.8, "plumbing": .17, "structure": 6.5, "model3d": 3.7, "clash": 2.25, "sleeves": 12.3,
        "writing": 0.03}
#: the steps that take longer the more is drawn on a sheet, all of them on the same sets; and how far one set's step
#: lies from the others beside that (of the logarithm): what there is to compare is a set's own
DRAWN = ("floors", "openings", "walls", "voids", "stacks", "structure", "model3d", "clash", "sleeves")
DENSE, MOOD = .25, {"clash": .8, "model3d": .8, "plumbing": .6, "sheet_scope": .8, "floors": .6, "wall_legend": .55, "walls": .55,
                    "stairs": .8, "voids": 1.0}


def bigger(s, pages):
    """on the sets of 49 and 59 pages these steps took .7 of the middle for each sheet, on those of 110 and 173 1.3 and 1.6"""
    return (pages / 90) ** .5 if s in ("stacks", "structure", "sleeves") else 1.0
PER_SHEET = {"sheet_scope": .1, "floors": .25, "openings": .25, "takeoff": .22, "plan_only": .04}
ORDER = ("door", "sheet_scope", "floors", "openings", "takeoff", "plan_only", "areas", "wall_legend", "walls",
         "stairs", "voids", "set_questions", "set_health", "stacks", "plumbing", "structure", "model3d", "clash", "sleeves",
         "writing")
UNIT = {"door": "one", "areas": "a", "wall_legend": "all", "walls": "a", "stairs": "a", "voids": "a", "set_questions": "one",
        "set_health": "mb", "stacks": "p", "plumbing": "p", "structure": "s", "model3d": "a", "clash": "sp",
        "sleeves": "p", "writing": "all"}
#: what the pass tells while a step runs: a count of a known total from the step's own loop (lib.plan_pass_progress
#: substep), or only the drawings it opened, by what for (looked). Held to server.py by
#: test_the_set_run_tells_the_whole_truth.
TICKS = ("set_health", "stacks", "structure")
LOOKS = {"voids": ("drawings looked at",), "stacks": ("drawings looked at",), "plumbing": ("drawings looked at",), "structure": ("drawings looked at",),
         "clash": ("drawings looked at",), "sleeves": ("drawings looked at",), "wall_legend": ("drawings looked at",),
         "areas": ("drawings looked at",), "walls": ("drawings looked at",), "stairs": ("drawings looked at",),
         "model3d": ("floor plans lined up", "floor plans checked for doors")}


def _revs(stages):
    """these runs are of today's code"""
    from lib import plan_eta
    return plan_eta.revs(stages) if hasattr(plan_eta, "revs") else {}


class World:
    def __init__(self, seed: int, *, history: int = 0, batches: bool = False, restart=None, added=None,
                 ahead=None, questions=None, workers=1):
        r = self.r = random.Random(seed)
        self.batches, self.workers = batches, workers
        self.looks = random.Random(seed + 77).uniform(.6, 1.4)              # drawings a step opens, of those it is counted by
        #: how much of its processes' work the machine really gets done (memory, a busy neighbour)
        self.efficient = r.uniform(.5, 1) if workers > 1 else 1.0
        n = int(round(math.exp(r.uniform(math.log(10), math.log(200)))))
        self.server = math.exp(r.uniform(math.log(.6), math.log(1.8)))       # how slow our processor is today
        self.service = math.exp(r.uniform(math.log(15), math.log(60)))       # seconds a call
        self.wave = (r.uniform(0, .25), r.uniform(1200, 6000), r.uniform(0, 6.3))
        dense = r.gauss(0, DENSE)                                            # one set's own nature
        self.stage_mood = {s: math.exp(r.gauss(0, MOOD.get(s, .28)) + (dense if s in DRAWN else 0)) for s in LIVE}
        self.files, left = [], n
        while left > 0:
            k = min(left, max(1, int(r.gauss(n / 5, n / 12))))
            left -= k
            letter = LETTERS[len(self.files) % len(LETTERS)]
            scanned = r.random() < .06
            pages = []
            for _ in range(k):
                mb = min(66.0, math.exp(r.gauss(math.log(.8), .95)))
                calls = 5 if scanned else r.choices((1, 0, 2, 3), (.70, .10, .15, .05))[0]
                pages.append({"mb": mb, "calls": calls, "letter": letter,
                              "hint": 5 if scanned else 0 if calls == 0 else 1.25})
            self.files.append({"pages": pages, "bytes": sum(p["mb"] for p in pages) * r.uniform(.15, .7) * 1e6 + 2e5})
        self.restart = (r.random() < .08) if restart is None else restart
        self.added = (r.random() < .06 and len(self.files) > 2) if added is None else added
        self.ahead = r.choice((0, 0, 0, 0, 0, 1)) * r.randint(5, 30) if ahead is None else ahead
        self.questions = round(n * r.choice((0, 0, .03, .08))) if questions is None else questions
        self.paces = self._history(history)
        self._run()

    def _history(self, k):
        """k earlier sets of other jobs on this server: other natures, the same server on other days."""
        r, runs, calls, opens = self.r, [], [], []
        for _ in range(k):
            day = self.server * math.exp(r.gauss(0, .15))
            u = {"a": r.randint(4, 50), "p": r.randint(3, 40), "s": r.randint(3, 40), "all": r.randint(20, 180), "one": 1}
            u["sp"], u["mb"] = u["s"] + u["p"], u["all"] * r.uniform(1, 2.4)
            secs, units, dense = {}, {}, r.gauss(0, DENSE)
            for s in ORDER:
                cnt = max(1, round(u["a"] * PER_SHEET[s])) if s in PER_SHEET else u[UNIT[s]]
                units[s] = cnt * bigger(s, u["all"])
                secs[s] = units[s] * LIVE[s] * day * math.exp(r.gauss(0, MOOD.get(s, .28)) + (dense if s in DRAWN else 0))
            runs.append({"result": "ok", "stage_seconds": secs, "stage_units": units, "weighed": True,
                         "stage_revs": _revs(secs)})
            calls.append(math.exp(r.uniform(math.log(15), math.log(60))))
            opens.append(2.4 * day)
        return {"other_runs": runs, "call_s": calls, "open_s": opens, "own_runs": []}

    def _call_s(self, t):
        a, period, at = self.wave
        return self.service * (1 + a * math.sin(t / period * 6.283 + at))

    def _run(self):
        r = self.r
        bps = math.exp(r.uniform(math.log(6e5), math.log(1e7)))
        t = 0.0
        for i, f in enumerate(self.files):                        # the files are sent one after the other
            if self.added and i == len(self.files) - 1:
                t += r.uniform(300, 1500)                         # a drawing remembered later
                f["announced"] = t
            else:
                f["announced"] = 0.0
            f["send0"] = t
            t += f["bytes"] / bps * math.exp(r.gauss(0, .15)) + 1
            f["sent"] = t
        clock = self.ahead_until = self.ahead * self._call_s(0) * 1.2 / 3
        lost = self.lost_at = None
        for f in self.files:
            clock = max(clock, f["sent"]) + r.uniform(1, 12)
            f["open0"] = clock
            hands = [clock] * self.workers
            for p in sorted(f["pages"], key=lambda p: -p["mb"]) if self.workers > 1 else f["pages"]:
                p["open_s"] = (.2 + 2.4 * p["mb"]) * self.server * math.exp(r.gauss(0, .3))
                k = min(range(self.workers), key=hands.__getitem__)
                p["open0"] = hands[k]
                p["opened"] = hands[k] = hands[k] + p["open_s"] / self.efficient
            f["open1"] = clock = max(hands)
            slots, drawing = [clock] * 3, clock
            for i, p in enumerate(f["pages"]):
                k = min(range(3), key=slots.__getitem__)
                if self.batches and i % 3 == 0:
                    slots = [max(slots)] * 3
                begin = max(slots[k], drawing)
                drawing = begin + 2.0 * self.server * math.exp(r.gauss(0, .3))
                p["start"] = slots[k]
                p["draw_s"] = drawing - begin
                p["wait_s"] = (p["calls"] + .3 * r.uniform(.5, 1.5)) * self._call_s(begin) * math.exp(r.gauss(-.12, .5))
                slots[k] = p["end"] = drawing + p["wait_s"]
            clock = max(slots)
            if self.restart and lost is None and r.random() < .4:
                lost = self.lost_at = clock
                clock += r.uniform(60, 200)
            f["done"] = clock
        self.index_end = clock
        c = {"a": 0, "p": 0, "s": 0, "m": 0}
        for f in self.files:
            for p in f["pages"]:
                c[p["letter"]] += 1
        everything = [p for f in self.files for p in f["pages"]]
        self.units = dict(c, all=len(everything), tracks=1, mb=round(sum(p["mb"] for p in everything), 1))
        n = {"one": 1, "a": c["a"], "p": c["p"], "s": c["s"], "sp": c["s"] + c["p"], "all": len(everything),
             "mb": self.units["mb"]}
        clock += r.uniform(1, 12)
        self.read0, self.steps = clock, []
        self.planned = {}
        for s in ORDER:
            cnt = max(1, round(c["a"] * PER_SHEET[s])) if s in PER_SHEET and c["a"] else 0 if s in PER_SHEET else n[UNIT[s]]
            each = LIVE[s] * self.server * self.stage_mood[s] * bigger(s, len(everything))
            if s in PER_SHEET:
                self.planned[s] = cnt
                for i in range(cnt):
                    d = each * math.exp(r.gauss(-.08, .4))
                    self.steps.append((s, clock, clock + d, i))
                    clock += d
            elif cnt:
                self.steps.append((s, clock, clock + cnt * each, None))
                clock += cnt * each
        self.read_end = clock
        self.q = []
        each = 26 * self.server * math.exp(r.gauss(0, .25))
        for _ in range(self.questions):
            clock += each * math.exp(r.gauss(-.05, .35))
            self.q.append(clock)
        self.end = clock

    def facts(self, t: float) -> dict:
        files = []
        for f in self.files:
            if f["announced"] > t:
                continue
            row = {"bytes": f["bytes"], "bytes_left": 0.0}
            if t < f["sent"]:
                gone = max(0.0, (t - f["send0"]) / (f["sent"] - f["send0"]))
                row["bytes_left"] = f["bytes"] * (1 - gone)
                from lib import plan_eta
                pages = plan_eta.guess_file(f["bytes"] / 1e6)
                files.append(dict(row, guessed=True, to_open=pages, to_read=pages))
                continue
            opened = [p for p in f["pages"] if p["opened"] <= t]
            row["to_open"] = [{"mb": p["mb"]} for p in f["pages"] if p["opened"] > t]
            from lib.plan_eta import open_work
            row["opened_work"] = sum(open_work(p["mb"]) for p in opened)
            row["opened_pages"], row["open_cpu_s"] = len(opened), sum(p["open_s"] for p in opened)
            known = t >= f["open1"]
            row["to_read"] = [{"calls": p["hint"] if known or p["hint"] == 5 else 1.35} for p in f["pages"] if p["start"] > t or not known]
            row["going"] = [{"calls": p["hint"], "spent_s": t - p["start"]} for p in f["pages"]
                            if known and p["start"] <= t < p["end"]]
            read = [p for p in f["pages"] if p["end"] <= t]
            row["timed"] = [{"calls": p["calls"], "wait_s": p["wait_s"], "draw_s": p["draw_s"], "at": p["end"]} for p in read]
            row["read_units"] = sum(p["calls"] + .3 for p in read)
            files.append(row)
        sent = [f for f in self.files if f["sent"] <= t]
        from lib import page_clock
        for f, row in zip([f for f in self.files if f["announced"] <= t], files):
            if t >= f["open0"] and f["sent"] <= t:
                row["opening"] = t < f["open1"]
                row["open_wall_s"] = max([p["opened"] for p in f["pages"] if p["opened"] <= t], default=f["open0"]) - f["open0"]
        out = {"files": files, "workers": page_clock.side_by_side_opened(files, self.workers), "paces": self.paces,
               "upload": {"sent": sum(f["bytes"] for f in sent), "seconds": sum(f["sent"] - f["send0"] for f in sent)},
               "ahead_calls": self.ahead * 1.3 * max(0.0, 1 - t / self.ahead_until) if t < self.ahead_until else 0}
        letters = {"a": 0, "m": 0, "p": 0, "s": 0, "all": 0, "mb": 0.0, "tracks": 1}
        for f, row in zip([f for f in self.files if f["announced"] <= t], files):
            pages = row["to_open"] if row.get("guessed") else f["pages"]
            letters[f["pages"][0]["letter"]] += len(pages)
            letters["all"] += len(pages)
            letters["mb"] += sum(p["mb"] for p in pages)
        rd = {"state": "queued", "units": letters}
        if t >= self.read_end:
            rd = {"state": "done"}
        elif t >= self.read0:
            rd = {"state": "running", "pass": self._pass(t)}
        out["reading"] = rd
        done = sum(1 for x in self.q if x <= t)
        state = "done" if t >= self.end or not self.questions else "running"
        out["questions"] = {"state": state, "pages": self.questions if t >= self.read_end else 0, "done": done,
                            "known": t >= self.read_end, "spent_s": (self.q[done - 1] - self.read_end) if done else 0}
        if t < self.read_end:
            out["questions"]["state"] = "later"
        return out

    def _pass(self, t):
        done, secs, occ, cur = {}, {}, {}, None
        for s, a, b, i in self.steps:
            if b <= t:
                secs[s] = secs.get(s, 0.0) + b - a
                if i is None:
                    occ[s] = 1
                else:
                    done[s] = done.get(s, 0) + 1
            elif a <= t:
                cur = (s, a, b)
        out = {"planned": dict(self.planned), "units": dict(self.units), "done": done, "stage_seconds": secs,
               "occurrences": occ, "tracks_total": 1, "stage": cur and cur[0],
               "stage_elapsed_s": t - cur[1] if cur else 0.0, "sub": None}
        if cur and cur[0] in TICKS:
            k = 40
            out["sub"] = {"stage": cur[0], "total": k, "done": int(k * min(1.0, (t - cur[1]) / (cur[2] - cur[1]) / .95)),
                          "elapsed_s": t - cur[1]}
        elif cur and cur[0] in LOOKS:
            what, gone = LOOKS[cur[0]], (t - cur[1]) / (cur[2] - cur[1]) * .999
            n = max(1, round(dict(self.units, sp=self.units["s"] + self.units["p"]).get(UNIT[cur[0]], 1) * self.looks))       # not every page is opened, some twice
            each = [int(n * min(1.0, max(0.0, gone * len(what) - i))) for i in range(len(what))]
            i = min(len(what) - 1, int(gone * len(what)))
            if sum(each):
                out["sub"] = {"stage": cur[0], "total": 0, "done": sum(each), "elapsed_s": t - cur[1],
                              "what": what[i], "of_what": each[i]}
        return out


def score(worlds, say, marks=(.10, .25, .50, .75)):
    """{mark: (share of ends inside the range, median and share-within-a-quarter of the middle's error)}.
    say(facts) -> (low, high) seconds from now."""
    out = {}
    for m in marks:
        inside, off = [], []
        for w in worlds:
            t = w.end * m
            lo, hi = say(w.facts(t))
            left = w.end - t
            inside.append(lo <= left <= hi)
            off.append(abs((lo + hi) / 2 - left) / left)
        off.sort()
        out[m] = {"inside": sum(inside) / len(inside), "middle_off": off[len(off) // 2],
                  "within_quarter": bisect.bisect_right(off, .25) / len(off)}
    return out


def situation(w: World, t: float) -> dict:
    """What lib.plan_set_run.gather makes of second t."""
    f = w.facts(t)
    here = [x for x in w.files if x["announced"] <= t]
    arrived = [x for x in here if x["sent"] <= t]
    now = next((x for x in arrived if x["open0"] <= t < x["done"]), None)
    idx = {"open": t < w.index_end and any(x["done"] > t for x in here), "waiting": False, "name": None, "step": None,
           "opened": 0, "pages": 0, "read": sum(1 for x in arrived for p in x["pages"] if p["end"] <= t),
           "all_pages": sum(len(x["pages"]) for x in here)}
    if now:
        idx.update(name=f"file {w.files.index(now)}", step="open" if t < now["open1"] else "pages",
                   opened=sum(1 for p in now["pages"] if p["opened"] <= t), pages=len(now["pages"]))
    events = [("restart", "The server restarted. Nothing is lost; the pages already read are kept.")] \
        if w.lost_at is not None and t >= w.lost_at + 60 else []
    return {"facts": f, "names": [f"file {w.files.index(x)}" for x in here], "events": events, "limit_until": None,
            "upload": {"files": len(here), "here": len(arrived), "sending": len(arrived) < len(here), "missing": []},
            "index": idx}


def replay(w: World, every: float = 30.0):
    """The whole run as a person sees it: [(second, view)], one look every `every` seconds."""
    from datetime import datetime, timedelta, timezone
    from lib import plan_set_run as R
    t0 = datetime(2027, 3, 1, 14, 0, tzinfo=timezone.utc)
    run, out, t = {"run_id": "r", "opened_at": t0}, [], 0.0
    while t < w.end:
        view, kept = R.look(run, situation(w, t), t0 + timedelta(seconds=t))
        run.update(kept)
        out.append((t, view))
        t += every
    return out, t0
