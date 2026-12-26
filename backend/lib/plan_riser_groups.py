"""ONE TAG, SEVERAL PIPES: a riser group drawn as separate circles in a line, on a sheet whose strokes carry no layer names.

Some offices tag the group, not the pipe: the leader points at one circle, the note beside the tag lists what stands there (4" SAN / 3" VENT / CW), and
each pipe is a circle of its own a few inches from the next. Two things are proven here, or the row stays as it was:

  WHICH CIRCLES: the one line of circles through the circle the arrow points at that holds exactly as many as the note lists pipes, each of another
  service.
  WHICH IS WHICH: an office draws each service at one symbol size. Over the whole set, the groups whose note is read whole leave each symbol size one
  service and each service one size, or they do not; nothing is taken from the order of the note.

The symbol's size is never a pipe's size. Pure: tags and circles in, the tags' own `leaders` completed."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_sleeve_sizes as Z

#: the next pipe of a group stands no farther than this (points: 15 in on a plan at 1/4 in to the foot), its centre on the line of the others within
#: ON_LINE_PT
NEXT_PT, ON_LINE_PT = 22.0, 0.6
#: symbols whose radii differ by less than this share are one size
SAME_SIZE = 0.08
#: groups read whole that the sizes must agree over before one of them is believed
GROUPS_MIN = 4


def lines_of(tag: Dict[str, Any]) -> Tuple[List[str], int]:
    """(the services the note lists, each once, how many of its lines are not read)."""
    seen, unread = [], 0
    for ls in (tag.get("note_strokes") or {}).values():
        for t in ls:
            p = Z.group_line(t)
            if p is None:
                unread += 1
            elif p["service"] not in seen:
                seen.append(p["service"])
    return seen, unread


def circles_of(at: Dict[str, Any], symbols: Sequence[Dict[str, Any]], n: int) -> List[List[Dict[str, Any]]]:
    """Every straight run of exactly `n` circles, each near the next, that holds the circle at `at`."""
    if n < 1:
        return []
    if n == 1:
        return [[at]]
    near = [c for c in symbols if c.get("layer") == at.get("layer") and math.dist((c["x"], c["y"]), (at["x"], at["y"])) <= NEXT_PT * n]
    near = [c for k, c in enumerate(near) if not any(math.dist((c["x"], c["y"]), (q["x"], q["y"])) <= 0.5 and abs(c["r"] - q["r"]) <= 0.1 for q in near[:k])]   # drawn twice
    # a ring inside a ring is a fixture's outlet or a floor drain, not a pipe of the group
    near = [c for c in near if not any(q is not c and math.dist((c["x"], c["y"]), (q["x"], q["y"])) <= 0.5 for q in near)]
    runs: List[List[Dict[str, Any]]] = []
    for b in near:
        d = math.dist((b["x"], b["y"]), (at["x"], at["y"]))
        if not 0.5 < d <= NEXT_PT:
            continue
        ux, uy = (b["x"] - at["x"]) / d, (b["y"] - at["y"]) / d
        on = sorted((((c["x"] - at["x"]) * ux + (c["y"] - at["y"]) * uy, k) for k, c in enumerate(near)
                     if abs((c["x"] - at["x"]) * uy - (c["y"] - at["y"]) * ux) <= ON_LINE_PT))
        me = next((i for i, (s, _k) in enumerate(on) if abs(s) <= 0.3), None)
        if me is None:
            continue
        lo = hi = me
        while lo > 0 and on[lo][0] - on[lo - 1][0] <= NEXT_PT:
            lo -= 1
        while hi + 1 < len(on) and on[hi + 1][0] - on[hi][0] <= NEXT_PT:
            hi += 1
        run = [near[k] for _s, k in on[lo:hi + 1]]
        if not any({id(c) for c in run} == {id(c) for c in r} for r in runs):
            runs.append(run)
    return [sorted(r, key=lambda c: (round(c["x"], 1), round(c["y"], 1))) for r in runs if len(r) == n]


def _size_of(r: float, sizes: Sequence[float]) -> Optional[int]:
    return next((i for i, v in enumerate(sizes) if abs(r - v) <= SAME_SIZE * v), None)


def services_by_size(groups: Sequence[Tuple[Sequence[float], Sequence[str]]]) -> Dict[float, str]:
    """{symbol radius: service} proven by all the groups together ((radii, services), as many of the one as of the other); {} when they contradict each
    other or are too few. A size left with two services, or a service with two sizes, is not in it."""
    groups = [g for g in groups if len(g[0]) == len(set(g[1])) == len(g[1])]
    if len(groups) < GROUPS_MIN:
        return {}
    sizes: List[float] = []
    for r in sorted(v for g in groups for v in g[0]):
        if _size_of(r, sizes) is None:
            sizes.append(r)
    G = [({_size_of(r, sizes) for r in rs}, set(sv)) for rs, sv in groups]
    if any(len(a) != len(b) for a, b in G):                       # two services of one group drawn at one size: size tells nothing here
        return {}
    of_size = {i: set.intersection(*[b for a, b in G if i in a]) for i in range(len(sizes))}
    of_serv = {s: set.intersection(*[a for a, b in G if s in b]) for s in {s for _a, b in G for s in b}}
    while True:
        before = sum(map(len, of_size.values())) + sum(map(len, of_serv.values()))
        for i, ss in of_size.items():
            of_size[i] = {s for s in ss if i in of_serv[s]}
        for s, ii in of_serv.items():
            of_serv[s] = {i for i in ii if s in of_size[i]}
        for i, ss in of_size.items():
            if len(ss) == 1:
                s, = ss
                of_serv[s] &= {i}
                for k in of_size:
                    if k != i:
                        of_size[k] = of_size[k] - ss
        for s, ii in of_serv.items():
            if len(ii) == 1:
                i, = ii
                of_size[i] = of_size[i] & {s}
        if not all(of_size.values()) or not all(of_serv.values()):
            return {}
        if sum(map(len, of_size.values())) + sum(map(len, of_serv.values())) == before:
            break
    return {sizes[i]: next(iter(ss)) for i, ss in of_size.items() if len(ss) == 1}


def name_groups(sheets: Sequence[Dict[str, Any]]) -> int:
    """Completes, over the plans of one set, every leader that points at a single circle beside a note of strokes: its `stack` then holds the group's
    `circles`, each with its `service`, and `group_proof`. `sheets`: [{"tags", "round_symbols"}]. Returns how many groups were named."""
    found = []
    for g in sheets:
        for t in g.get("tags") or ():
            if not t.get("layerless") or t.get("note_lines") or not t.get("note_strokes"):
                continue
            leads = [ld for ld in t.get("leaders") or () if (ld.get("stack") or {}).get("circles")]
            if len(leads) != 1 or len(leads[0]["stack"]["circles"]) != 1:
                continue
            services, unread = lines_of(t)
            st = leads[0]["stack"]
            runs = circles_of(dict(st["circles"][0], layer=leads[0]["layer"]), g.get("round_symbols") or (), len(services) + unread) if services else []
            if runs:
                found.append((st, runs, services, unread))
    by = services_by_size([([c["r"] for c in runs[0]], sv) for _st, runs, sv, unread in found if not unread and len(runs) == 1])
    named = 0
    for st, runs, services, _unread in found:
        fit = []
        for run in runs:
            got = [next((s for r, s in by.items() if abs(c["r"] - r) <= SAME_SIZE * r), None) for c in run]
            if None not in got and len(set(got)) == len(got) and set(services) <= set(got):
                fit.append((run, got))
        if len(fit) != 1:
            continue
        run, got = fit[0]
        st["circles"] = [{"x": c["x"], "y": c["y"], "r": c["r"], "width": c.get("width"), "service": s} for c, s in zip(run, got)]
        st["group_proof"] = (f"the note lists {len(run)} pipe{'s' if len(run) > 1 else ''} and {len(run)} circle{'s stand' if len(run) > 1 else ' stands'} in line there; over the whole set each "
                             "symbol size is one service")
        named += 1
    return named


__all__ = ["name_groups", "services_by_size", "circles_of", "lines_of"]
