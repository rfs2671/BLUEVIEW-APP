"""How long a reading of the drawings has left - from measurement (2026-12-17).

Roy: "loading bar with genuine estimate time ... so users wont wait for hours".

THE PASS TIMES ITSELF. lib.plan_pass_progress records, per stage, the seconds
it took (door, floors, openings, takeoff, areas, ..., set_health, stacks,
structure, model3d, writing). The run document keeps them (stage_seconds) with
the number of units each stage worked on (stage_units: sheets for a sheet
stage, pages of the right discipline for the others). This module turns those
into "about 20 to 30 minutes left". NOTHING HERE IS A CURVE: every number is a
measured time of a finished stage, scaled by how many units it worked on.

WHERE A STAGE'S EXPECTED TIME COMES FROM, best first:
  this project   its own earlier finished runs (newest five), each scaled by
                 this run's units / that run's units. One run: a band of
                 x0.8 .. x1.35; several: their min..max, widened 10 %.
  other projects the seconds-per-unit of every other project's finished run
                 (and of BASELINE, the measured runs this module ships with,
                 for the first run anywhere), times this project's units.
                 One source: x0.6 .. x1.8 (nothing says how far one run
                 strays); several: their min..max, widened 15 % / 20 %.
  nothing        the stage adds 0 and the answer says it is partial.
A SHEET STAGE that has finished a sheet uses its own measured mean instead
(left x mean, x0.8 .. x1.3 until three sheets are in, then x0.9 .. x1.15).

INSIDE A LONG STAGE: when the stage reports sub-progress (tags read out of
total) its remaining time is the rate so far (measured from when the loop
began) x what is left, plus TAIL_SHARE of the stage's expected high for the
work after the loop.

PACE: if the stages finished so far took LONGER than expected, the high end of
the stages not yet started stretches toward that pace (high x r, r = actual /
expected of the finished stages). A quick start never lowers the low end and
the middle never moves with it: a faster run is not promised to stay fast, and
an underestimate is the failure this exists to prevent.

OVERRUN: a stage past its own expected UPPER bound, and at least OVERRUN_MIN_S into the step, is "taking longer than usual" (one sheet: twice a sheet's upper bound) and
nothing predicts it: its remaining is 25 % .. 100 % of the time it has
already taken (a stage twice as long as usual is rarely done one minute
later). The total never shows zero or less while the pass is running: it is
floored at MIN_REMAINING_S.

THE BAR (fraction) is time done / (time done + the middle of the time left),
never 1.0 before the pass ends; None when nothing can be estimated.
"""
from __future__ import annotations

import statistics
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: A stage that cannot be put on a sheet count, and what it works on.
STAGE_UNIT = {
    "door": "tracks", "set_questions": "tracks",
    "seeding": "a", "areas": "a", "walls": "a", "stairs": "a", "voids": "a",
    "wall_legend": "all",            # the set's wall legend is read from EVERY sheet (lib.plan_wall_legend.read_set)
    "set_health": "all", "stacks": "p", "plumbing": "p", "structure": "s", "model3d": "a", "writing": "all",
}
SHEET_STAGES = ("sheet_scope", "floors", "openings", "takeoff", "plan_only")
#: Stages that run once per drawing track (the filed set, the owner's set).
PER_TRACK = ("door", "seeding", "areas", "wall_legend", "walls", "stairs", "voids", "set_questions")
#: Stages that run once, after every track, in the server.
SERVER = ("set_health", "stacks", "plumbing", "structure", "model3d", "writing")
ALL_STAGES = ("door", "sheet_scope", "floors", "openings", "takeoff", "plan_only", "seeding", "areas",
              "wall_legend", "walls", "stairs", "voids", "set_questions") + SERVER

HISTORY_ONE = (0.8, 1.35)
HISTORY_MANY = (0.9, 1.1)          # applied around min / max
OTHER_ONE = (0.6, 2.5)             # widened 2026-12-17: 588 (about 100 min on older code) must be inside a first-run range
OTHER_MANY = (0.85, 1.2)
SHEET_FEW = (0.8, 1.3)
SHEET_MANY = (0.9, 1.15)
SUB_BAND = (0.85, 1.25)
OVERRUN_BAND = (0.25, 1.0)
OVERRUN_AT = 1.0                   # a stage past its own UPPER bound (and past OVERRUN_MIN_S) is "taking longer than usual"
OVERRUN_MIN_S = 90.0               # and never before this long in the step: a claim of "slow" at two minutes would read as broken
SHEET_OVERRUN_AT = 2.0             # one sheet: past twice the upper bound of a sheet (one early sheet is a thin sample)
MIN_REMAINING_S = 30.0
TAIL_SHARE = 0.1                   # of a stage's expected high: what follows its counted loop
MIN_SUB_S = 20.0                   # sub-progress older than this is trusted for a rate
KEEP_RUNS = 5
COLUMNS_MIN_S = 0.5                # a sheet of structure takes longer than this wherever its columns were looked for

