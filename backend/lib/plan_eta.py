"""How long a set of drawings has left, from the tap on Upload to the last result.

ONE ESTIMATE FOR THE WHOLE WAY. Uploading, opening the files, reading the pages,
reading the plans, the clash and the picture questions are one run (lib.plan_set_run),
and this module says how long is left of it. It replaces the estimate that covered
only the reading of the plans (2026-12-17). Pure: no database, no clock of its own.

NOTHING HERE IS A TIMER. Every number is a count of real work still to do times a
measured time for one piece of it:

  sending   bytes left / the speed of this upload
  opening   megabytes of page content x seconds a megabyte (our own processor)
  pages     expected calls to the reading service x seconds a call, three pages at once
  plans     each step of the reading x its own unit (sheets, megabytes, pages of a trade)
  questions pages to look at x seconds a page

OUR SPEED AND THE SERVICE'S SPEED ARE KEPT APART. Between two live sets the service
differed more than two times while our own time could be told from the drawings.
"Seconds a page" mixes the two and misleads.

WHERE A PACE COMES FROM: the runs before (this project's, else other projects', else
the measured figures in BASELINE) are the starting belief with a spread; what this run
has finished pulls it over, piece by piece. A pace seen in this run also moves the
steps still to come that depend on the same thing (our processor).

THE RANGE is made from the spread that is left: wide while little is known, narrower as
work is finished, never narrower than MIN_SPREAD. A step past its usual time is not
counted down: what is left of it is the average rest of a step that has lasted this long.
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

# ── what every step weighs: THE ONE TABLE ───────────────────────────────────

class Weight(NamedTuple):
    """`unit`: what the step works on. `seconds`: one unit takes this long, before anything was learned. `spread`:
    how far one run strays from it (of the logarithm). `rev`: raised when the step's own code gets slower or faster."""
    unit: str
    seconds: float
    spread: float
    rev: int = 1


#: HOW TO REFRESH IT. Nothing has to be done for a figure to follow this server: every finished run is kept (the steps of
#: a reading in `plan_glyph_pass_runs`, the paces of the rest in `plan_run_paces`). A project's own runs count instead of
#: `seconds` from the first on; other projects' beside it, and the more of them there are the less it counts. The figures
#: here are the start, for a server or a step with no finished run.
#:   a step was CHANGED      raise its `rev`: runs of the old code no longer say how long the new one takes. Put a
#:                           guess in `seconds` (twice as slow: twice the figure) until one run has finished. A wrong
#:                           guess is put right within each reading by the steps already done (TAUGHT).
#:   a step was ADDED        give it a row, at its place in the order. A step that reports itself and has no row is not
#:                           lost: it is learned from finished runs too, by the page, and shown under the floor plans.
#:   new start figures       measured([documents of plan_glyph_pass_runs]) says seconds, spread and number of runs of
#:                           each step in this table's own units. Type them in.
#: Units: "sheet" the sheets the step works on; "tracks" once a drawing set; "a" "p" "s" the architectural, plumbing,
#: structural pages; "sp" both; "mb" megabytes of page content; "all" every page.
#:
#: Measured 2026-12-26 on whole readings of four real sets (173 pages: 28 A 45 P 37 S, 4,922 s; 110: 20 A 16 P 27 S, 3,472 s; 59:
#: 12 A 11 P 21 S, 717 s; 49: 6 A 20 P 16 S, 749 s), after the steps from the health of the set to the sleeve drawing were
#: made faster; the walls from the clock of the same readings; the other steps of the floor plans as
#: measured before that, which these readings agree with. On a busy PC. `seconds` is the middle of the sets, `spread`
#: how far they lie from it: a big plan with much on it takes many times what a small one does, and the run finds that
#: out for itself (reading_pieces: the steps done, and the sheets done of the step that runs). Rooms, walls and doors
#: were timed together and are shared by the times in the logs. The sheets nobody planned for yet and the steps before
#: the plans are as measured live on 2026-12-17; one call to the service: two live sets, about 30 and about 80 s.
WEIGHTS: Dict[str, Weight] = {
    # before the floor plans
    "upload": Weight("byte", 1 / 2.5e6, 0.8),
    "open": Weight("mb", 2.4, 0.40),            # of our processor; and OPEN_S_PER_PAGE for each page
    "draw": Weight("page", 2.0, 0.4),           # the picture of a page and its smaller copy
    "call": Weight("call", 45.0, 0.50),         # one call to the reading service with the storing around it
    # the floor plans, in the order they run: once a set of drawings
    "door": Weight("tracks", 3.0, 0.5),
    "sheet_scope": Weight("sheet", 12.0, 0.9),  # nothing on three sets, 94 on the fourth
    "floors": Weight("sheet", 15.0, 0.7),       # 6 to 27
    "openings": Weight("sheet", 25.0, 0.6, 2),  # not timed by itself since; a drawing without layers takes several times this
    "takeoff": Weight("sheet", 8.0, 0.5),
    "plan_only": Weight("sheet", 6.0, 0.6),
    "seeding": Weight("a", 0.05, 0.8),
    "areas": Weight("a", 1.75, 0.45),
    "wall_legend": Weight("all", 2.0, 0.6),     # 0.9 to 3.4: the set's wall legend is read from EVERY sheet
    "walls": Weight("a", 12.0, 0.6, 2),         # 7 to 26
    "stairs": Weight("a", 0.8, 0.8),
    "voids": Weight("a", 3.0, 1.0, 2),          # 0.1 to 13
    "set_questions": Weight("tracks", 1.0, 0.8),
    # ...and once, after every set
    "set_health": Weight("mb", 0.55, 0.4, 2),    # 0.3 to 0.6
    "stacks": Weight("p", 23.0, 0.4, 2),        # 16 to 34
    "plumbing": Weight("p", 0.2, 0.5),
    "structure": Weight("s", 6.5, 0.3, 2),      # 6 to 8: the columns are counted
    "model3d": Weight("a", 4.0, 0.8, 2),        # 1.4 to 13: with the floor heights, the doors and the sleeves read
    "clash": Weight("sp", 2.3, 0.9, 2),         # 0.4 to 6: what there is to compare, not how many sheets
    "sleeves": Weight("p", 12.5, 0.4, 2),       # 11 to 14: the sleeve drawing of each floor
    "writing": Weight("all", 0.03, 0.6),
    # after them
    "question": Weight("page", 30.0, 0.4),      # a page looked at again for the picture questions
}
#: A SET OF MORE SHEETS IS A BIGGER BUILDING, AND EACH OF ITS SHEETS TAKES LONGER TOO in these steps: a page of pipes took
#: 12 to 17 s on the sets of 49 and 59 pages, 28 on that of 110 and 47 on that of 173. Their figure is that of a set of
#: SET_PAGES, and a page counts for (pages of the set / SET_PAGES) ** GROWS of one.
GROW, SET_PAGES, GROWS = ("stacks", "structure", "sleeves"), 90.0, 0.5
#: a step that has no row
UNLISTED = Weight("all", 0.5, 1.0)