#: The measured run the first run anywhere is estimated from: PRODUCTION, Baily (3846 Bailey: 110
#: current pages, of them 20 A, 12 M, 16 P, 27 S), 2026-12-17 22:16-22:40 UTC, 1466 s in all, after
#: #1100's stacks speed-up (the stage lines of that run's log). The 221 s the log does not name (the
#: start-up before `door` and the sheet steps between the named stages) are the sheet work: they are
#: put on `floors` (5 sheets), so a set of any size is scaled by its own sheet count. Older runs
#: (stacks 2080 s before #1100) are not used: they are obsolete for stacks. Replaced, stage by
#: stage, by the stored runs as they accumulate.
BASELINE: List[Dict[str, Any]] = [{
    "builtin": True,
    "source": "Baily production pass 2026-12-17 22:16-22:40 UTC (1466 s)",
    "stage_seconds": {"door": 3.0, "seeding": 0.0, "areas": 35.0, "walls": 30.0, "stairs": 46.0,
                      "voids": 125.0, "set_health": 657.0, "stacks": 240.0,
                      "model3d": 107.0, "writing": 2.0, "floors": 221.0},
    "stage_units": {"door": 1, "seeding": 20, "areas": 20, "walls": 20, "stairs": 20, "voids": 20,
                    "set_health": 110, "stacks": 16, "model3d": 20, "writing": 110,
                    "floors": 5},
}] + [{                             # the structure step since it counts columns, each a set of its own
    "builtin": True, "source": "structure step alone, 2026-12-25", "stage_seconds": {"structure": sec}, "stage_units": {"structure": n},
} for sec, n in ((602.0, 26), (210.0, 14), (489.0, 17), (53.0, 14))]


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


def stage_units(planned: Dict[str, int], units: Dict[str, int]) -> Dict[str, int]:
    """{stage: how many units it works on in THIS run}."""
    out = {s: int(planned.get(s, 0)) for s in SHEET_STAGES}
    for s, u in STAGE_UNIT.items():
        out[s] = int((units or {}).get(u, 0))
    return out


def _told(runs: Sequence[dict]) -> List[dict]:
    """The runs, each without the time of a stage that did other work then: a structure step of well under a second a sheet was made before the
    columns of a framing plan were counted, and says nothing of how long that takes."""
    out = []
    for r in runs:
        sec, n = (r.get("stage_seconds") or {}).get("structure"), (r.get("stage_units") or {}).get("structure") or 0
        if sec is not None and n > 0 and float(sec) < COLUMNS_MIN_S * n:
            r = {**r, "stage_seconds": {k: v for k, v in r["stage_seconds"].items() if k != "structure"}}
        out.append(r)
    return out


def _band(vals: List[float], one: Tuple[float, float], many: Tuple[float, float]) -> Tuple[float, float, float]:
    mid = statistics.median(vals)
    if len(vals) == 1:
        return vals[0] * one[0], mid, vals[0] * one[1]
    return min(vals) * many[0], mid, max(vals) * many[1]


def expected(stage: str, units_now: int, own: Sequence[dict], others: Sequence[dict]):
    """(low, mid, high, source) seconds for the WHOLE stage in this run, or None."""
    vals = []
    for r in own[:KEEP_RUNS]:
        sec = (r.get("stage_seconds") or {}).get(stage)
        if sec is None:
            continue
        prev = (r.get("stage_units") or {}).get(stage) or 0
        vals.append(float(sec) * units_now / prev if prev > 0 and units_now > 0 else
                    (float(sec) if units_now > 0 or prev <= 0 else 0.0))
    if vals:
        lo, mid, hi = _band(vals, HISTORY_ONE, HISTORY_MANY)
        return lo, mid, hi, "this_project"
    rates, builtin_only = [], True
    for r in others:
        sec = (r.get("stage_seconds") or {}).get(stage)
        prev = (r.get("stage_units") or {}).get(stage) or 0
        if sec is None or prev <= 0:
            continue
        rates.append(float(sec) / prev)
        builtin_only = builtin_only and bool(r.get("builtin"))
    if rates:
        lo, mid, hi = _band([x * units_now for x in rates], OTHER_ONE, OTHER_MANY)
        return lo, mid, hi, ("built_in" if builtin_only else "other_projects")
    return None