NOT_READING = ("upload", "open", "draw", "call", "question")
ALL_STAGES = tuple(s for s in WEIGHTS if s not in NOT_READING)
SHEET_STAGES = tuple(s for s in ALL_STAGES if WEIGHTS[s].unit == "sheet")
#: Stages that run once, after every track, in the server.
SERVER = ALL_STAGES[ALL_STAGES.index("set_health"):]
#: Stages that run once per drawing track (the filed set, the owner's set).
PER_TRACK = tuple(s for s in ALL_STAGES if s not in SERVER and s not in SHEET_STAGES)
#: A stage that is not counted in sheets, and what it works on.
STAGE_UNIT = {s: WEIGHTS[s].unit for s in ALL_STAGES if s not in SHEET_STAGES}
BASELINE: Dict[str, Tuple[float, float]] = {s: (WEIGHTS[s].seconds, WEIGHTS[s].spread) for s in ALL_STAGES}
#: how many drawings a step opens for each unit it counts: the model step lines each floor plan up and then looks at its
#: doors; the sleeve drawing opens the plan of the pipes and what lies under it
LOOKS_AT_EACH = {"wall_legend": 1, "model3d": 2, "sleeves": 3}
#: ...and the steps that take as long as they open them. The sleeve drawing opens most of its own in the first fifth of
#: its time: how far it is does not follow from them
PACE_BY_LOOKS = ("wall_legend", "model3d")

KEEP_RUNS = 5
#: LEARNED WITHIN THE JOB, so that a figure that is wrong for this set, this server or this week's code corrects itself:
#: {where the figures come from: (how far off they may all be together, how much of what the finished steps show is
#: taken over to the steps to come)}. This project's own times were measured here and are moved the least.
TAUGHT = {"built_in": (0.60, 1.0), "other_projects": (0.50, 1.0), "this_project": (0.30, 0.5)}
#: what the finished steps show of the others is never closer than this
TAUGHT_LEAST = 0.15
#: ...and where the finished steps strayed from it each its own way, so may those to come: their spread grows, by this much
#: at most, once as many steps strayed as this
STRAY_MOST, STRAY_SURE = 2.5, 1.5
#: a step that only tells the drawings it opened: how far off the number it will open may be
LOOKS_SPREAD = 0.45
#: a step that took less than this part of its figure had nothing to do
NOTHING_TO_DO = 0.05
#: ...and before any step has finished, how far all of them may be off together: a set with more on each sheet
DRAWN_OFF = 0.30
#: how much of that is in the steps still to come beside what each strays by itself
TOGETHER = 0.80

#: of the architectural pages, how many each sheet step works on, until the reading has planned them
SHEET_GUESS = {"sheet_scope": 0.1, "floors": 0.25, "openings": 0.25, "takeoff": 0.25, "plan_only": 0.05}

OPEN_S_PER_MB, OPEN_SPREAD = WEIGHTS["open"].seconds, WEIGHTS["open"].spread
#: seconds of our processor to open one page whatever its weight
OPEN_S_PER_PAGE = 0.3
DRAW_S, DRAW_SPREAD = WEIGHTS["draw"].seconds, WEIGHTS["draw"].spread
CALL_S, CALL_SPREAD = WEIGHTS["call"].seconds, WEIGHTS["call"].spread
#: a page that makes no call still has its picture stored and its words written: this part of a call
PAGE_BASE = 0.3
#: one page's own scatter around the pace, and how far the service drifts within a run
PAGE_SCATTER, CALL_DRIFT, OPEN_SCATTER, OPEN_DRIFT = 0.55, 0.15, 0.35, 0.08
#: at the end of a file the last page of the three keeps the next file waiting: part of one page
LAST_PAGE = 0.2
#: calls a page makes when nothing is known of it but its file
CALLS_GUESS = 1.6
#: how many of a set's pages are looked at again for the picture questions, before the reading says which
QUESTION_S, QUESTION_SPREAD, QUESTION_SHARE = WEIGHTS["question"].seconds, WEIGHTS["question"].spread, 0.04
#: ...and the late end leaves room for this many until then: nobody knows if there are any
QUESTION_LEAST = 3
#: the upload's speed before the first bytes are timed (bytes a second)
UPLOAD_BPS, UPLOAD_SPREAD = 1 / WEIGHTS["upload"].seconds, WEIGHTS["upload"].spread

PAGES_AT_ONCE = 3
#: how much of the likely ends the range covers, in standard deviations, and its least half width
RANGE_Z = 1.65
#: what goes wrong makes a set late, seldom early: the range reaches this much further to the late side, and EARLY more
#: while all the work is still to come. Measured on 120 made-up sets (2026-12-25): with neither the end was past the
#: range in up to 15 of 100, before it in 3
LATE, EARLY = 1.4, 0.4
MIN_SPREAD = 0.06
MIN_REMAINING_S = 30.0
#: a step this many deviations past its usual time, and at least this long, is "taking longer than usual"
OVERRUN_Z, OVERRUN_MIN_S = 1.6, 90.0


def units_from_pages(by_track: Sequence[Tuple[str, Sequence[dict]]]) -> Dict[str, int]:
    """What the stages work on: distinct pages by sheet-number letter (a, m,
    p, s, e/other counted in all) and the number of tracks."""
    seen: Dict[str, str] = {}
    for _t, pages in by_track:
        for p in pages:
            key = str(p.get("page_id") or p.get("_id") or id(p))
            seen.setdefault(key, str(p.get("sheet_number") or "").strip().lower()[:1])
    out = {"a": 0, "m": 0, "p": 0, "s": 0, "all": len(seen), "tracks": max(1, len(list(by_track)))}
    for letter in seen.values():
        if letter in out:
            out[letter] += 1
    return out


def unit_count(stage: str, units: Dict[str, Any]) -> float:
    """How much work a step has, in the unit of its row (and how much each page of it counts for: GROW)."""
    n = _pages_of(stage, units)
    every = float((units or {}).get("all") or 0)
    return n * min(2.0, max(0.5, (every / SET_PAGES) ** GROWS)) if stage in GROW and every else n


def _pages_of(stage: str, units: Dict[str, Any]) -> float:
    u = STAGE_UNIT.get(stage, UNLISTED.unit)
    units = units or {}
    if u == "sp":
        return float(units.get("s") or 0) + float(units.get("p") or 0)
    if u == "mb":
        return float(units.get("mb") or 0) or float(units.get("all") or 0) * MB_A_PAGE
    return float(units.get(u) or 0)


#: content of a page when nobody weighed it (the four measured sets: 1.0 to 2.6 MB a page)
MB_A_PAGE = 1.4


def stage_units(planned: Dict[str, int], units: Dict[str, int], ran: Iterable[str] = ()) -> Dict[str, float]:
    """{stage: how many units it works on in THIS run}. `ran`: the stages seen, with a row in the table or not."""
    out: Dict[str, float] = {s: int((planned or {}).get(s, 0)) for s in SHEET_STAGES}
    for s, u in STAGE_UNIT.items():
        n = unit_count(s, units)
        out[s] = round(n, 1) if u == "mb" or s in GROW else int(n)
    for s in ran:
        out.setdefault(s, int(unit_count(s, units)))
    return out


def revs(stages: Iterable[str]) -> Dict[str, int]:
    """{stage: the revision of its code}, kept with a finished run."""
    return {s: WEIGHTS[s].rev for s in stages if s in WEIGHTS}


# ── small arithmetic ────────────────────────────────────────────────────────

class Rest(NamedTuple):
    """Seconds left of something: the mean, and the variance around it."""
    mean: float
    var: float


def _phi(x: float) -> float:
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def rest_of(mean: float, spread: float, spent: float) -> Rest:
    """What is left of a step expected to take `mean` seconds (spread of its logarithm `spread`) that
    has already taken `spent`: the average rest of such steps that lasted at least this long. It never
    reaches zero while the step runs, and grows once a step is past its usual time."""
    if mean <= 0:
        return Rest(max(MIN_REMAINING_S / 6, spent * 0.5), (spent * 0.5) ** 2)
    s = max(spread, 0.05)
    if spent <= 0:
        return Rest(mean, mean * mean * (math.exp(s * s) - 1))
    # a step far past its usual time is not the step the spread was measured on: the further past, the less
    # that spread is believed, so that what is left is never said to be moments
    s = max(s, (math.log(spent) - math.log(mean)) / 2.5)
    mu = math.log(mean) - s * s / 2
    z = (math.log(spent) - mu) / s
    if z > 4:
        m = spent * s / z
        return Rest(m, m * m)
    tail = _phi(-z)
    m1 = mean * _phi(s - z) / tail
    m2 = mean * mean * math.exp(s * s) * _phi(2 * s - z) / tail
    return Rest(max(m1 - spent, 1.0), max(m2 - m1 * m1, 1.0))


def steps_past(mean: float, spread: float, spent: float) -> float:
    if mean <= 0 or spent <= 0:
        return 0.0
    return (math.log(spent) - math.log(mean)) / max(spread, 0.05)


def pull(prior: float, prior_spread: float, seen: float, seen_spread: float) -> Tuple[float, float]:
    """The belief after something was seen, both given as a value and the spread of its logarithm."""
    if seen <= 0:
        return prior, prior_spread
    a, b = 1 / max(prior_spread, 1e-3) ** 2, 1 / max(seen_spread, 1e-3) ** 2
    return math.exp((a * math.log(prior) + b * math.log(seen)) / (a + b)), math.sqrt(1 / (a + b))


def _from_history(values: Sequence[float], scatter: float) -> Optional[Tuple[float, float]]:
    vals = [float(v) for v in values if v and v > 0]
    if not vals:
        return None
    logs = [math.log(v) for v in vals]
    own = statistics.pstdev(logs) if len(logs) > 1 else 0.0
    return math.exp(statistics.median(logs)), math.sqrt(scatter ** 2 * (1 + 1 / len(logs)) + own ** 2)


# ── what one step of the reading is expected to take ────────────────────────

#: how far one reading of a set lies from the next of the same set, and one set from another; and how far off a figure of
#: the table may be on this server
OWN_SCATTER, OTHER_SCATTER, FIGURE_OFF = 0.12, 0.40, 0.35


def _clash_told_apart(run: dict) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(seconds, units) of a stored run. Until 2026-12-24 the clash had no step of its own: its seconds are in
    model3d's. Such a run is split as the measured figures split the two, so the clash is counted once."""
    secs, units = run.get("stage_seconds") or {}, run.get("stage_units") or {}
    both, n = secs.get("model3d"), units.get("model3d") or 0
    sp = (units.get("structure") or 0) + (units.get("stacks") or 0)
    if both is None or "clash" in secs or sp <= 0:
        return secs, units
    model, clash = BASELINE["model3d"][0] * n, BASELINE["clash"][0] * sp
    part = float(both) * clash / (model + clash)
    return {**secs, "model3d": float(both) - part, "clash": part}, {**units, "clash": sp}