def _round(x: float) -> int:
    return int(round(x))


def estimate(state: Dict[str, Any], own_runs: Sequence[dict] = (), other_runs: Sequence[dict] = ()) -> Dict[str, Any]:
    """The time left of a running pass, from its measured state.

    state (PassProgress.estimate_state): running, elapsed_s, stage, stage_kind
    ('sheet'|'stage'|None), stage_elapsed_s, planned {sheet stage: n}, done
    {sheet stage: n}, stage_seconds {stage: finished seconds}, occurrences
    {non-sheet stage: finished n}, tracks_total, units {a,m,p,s,all,tracks},
    sub {stage, done, total, elapsed_s} | None.

    Returns {low_s, high_s, basis, fraction, overrun, overrun_stage, partial}.
    low_s / high_s are None only when nothing can be said (basis 'none')."""
    own = _told(own_runs)
    others = _told(other_runs) + list(BASELINE)
    planned = state.get("planned") or {}
    done = state.get("done") or {}
    spent = state.get("stage_seconds") or {}
    occ = state.get("occurrences") or {}
    tracks_total = max(1, int(state.get("tracks_total") or 1))
    cur, kind = state.get("stage"), state.get("stage_kind")
    cur_s = float(state.get("stage_elapsed_s") or 0.0)
    sub = state.get("sub") or None
    if not planned and not any((state.get("units") or {}).values()) and not occ and not done:
        # WHAT THERE IS TO READ IS NOT KNOWN YET (the drawings are being fetched): every stage would count nothing and the answer
        # would be "about a minute" of an hour's reading (2026-12-26). Nothing is said until it is known.
        return {"low_s": None, "high_s": None, "basis": "none", "fraction": None, "overrun": False, "overrun_stage": None, "partial": True}
    units_now = stage_units(planned, state.get("units") or {})

    lo = mid = hi = 0.0
    sources: List[str] = []
    partial = False
    overrun_stage: Optional[str] = None
    # the pace of what has already finished, against what was expected of it
    exp_done = act_done = 0.0
    for s in ALL_STAGES:
        e = expected(s, units_now.get(s, 0), own, others)
        if e is not None and spent.get(s):
            frac_done = (done.get(s, 0) / planned[s]) if s in SHEET_STAGES and planned.get(s) else (
                min(1.0, occ.get(s, 0) / tracks_total) if s in PER_TRACK else (1.0 if occ.get(s) else 0.0))
            if frac_done >= 1.0:
                exp_done += e[1]
                act_done += float(spent[s])
    pace = (act_done / exp_done) if exp_done >= 30.0 else 1.0
    pace_lo, pace_hi = 1.0, max(1.0, pace)      # only a SLOWER pace stretches the band: a quick start is not promised to last

    for s in ALL_STAGES:
        e = expected(s, units_now.get(s, 0), own, others)
        in_stage = (s == cur)
        # ── what fraction of the stage's whole is still to do ───────────────
        if s in SHEET_STAGES:
            n = int(planned.get(s, 0))
            if n <= 0:
                continue
            d = int(done.get(s, 0))
            left = n - d
            if left <= 0:
                continue
            if d >= 1 and spent.get(s):
                m = float(spent[s]) / d
                band = SHEET_MANY if d >= 3 else SHEET_FEW
                per = (m * band[0], m, m * band[1])
                src = "this_project"
            elif e is not None:
                per = (e[0] / n, e[1] / n, e[2] / n)
                src = e[3]
            else:
                partial = True
                continue
            if in_stage and kind == "sheet":     # the sheet under way has used some of its time
                left_eff = max(left - min(cur_s / per[1], 0.9) if per[1] > 0 else left, 0.1)
                if per[2] > 0 and cur_s > max(per[2] * SHEET_OVERRUN_AT, OVERRUN_MIN_S):
                    overrun_stage = overrun_stage or s
                    r_lo, r_hi = cur_s * OVERRUN_BAND[0], cur_s * OVERRUN_BAND[1]
                    lo += r_lo + (left - 1) * per[0] * pace_lo
                    mid += (r_lo + r_hi) / 2 + (left - 1) * per[1]
                    hi += r_hi + (left - 1) * per[2] * pace_hi
                    sources.append(src)
                    continue
                lo += left_eff * per[0] * pace_lo
                mid += left_eff * per[1]
                hi += left_eff * per[2] * pace_hi
            else:
                lo += left * per[0] * pace_lo
                mid += left * per[1]
                hi += left * per[2] * pace_hi
            sources.append(src)
            continue
        # ── the stages that are not counted in sheets ───────────────────────
        if s in PER_TRACK:
            total_occ, seen = tracks_total, int(occ.get(s, 0))
            share = max(0, total_occ - seen) / total_occ
            if in_stage and kind == "stage":
                share = max(share, 1.0 / total_occ)
        else:
            if occ.get(s) and not in_stage:
                continue
            share = 1.0
        if share <= 0:
            continue
        if e is None:
            # nothing anywhere has seen this stage. With this project's own earlier runs behind
            # the estimate that means the stage does not run here (set_questions on a set with no
            # question); with none it is a stage the answer cannot count, and says so
            if not own:
                partial = True
            continue
        e_lo, e_mid, e_hi = e[0] * share, e[1] * share, e[2] * share
        if in_stage and kind == "stage":
            sub_here = sub if sub and sub.get("stage") == s and int(sub.get("total") or 0) > 0 else None
            sub_s = float((sub_here or {}).get("elapsed_s") or 0.0)
            if sub_here and int(sub_here.get("done") or 0) >= 1 and sub_s >= MIN_SUB_S:
                dn, tot = int(sub_here["done"]), int(sub_here["total"])
                rem = sub_s / dn * max(tot - dn, 0)
                rem = max(rem, 0.5 * sub_s / dn)             # the last item is still being read
                tail = TAIL_SHARE * e_hi                     # the work after the loop
                lo += rem * SUB_BAND[0]
                mid += rem + tail / 2
                hi += rem * SUB_BAND[1] + tail
                sources.append("this_project")
                continue
            per_occ_hi = e_hi if s in SERVER else e[2] / tracks_total
            per_occ_lo = e_lo if s in SERVER else e[0] / tracks_total
            per_occ_mid = e_mid if s in SERVER else e[1] / tracks_total
            if cur_s > max(per_occ_hi * OVERRUN_AT, OVERRUN_MIN_S):
                overrun_stage = overrun_stage or s
                r_lo, r_hi = cur_s * OVERRUN_BAND[0], cur_s * OVERRUN_BAND[1]
                lo += r_lo
                mid += (r_lo + r_hi) / 2
                hi += r_hi
            else:
                lo += max(per_occ_lo - cur_s, MIN_REMAINING_S / 4)
                mid += max(per_occ_mid - cur_s, MIN_REMAINING_S / 2)
                hi += max(per_occ_hi - cur_s, MIN_REMAINING_S)
            # the occurrences after this one (a second track) still to come
            later = max(0.0, share - 1.0 / tracks_total) if s in PER_TRACK else 0.0
            if later:
                lo += e[0] * later * pace_lo
                mid += e[1] * later
                hi += e[2] * later * pace_hi
            sources.append(e[3])
            continue
        lo += e_lo * pace_lo
        mid += e_mid
        hi += e_hi * pace_hi
        sources.append(e[3])

    elapsed = float(state.get("elapsed_s") or 0.0)
    if not sources:
        return {"low_s": None, "high_s": None, "basis": "none", "fraction": None,
                "overrun": False, "overrun_stage": None, "partial": True}
    tier = {"this_project": 3, "other_projects": 2, "built_in": 1}
    basis = min(sources, key=lambda x: tier[x]) if sources else "none"
    # a stage with nothing under it widens the top: it cannot be left out of the honest answer
    if partial:
        hi *= 1.25
    lo = max(lo, MIN_REMAINING_S)
    hi = max(hi, lo + MIN_REMAINING_S)
    mid = max(min(mid, hi), lo)
    mid_rem = (lo + hi) / 2.0 if overrun_stage else mid
    fraction = elapsed / (elapsed + mid_rem) if elapsed + mid_rem > 0 else 0.0
    return {"low_s": _round(lo), "high_s": _round(hi), "basis": basis,
            "fraction": round(max(0.0, min(0.99, fraction)), 4),
            "overrun": overrun_stage is not None, "overrun_stage": overrun_stage, "partial": bool(partial)}


def run_summary(doc: Dict[str, Any]) -> Dict[str, Any]:
    """What a finished run keeps for the next estimate."""
    return {"stage_seconds": dict(doc.get("stage_seconds") or {}),
            "stage_units": dict(doc.get("stage_units") or {}),
            "duration_s": doc.get("duration_s"), "ended_at": doc.get("ended_at")}


def usable(doc: Optional[Dict[str, Any]]) -> bool:
    """A finished (ok) run with stage seconds."""
    return bool(doc and doc.get("result") == "ok" and doc.get("stage_seconds"))