def _rate(run: dict, stage: str) -> Optional[float]:
    """Seconds a unit of a stored run, or None when it has none (or counted another unit: until
    2026-12-24 set_health was stored by the page, so its megabytes are worked out)."""
    if stage in WEIGHTS and int((run.get("stage_revs") or {}).get(stage) or 1) != WEIGHTS[stage].rev:
        return None                         # the step's code has changed since
    secs, units = _clash_told_apart(run)
    sec, n = secs.get(stage), units.get(stage)
    if sec is None or not n or n <= 0:
        return None
    if STAGE_UNIT.get(stage) == "mb" and not run.get("weighed"):
        n = n * MB_A_PAGE
    return float(sec) / float(n)


def expected(stage: str, n: float, own: Sequence[dict], others: Sequence[dict]) -> Tuple[float, float, str]:
    """(mean seconds, spread, basis) of the whole stage in this run, before anything was seen of it."""
    if n <= 0:
        return 0.0, 0.3, "none"
    ran_here = [r for r in own[-KEEP_RUNS:] if r.get("stage_seconds")]
    got = _from_history([r for r in (_rate(r, stage) for r in ran_here) if r is not None], OWN_SCATTER)
    if got:
        return got[0] * n, got[1], "this_project"
    start = WEIGHTS.get(stage, UNLISTED)
    rates = [r for r in (_rate(r, stage) for r in others) if r]
    if rates:
        # one set says little of another: the figure of the table counts beside the first few of them
        middle, off = pull(start.seconds, max(FIGURE_OFF, start.spread / 2), math.exp(statistics.median(map(math.log, rates))),
                           OTHER_SCATTER / math.sqrt(len(rates)))
        return middle * n, math.hypot(off, OTHER_SCATTER, statistics.pstdev(map(math.log, rates)) / 2), "other_projects"
    return start.seconds * n, start.spread, "built_in"


def measured(runs: Iterable[dict]) -> Dict[str, Dict[str, Any]]:
    """What finished readings (documents of plan_glyph_pass_runs, their own history included) say of each step:
    {step: {unit, seconds, spread, runs}}. For the table above."""
    rates: Dict[str, List[float]] = {}
    for doc in runs:
        for run in [*(doc.get("history") or []), doc]:
            if run is doc and not usable(doc):
                continue
            for s in run.get("stage_seconds") or {}:
                r = _rate(run, s)
                if r:
                    rates.setdefault(s, []).append(r)
    return {s: {"unit": WEIGHTS.get(s, UNLISTED).unit, "seconds": round(statistics.median(r), 3),
                "spread": round(statistics.pstdev([math.log(x) for x in r]), 2), "runs": len(r)} for s, r in rates.items()}


# ── one piece of the way ────────────────────────────────────────────────────

class Piece(NamedTuple):
    """One kind of work: how much of it is done, and what is left of it on the clock."""
    key: str
    done: float
    total: float
    unit_s: float          # clock seconds of one unit, as believed now
    rest: Rest
    slow: bool = False     # past its usual time
    again: bool = False    # a step of the second reading, for drawings that came in during the first


class Pace(NamedTuple):
    value: float
    spread: float
    prior: float           # what it was believed to be before this run


def call_pace(facts: dict) -> Pace:
    """Seconds a call of the reading service. The last twenty pages count most: the service drifts."""
    prior = _from_history((facts.get("paces") or {}).get("call_s") or [], 0.38) or (CALL_S, CALL_SPREAD)
    seen = [p for f in facts.get("files") or [] for p in f.get("timed") or [] if p.get("wait_s")]
    seen.sort(key=lambda p: p.get("at") or 0)
    if not seen:
        return Pace(prior[0], prior[1], prior[0])
    w = [0.93 ** (len(seen) - 1 - i) for i in range(len(seen))]
    units = sum(k * (p.get("calls") or 0) + k * PAGE_BASE for k, p in zip(w, seen))
    value = sum(k * p["wait_s"] for k, p in zip(w, seen)) / max(units, 1e-6)
    n = sum(w) ** 2 / sum(k * k for k in w)
    got = pull(prior[0], prior[1], value, math.sqrt(PAGE_SCATTER ** 2 / n + CALL_DRIFT ** 2))
    return Pace(got[0], got[1], prior[0])


def open_pace(facts: dict) -> Pace:
    """Processor seconds a unit of opening (a megabyte, plus a small part for the page itself)."""
    prior = _from_history((facts.get("paces") or {}).get("open_s") or [], 0.25) or (OPEN_S_PER_MB, OPEN_SPREAD)
    work = spent = n = 0.0
    for f in facts.get("files") or []:
        work += f.get("opened_work") or 0.0
        spent += f.get("open_cpu_s") or 0.0
        n += f.get("opened_pages") or 0
    if work <= 0 or spent <= 0:
        return Pace(prior[0], prior[1], prior[0])
    got = pull(prior[0], prior[1], spent / work, math.sqrt(OPEN_SCATTER ** 2 / max(n, 1) + OPEN_DRIFT ** 2))
    return Pace(got[0], got[1], prior[0])


def open_work(mb: float) -> float:
    """A page's share of opening, in megabytes: its content and the fixed part."""
    return max(float(mb or 0), 0.0) + OPEN_S_PER_PAGE / OPEN_S_PER_MB


def guess_file(size_mb: float) -> List[dict]:
    """The pages of a file nobody has looked into yet, from its size alone."""
    n = max(1, int(round(8 * max(size_mb, 0.2) ** 0.4)))
    mb = max(0.2, min(size_mb * 1.8, n * 4.0)) / n
    return [{"mb": mb, "calls": CALLS_GUESS} for _ in range(n)]


def _pages_clock(units: Sequence[float], going: Sequence[Tuple[float, float]], call_s: float, draw_s: float,
                 at_once: int) -> float:
    """Clock seconds to read pages of `units` calls: `at_once` side by side, each drawn first, one drawn
    at a time. `going`: (units, seconds spent) of the pages under way."""
    slots = [0.0] * max(1, at_once)
    for i, (u, spent) in enumerate(list(going)[:len(slots)]):
        want = u * call_s + draw_s
        slots[i] = max(want - spent, 0.3 * want)
    drawing = 0.0
    for u in units:
        i = min(range(len(slots)), key=slots.__getitem__)
        begin = max(slots[i], drawing)
        drawing = begin + draw_s
        slots[i] = drawing + u * call_s
    end = max(slots)
    todo = list(units) + [u for u, _ in going]
    if len(todo) > 1:
        end += LAST_PAGE * call_s * sum(todo) / len(todo)
    return end


def _index_chain(facts: dict, call_s: float, open_s: float, draw_s: float, bps: float) -> Dict[str, float]:
    """Walk the files in the order they are read: {'end', 'open', 'pages', 'sending'} seconds from now."""
    at = float(facts.get("ahead_calls") or 0) * call_s / PAGES_AT_ONCE + float(facts.get("ahead_mb") or 0) * open_s
    ahead = at
    workers = max(1.0, float(facts.get("workers") or 1))
    side = max(1, int(facts.get("pages_at_once") or PAGES_AT_ONCE))
    arrives = opened = paged = 0.0
    for f in facts.get("files") or []:
        left_b = float(f.get("bytes_left") or 0)
        if left_b > 0:
            arrives += left_b / max(bps, 1.0)
        if f.get("over"):
            continue
        if left_b > 0:
            at = max(at, arrives + 5.0)
        works = [open_work(p.get("mb")) for p in f.get("to_open") or []]
        o = max(sum(works) / workers, max(works, default=0.0)) * open_s
        units = [float(p.get("calls") or 0) + PAGE_BASE for p in f.get("to_read") or []]
        going = [(float(p.get("calls") or 0) + PAGE_BASE, float(p.get("spent_s") or 0)) for p in f.get("going") or []]
        r = _pages_clock(units, going, call_s, draw_s, side) if units or going else 0.0
        at += o + r
        opened += o
        paged += r
    return {"end": max(at, arrives), "open": opened, "pages": paged, "sending": arrives, "ahead": ahead}


def index_pieces(facts: dict) -> Tuple[Rest, List[Piece], Dict[str, Any]]:
    """(what is left until every page is read, the pieces of it, the paces)."""
    calls, opens = call_pace(facts), open_pace(facts)
    up = facts.get("upload") or {}
    sent, took = float(up.get("sent") or 0), float(up.get("seconds") or 0)
    bps, up_spread = UPLOAD_BPS, UPLOAD_SPREAD
    if sent > 0 and took >= 2:
        bps, up_spread = pull(bps, up_spread, sent / took, 0.25 + 0.5 / math.sqrt(1 + took))
    draws = _from_history((facts.get("paces") or {}).get("draw_s") or [], 0.2) or (DRAW_S, DRAW_SPREAD)
    seen = [p["draw_s"] for f in facts.get("files") or [] for p in f.get("timed") or [] if p.get("draw_s")]
    if seen:
        draws = pull(draws[0], draws[1], statistics.mean(seen), 0.5 / math.sqrt(len(seen)) + 0.05)
    base = _index_chain(facts, calls.value, opens.value, draws[0], bps)

    def moved(**k) -> float:
        a = dict(call_s=calls.value, open_s=opens.value, draw_s=draws[0], bps=bps)
        a.update(k)
        return _index_chain(facts, **a)["end"] - base["end"]
    var = moved(call_s=calls.value * math.exp(calls.spread)) ** 2
    var += moved(open_s=opens.value * math.exp(opens.spread)) ** 2
    var += moved(draw_s=draws[0] * math.exp(draws[1])) ** 2
    var += moved(bps=bps * math.exp(-up_spread)) ** 2
    var += (base["ahead"] * 0.4) ** 2
    side = max(1, int(facts.get("pages_at_once") or PAGES_AT_ONCE))
    guessed = 0.0
    read_u = left_u = open_done = open_left = bytes_all = bytes_sent = 0.0
    for f in facts.get("files") or []:
        bytes_all += float(f.get("bytes") or 0)
        bytes_sent += float(f.get("bytes") or 0) - float(f.get("bytes_left") or 0)
        us = [float(p.get("calls") or 0) + PAGE_BASE for p in list(f.get("to_read") or []) + list(f.get("going") or [])]
        left_u += sum(us)
        var += sum((u * calls.value * PAGE_SCATTER / side) ** 2 for u in us)
        works = [open_work(p.get("mb")) for p in f.get("to_open") or []]
        open_left += sum(works)
        open_done += float(f.get("opened_once", f.get("opened_work")) or 0)
        read_u += float(f.get("read_units") or 0)
        if f.get("guessed") and us:
            guessed += (0.5 * (sum(us) * calls.value / side + sum(works) * opens.value)) ** 2
        elif works and us:                       # the calls of a page are known once the file is open
            guessed += (0.15 * sum(us) * calls.value / side) ** 2
    var += guessed
    pieces = []
    if bytes_all > 0:
        pieces.append(Piece("upload", bytes_sent, bytes_all, 1.0 / bps, Rest(base["sending"], 0.0)))
    # what one unit weighs in the bar: the same for the work done and the work left, whatever is left
    per_u, per_o = calls.value / side, opens.value / max(1.0, float(facts.get("workers") or 1))
    pieces.append(Piece("open", open_done, open_done + open_left, per_o, Rest(base["open"], 0.0)))
    pieces.append(Piece("pages", read_u, read_u + left_u, per_u, Rest(base["pages"], 0.0)))
    return Rest(base["end"], var), pieces, {"call": calls, "open": opens, "ahead_s": base["ahead"]}


# ── the reading of the plans, the clash included ────────────────────────────

def reading_pieces(facts: dict, cpu: Tuple[float, float] = (1.0, 0.0)) -> Tuple[Rest, List[Piece], str, float]:
    """(what is left, the steps, the basis, how fast our processor runs against what was expected).

    `facts['reading']`: {state: none|queued|running|done, pass: lib.plan_pass_progress's estimate
    state, units}. `cpu`: the pace of our processor seen while opening the files."""
    rd = facts.get("reading") or {}
    if rd.get("state") in ("done", "off"):
        return Rest(0.0, 0.0), [], "none", cpu[0]
    st = rd.get("pass") or {}
    units = st.get("units") or rd.get("units") or {}
    known = bool(st.get("planned"))
    own = (facts.get("paces") or {}).get("own_runs") or []
    others = (facts.get("paces") or {}).get("other_runs") or []
    planned = st.get("planned") or {s: max(1, round(units.get("a", 0) * g)) if units.get("a") else 0
                                    for s, g in SHEET_GUESS.items()}
    done, spent, occ = st.get("done") or {}, st.get("stage_seconds") or {}, st.get("occurrences") or {}
    tracks = max(1, int(st.get("tracks_total") or units.get("tracks") or 1))
    cur, cur_s = st.get("stage"), float(st.get("stage_elapsed_s") or 0.0)
    sub = st.get("sub") or {}
    past = ALL_STAGES.index(cur) if cur in ALL_STAGES else -1
    rows = []
    # a step with no row in the table: one that ran in the last runs, or runs now
    unlisted = {s: 1 for run in ([own[-1]] if own else others) for s in run.get("stage_seconds") or {}}
    unlisted = [s for s in {**unlisted, **{s: 1 for s in spent}, **({cur: 1} if cur else {})} if s not in ALL_STAGES]
    for s in (*ALL_STAGES[:-1], *unlisted, ALL_STAGES[-1]):
        # the reading may do sheets nobody planned for (a door schedule that is only found while it reads): what was done, and the
        # sheet under way, are of the step's work as well
        n = float(max(planned.get(s, 0), done.get(s, 0) + (1 if s == cur else 0))) if s in SHEET_STAGES else unit_count(s, units)
        mean, spread, basis = expected(s, n, own, others)
        if s not in SHEET_STAGES and n <= 0 and s != cur:
            continue
        if s in SHEET_STAGES:
            share = min(1.0, float(done.get(s, 0)) / n) if n > 0 else 1.0
        else:
            share = min(1.0, occ.get(s, 0) / (tracks if s in PER_TRACK else 1))
        # a server step the pass has gone by without naming it is not still to come
        if s in SERVER and share < 1 and s != cur and past >= 0 and ALL_STAGES.index(s) < past:
            share = 1.0
        if s in unlisted and share < 1 and s != cur and cur == ALL_STAGES[-1]:
            share = 1.0                     # nothing of its kind comes after the last step
        rows.append([s, n, mean, spread, basis, share])
    order = {"built_in": 0, "other_projects": 1, "this_project": 2}
    weakest = min((b for s, n, m, sp, b, sh in rows if m > 5), key=order.__getitem__, default="built_in")
    loose, lean = TAUGHT[weakest]
    # how fast this server and this set go against what was expected: the steps finished, and the opening
    ratio, r_spread = cpu if cpu[1] > 0 else (1.0, 0.0)
    # (a step that was over at once had nothing to do on this set: that says nothing of the others)
    did = [(s, m, sp, sh) for s, n, m, sp, b, sh in rows if sh > 0 and s in spent and float(spent[s]) >= NOTHING_TO_DO * m * sh]
    exp_done = sum(m * sh for s, m, sp, sh in did)
    act_done = sum(float(spent[s]) for s, m, sp, sh in did)
    if exp_done >= 30 and act_done > 0:
        # one step far from its figure may be that step alone; several of them are this set and this server
        alone = math.sqrt(sum((m * sh * sp) ** 2 for s, m, sp, sh in did)) / exp_done
        ratio, r_spread = pull(ratio, max(r_spread, loose), act_done / exp_done,
                               max(TAUGHT_LEAST, alone) + 3.0 / math.sqrt(exp_done))
    else:
        # the opening shows how fast the server is, not how much is drawn on these sheets
        r_spread = math.hypot(r_spread, DRAWN_OFF * (0.5 if weakest == "this_project" else 1.0))
    f, f_spread = ratio ** lean, max(0.05, r_spread * TOGETHER)
    # ...each its own way: how many of its own spreads a finished step lies from that, by the weight it has in the time
    seen = [(m * sh, math.log(max(float(spent[s]), 0.1) / (m * sh * f)) / max(sp, 0.1))
            for s, m, sp, sh in did if m * sh >= 10]
    big = max((w for w, _z in seen), default=1.0)
    counts = [(min(1.0, 3 * w / big), z) for w, z in seen]
    stray = min(STRAY_MOST, max(1.0, math.sqrt((STRAY_SURE + sum(w * z * z for w, z in counts)) /
                                                (STRAY_SURE + sum(w for w, _z in counts)))))
    total = var = common = 0.0
    pieces: List[Piece] = []
    bases = []
    for s, n, mean, spread, basis, share in rows:
        slow = False
        mean, spread = mean * f, spread * stray
        if not known and s in SHEET_STAGES:
            spread = math.hypot(spread, 0.25)
        whole = max(n, 1.0)
        if share >= 1.0 and s != cur:
            pieces.append(Piece(s, whole, whole, max(mean, 1e-3) / whole, Rest(0.0, 0.0)))
            continue
        if s in SHEET_STAGES and done.get(s) and spent.get(s):
            d = float(done[s])
            each, spread = pull(mean / n, spread, float(spent[s]) / d, 0.4 / math.sqrt(d) + 0.05)
            left = max(n - d, 0.0)
            here = rest_of(each, 0.45, cur_s) if s == cur else Rest(0.0, 0.0)
            more = max(left - (1 if s == cur else 0), 0.0)
            rest = Rest(here.mean + more * each, here.var + (more * each * spread) ** 2 + more * (0.4 * each) ** 2)
            pieces.append(Piece(s, d, max(n, d), each, rest))
        elif s == cur:
            once = mean / (n if s in SHEET_STAGES and n else tracks if s in PER_TRACK else 1)
            k, d = float(sub.get("total") or 0), float(sub.get("done") or 0)
            if sub.get("stage") == s and k > 0 and d >= 1 and float(sub.get("elapsed_s") or 0) > 0:
                each, sp2 = pull(max(once, 1.0) * 0.92 / k, max(spread, 0.3), float(sub["elapsed_s"]) / d,
                                 0.5 / math.sqrt(d) + 0.06)
                left = max(k - d, 0.3)
                tail = 0.08 * max(once, 1.0)
                rest = Rest(each * left + tail, (each * left * sp2) ** 2 + tail ** 2)
                slow = steps_past(once, spread, cur_s) > OVERRUN_Z and cur_s > OVERRUN_MIN_S
                pieces.append(Piece(s, whole * min(d / k, 1.0) * 0.95, whole, once / whole, rest, slow))
            else:
                looks = _pages_of(s, units) * LOOKS_AT_EACH[s] if s in PACE_BY_LOOKS else 0
                if sub.get("stage") == s and looks and d >= 2 and float(sub.get("elapsed_s") or 0) > 0:
                    once, spread = pull(max(once, 1.0), spread, float(sub["elapsed_s"]) / min(0.95, d / max(looks, d + 1)),
                                        math.hypot(LOOKS_SPREAD, 0.6 / math.sqrt(d)))
                rest = rest_of(once, spread, cur_s)
                slow = steps_past(once, spread, cur_s) > OVERRUN_Z and cur_s > OVERRUN_MIN_S
                gone = whole * share
                if sub.get("stage") == s and d and s not in SHEET_STAGES:
                    # drawings looked at, of about this many; past them each one still moves the bar a little
                    part = d / max((_pages_of(s, units) or whole) * LOOKS_AT_EACH.get(s, 1), 1.0)
                    gone += whole / (tracks if s in PER_TRACK else 1) * (0.8 * part if part < 1 else 1 - 0.2 / part)
                pieces.append(Piece(s, gone, whole, mean / whole, rest, slow))
            later = max(0.0, 1 - share - (1 / n if s in SHEET_STAGES and n else 1 / tracks if s in PER_TRACK else 1))
            if later > 0:
                rest = Rest(rest.mean + mean * later, rest.var + (mean * later * spread) ** 2)
                pieces[-1] = pieces[-1]._replace(rest=rest)
        else:
            left = mean * (1 - share)
            rest = Rest(left, (left * spread) ** 2)
            common += left
            pieces.append(Piece(s, whole * share, whole, mean / whole, rest))
        total += rest.mean
        var += rest.var
        if mean > 5 and basis != "none":
            bases.append(basis)
    var += (common * f_spread) ** 2
    if rd.get("spent_s") and cur is None and not spent and total > 0:      # it runs, and names no step
        total, var = rest_of(total, math.sqrt(math.log(1 + var / total ** 2)), float(rd["spent_s"]))
    basis = min(bases, key=order.__getitem__) if bases else "none"
    return Rest(total, var), pieces, basis, ratio


# ── the whole way ───────────────────────────────────────────────────────────

def span(rest: Rest, to_come: float = 0.0) -> Tuple[float, float]:
    """The range said for a rest: its low end is what a fast run would leave, and the late end lies LATE times as far
    from the average rest. `to_come`: the share of the work that is not done."""
    m = max(rest.mean, 1.0)
    s = math.sqrt(math.log(1 + max(rest.var, 0.0) / (m * m)))
    s = max(s, MIN_SPREAD)
    mu = math.log(m) - s * s / 2
    lo = max(math.exp(mu - RANGE_Z * s), MIN_REMAINING_S)
    return lo, max(m + (LATE + EARLY * to_come) * (m - lo), lo + MIN_REMAINING_S)


def outage(facts: dict) -> Tuple[Rest, bool]:
    """How long the reading service that turns us away may still be away, and whether its end is known. THE ONE RULE:
    never less than the whole time it named itself (`back_s`), and with no such word never less than it has lasted
    already (`away_s`): then nobody can say when it ends."""
    lasted, named = float(facts.get("away_s") or 0), float(facts.get("back_s") or 0)
    if named > 0:
        return Rest(named, (0.15 * named) ** 2), True
    return Rest(lasted, lasted ** 2), lasted <= 0


def estimate(facts: dict) -> Dict[str, Any]:
    """Everything there is to say about the time left.

    facts: files [{bytes, bytes_left, guessed, to_open [{mb}], opened_work, opened_once, opened_pages, open_cpu_s,
    to_read [{calls}], going [{calls, spent_s}], timed [{calls, wait_s, draw_s, at}], read_units, over}],
    upload {sent, seconds}, workers, pages_at_once, ahead_calls, ahead_mb, wait_s (a known wait: the
    company's page limit until midnight), away_s (how long the service has turned us away), back_s (in how long it is
    back by its own word, when that is known: page_clock.Away.named), stuck_s (how long a sheet is still asked for that
    gets no answer while the others do), reading {state, pass, units, ahead_s, ahead_var},
    questions {state, pages, done, spent_s}, paces {call_s, open_s, draw_s, question_s, own_runs, other_runs},
    again: a second reading after the one that runs, for drawings that came in meanwhile ({state, units}).

    {low_s, high_s, read_low_s, read_high_s, pieces, parts, basis, slow, paces}. `read_*` is when the
    lists, the 3D building and the problems are there; the other pair is the last result. `no_end`: the service is away
    and nobody can say how long: the range is what is likely at the least, and is not to be shown as the end."""
    index, pieces, seen = index_pieces(facts)
    opens: Pace = seen["open"]
    cpu = (opens.value / opens.prior, max(opens.spread, 0.15)) if opens.value != opens.prior else (1.0, 0.0)
    wait = float(facts.get("wait_s") or 0.0)
    rd = facts.get("reading") or {}
    reading, r_pieces, basis, ratio = reading_pieces(facts, cpu)
    ahead = Rest(float(rd.get("ahead_s") or 0.0), float(rd.get("ahead_var") or (float(rd.get("ahead_s") or 0.0) * 0.35) ** 2))
    away, end_known = outage(facts) if index.mean > 0 else (Rest(0.0, 0.0), True)
    # a sheet that gets no answer while the others do is asked for until then: known, and nothing is read before it
    stuck = max(0.0, float(facts.get("stuck_s") or 0) - index.mean - wait - away.mean) if index.mean > 0 else 0.0
    until = Rest(index.mean + wait + away.mean + stuck, index.var + away.var)
    # another project's reading runs while our pages are read: only what outlasts them is waited for
    if ahead.mean > until.mean:
        until = Rest(ahead.mean, max(ahead.var, until.var))
    if facts.get("again"):          # the reading that runs and the pages that came in go on side by side, then all is read
        if reading.mean > until.mean:
            until = reading
        first = r_pieces
        reading, r_pieces, basis, _r = reading_pieces({**facts, "reading": facts["again"]}, cpu)
        r_pieces = first + [p._replace(again=True) for p in r_pieces]
    q = facts.get("questions") or {}
    qr, room = Rest(0.0, 0.0), 0.0
    if q.get("state") in ("later", "running"):
        each, sp = _from_history((facts.get("paces") or {}).get("question_s") or [], 0.3) or (QUESTION_S, QUESTION_SPREAD)
        each *= ratio ** 0.75
        n, d = float(q.get("pages") or 0), float(q.get("done") or 0)
        if not q.get("known") and not n:
            n = QUESTION_SHARE * float((rd.get("units") or (rd.get("pass") or {}).get("units") or {}).get("all") or 0)
            room = QUESTION_LEAST * each
        if d >= 1 and q.get("spent_s"):
            each, sp = pull(each, sp, float(q["spent_s"]) / d, 0.4 / math.sqrt(d) + 0.08)
        left = max(n - d, 0.5 if q.get("state") == "running" else 0.0)
        qr = Rest(left * each, (left * each * math.hypot(sp, 0.0 if q.get("known") else 0.6)) ** 2)
        pieces.append(Piece("questions", d, max(n, d, 1.0), each, qr))
    pieces = pieces[:-1] + r_pieces + pieces[-1:] if qr.mean else pieces + r_pieces
    until_read = Rest(until.mean + reading.mean, until.var + reading.var)
    whole = Rest(until_read.mean + qr.mean, until_read.var + qr.var)
    # nothing is read before a wait we know of is over: the range is of what comes after it, and the wait itself can
    # only last longer
    fixed = wait + away.mean + stuck
    did = sum(p.done * p.unit_s for p in pieces)
    more = sum(max(p.total - p.done, 0.0) * p.unit_s for p in pieces)
    to_come = more / (did + more) if did + more > 0 else 0.0

    def ends(rest: Rest) -> Tuple[float, float]:
        work = Rest(max(rest.mean - fixed, 0.0), max(rest.var - away.var, 0.0))
        low, high = span(work, to_come)
        return fixed + low, fixed + work.mean + math.hypot(high - work.mean, RANGE_Z * math.sqrt(away.var))
    r_lo, r_hi = ends(until_read)
    lo, hi = ends(whole)
    hi = max(hi, until_read.mean + room)
    i_lo, i_hi = ends(until)
    needs: Dict[str, float] = {}
    for p in pieces:
        needs[p.key] = needs.get(p.key, 0.0) + p.rest.mean
    return {"low_s": lo, "high_s": hi, "mean_s": whole.mean, "no_end": not end_known,
            "read_low_s": r_lo, "read_high_s": r_hi, "index_low_s": i_lo, "index_high_s": i_hi,
            "pieces": pieces, "basis": basis if basis != "none" else "built_in",
            "slow": next((p.key for p in pieces if p.slow), None),
            "paces": {"call_s": seen["call"].value, "call_was": seen["call"].prior,
                      "open_s": opens.value, "open_was": opens.prior, "server": ratio},
            "needs": {"ahead": seen["ahead_s"] + max(0.0, ahead.mean - index.mean - wait - away.mean - stuck), "wait": wait, "away": away.mean, "stuck": stuck,
                      **needs}}


# ── what a finished run leaves for the next ─────────────────────────────────

def run_summary(doc: Dict[str, Any]) -> Dict[str, Any]:
    """What a finished run keeps for the next estimate."""
    return {"stage_seconds": dict(doc.get("stage_seconds") or {}),
            "stage_units": dict(doc.get("stage_units") or {}), "weighed": bool(doc.get("weighed")),
            "stage_revs": dict(doc.get("stage_revs") or {}),
            "duration_s": doc.get("duration_s"), "ended_at": doc.get("ended_at")}


def usable(doc: Optional[Dict[str, Any]]) -> bool:
    """A finished (ok) run with stage seconds."""
    return bool(doc and doc.get("result") == "ok" and doc.get("stage_seconds"))


def reading_left(state: Optional[Dict[str, Any]], spent: float, usual: float, own_runs: Iterable[dict] = (),
                 other_runs: Iterable[dict] = ()) -> Rest:
    """What is left of a reading that runs, for those who wait behind it: from its own steps when they are known here,
    else from how long such readings take (`usual`) and that this one has lasted `spent` already."""
    if state:
        rest = reading_pieces({"reading": {"state": "running", "pass": state},
                               "paces": {"own_runs": list(own_runs), "other_runs": list(other_runs)}})[0]
        if rest.mean > 0:
            return rest
    return rest_of(usual, 0.5, spent)


def nothing_known(state: Dict[str, Any]) -> bool:
    """WHAT THERE IS TO READ IS NOT KNOWN YET (the drawings are being fetched): every step would count nothing, and the
    answer would be "about a minute" of an hour's reading (2026-12-26). Nothing is said until it is known."""
    return not (state.get("planned") or state.get("occurrences") or state.get("done") or any((state.get("units") or {}).values()))


def reading_only(state: Dict[str, Any], own_runs: Iterable[dict] = (), other_runs: Iterable[dict] = ()) -> Dict[str, Any]:
    """The estimate of a reading alone, from its measured state."""
    if nothing_known(state):
        return {"low_s": None, "high_s": None, "mean_s": None, "basis": "none", "pieces": [], "slow": None, "no_end": True}
    return estimate({"files": [], "reading": {"state": "running", "pass": state},
                     "paces": {"own_runs": list(own_runs), "other_runs": list(other_runs)}})
