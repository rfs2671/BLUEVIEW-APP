"""A pipe in a column that the two plans do not put in the same place.

The structural plan draws a column where the architect draws none, or draws it some inches away, and a pipe crosses it where the structural plan has
it. Then the question is the column, not the pipe: whoever is asked about the pipe can only say "it depends on where the column stands". So the two
places are ONE place of the list, the column's, which says what the pipe does if the column stands there. It keeps the engineer's flag of the pipe.

Only when that is really so: every floor of the pipe's place has the column in dispute, the column is a place of the list, and the pipe does NOT cross
the concrete the architect draws there either. A dispute about how thick a wall is, or how large a column, leaves both places as they are: the pipe
is in the concrete whichever plan is right."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

from lib import plan_clash as C, plan_clash_concrete as X, plan_member_ledger as ML

LABEL = "The pipe at this column"
#: what the column's place says itself
_TOLD = ("Floors", "The two plans", "In the picture")


def _place_open(e: dict) -> bool:
    """The plans do not agree WHERE this column stands: only one draws it, or they draw it apart. Not its size, and not one face of it."""
    if e.get("element") != "column" or "one face" in str(e.get("reason")) or "reaches out" in str(e.get("reason")):
        return False
    return e.get("state") == ML.NONE or (e.get("state") in (ML.OFF, ML.TURNED) and bool(e.get("off_in")))


def _mid(p: Sequence[Sequence[float]]) -> tuple:
    return (min(q[0] for q in p) + max(q[0] for q in p)) / 2, (min(q[1] for q in p) + max(q[1] for q in p)) / 2


def _same(p, q) -> bool:
    return bool(p) and bool(q) and math.dist(_mid(p), _mid(q)) <= X.LANDS_PT * 2


def _is_pipe(i: dict) -> bool:
    c = i.get("crop") or {}
    return str(i.get("kind")) in (X.KIND_H, X.KIND_V_COLUMN) and bool(c.get("member")) and bool(c.get("runs") or c.get("marks")) and bool(re.search(r"\bpipes?\b(?! hole)", str(i.get("title")), re.I))


def _off(p: Sequence[float], body: Sequence[Sequence[float]]) -> float:
    """How far inside the body a point is (pt), 0 when it is not in it."""
    if not C.point_in_poly(p[:2], body):
        return 0.0
    out = math.inf
    for a, b in zip(body, [*body[1:], body[0]]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-9)))
        out = min(out, math.dist(p[:2], (a[0] + t * dx, a[1] + t * dy)))
    return out


def _also_in_the_other(pipe: dict, column: dict, ppi: float) -> bool:
    """Whether the pipe crosses the concrete the ARCHITECT draws at the column as well, by more than the line-up error: then it is a problem wherever
    the column stands."""
    err = float(pipe.get("residual_in") or 0.0) * ppi
    pts = [m[:2] for m in pipe["crop"].get("marks") or []]
    for run in pipe["crop"].get("runs") or []:
        for a, b in zip(run, run[1:]):
            n = max(1, math.ceil(math.dist(a[:2], b[:2])))
            pts += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
    return any(_off(p, body) > err for body in column["crop"].get("tint") or [] if len(body) >= 3 for p in pts)


def _ppi(e: dict) -> float:
    """The points of the architect's plan to a real inch, by the column's own printed thickness and its outline."""
    p, t = e["polygon_a"], (e.get("size_in") or [0])[0]
    side = min(math.dist(a, b) for a, b in zip(p, [*p[1:], p[0]]))
    return side / t if t else 1.0


def _home(pipe: dict, items: Sequence[dict], opened: Sequence[dict]) -> Optional[dict]:
    """The column's own place in the list, when the pipe's place belongs to it."""
    c, floors = pipe["crop"], {str(f) for f in pipe.get("floors") or []}
    here = {str(e.get("level") or "").replace("FLOOR_", "").lower() for e in opened if _same(e.get("polygon_a"), c["member"])}
    if not floors or not {f.lower() for f in floors} <= here:
        return None
    for i in items:
        k = i.get("crop") or {}
        if i.get("status") in (C.STATUS_DIFF, C.STATUS_FLAG) and i.get("kind") == "structure_vs_architect" and i.get("element") == "column" and i.get("track") == pipe.get("track") \
                and floors <= {str(f) for f in i.get("floors") or []} and str(k.get("page_id")) == str(c.get("page_id")) and any(_same(m, c["member"]) for m in k.get("members") or []):
            return i
    return None


def _said(pipe: dict, sheet: str) -> str:
    """"If the column stands where S-103 draws it, a vent pipe hung under the ceiling crosses it (up to 4.4 in, floor 3)." """
    who = str(pipe["title"]).split(" drawn ")[0]
    who = who[0].lower() + who[1:]
    deep = next((m.group(1) for s in pipe.get("story") or [] for m in [re.search(r"Up to (\d+(?:\.\d+)?) in into", str(s))] if m), None)
    does = ("crosses it" if pipe["status"] == C.STATUS_FLAG else "is drawn right at it") if not re.match(r".*\bpipes\b", who) else ("cross it" if pipe["status"] == C.STATUS_FLAG else "are drawn right at it")
    return f"If the column stands where {sheet} draws it, {who} {does} ({f'up to {deep} in, ' if deep else ''}{pipe.get('floors_text') or C.floors_words(pipe.get('floors') or [])})."


def fold(items: Sequence[dict], rows: Iterable[dict]) -> List[dict]:
    """The items of the list, each pipe in a column whose place is in dispute told in the column's own place."""
    opened = [e for r in rows if r.get("status") == "plan_ledger" for e in r.get("entries") or [] if _place_open(e) and e.get("polygon_a")]
    if not opened:
        return list(items)
    out, gone, told = [], set(), {}                       # type: List[dict], set, Dict[int, List[dict]]
    for p in items:
        if not _is_pipe(p):
            continue
        home = _home(p, items, opened)
        if home is not None and not _also_in_the_other(p, home, next((_ppi(e) for e in opened if _same(e["polygon_a"], p["crop"]["member"])), 1.0)):
            gone.add(id(p))
            told.setdefault(id(home), []).append(p)
    for i in items:
        if id(i) in gone:
            continue
        out.append(_with(i, told[id(i)]) if id(i) in told else i)
    return out


def _with(column: dict, pipes: Sequence[dict]) -> dict:
    c = column["crop"]
    e_sheet = next((str(p).split(",")[0] for p in c.get("plans") or [] if "structural" in str(p)), "the structural plan")
    said = [_said(p, e_sheet) for p in pipes]
    st = list(column.get("story") or [])
    st = st[:-1] + [" ".join([*said, *st[-1:]])] if len(st) > 1 else st + said
    it = dict(column, story=st, detail=list(column.get("detail") or []), crop=dict(c, runs=[*(c.get("runs") or []), *(r for p in pipes for r in p["crop"].get("runs") or [])],
                                                                                    marks=[*(c.get("marks") or []), *(m for p in pipes for m in p["crop"].get("marks") or [])]),
              holds=[{k: p.get(k) for k in ("id", "ids", "title", "status", "kind", "floors")} for p in pipes])
    for p in pipes:
        it["detail"].append({"label": LABEL, "value": " ".join([f"{p['title']}. {p.get('place') or ''}".strip(), *(str(s) for s in p.get("story") or [])])})
        it["detail"] += [d for d in p.get("detail") or [] if d.get("label") not in _TOLD and d not in it["detail"]]     # nothing the pipe's own place said is lost
    own = next((d for d in it["detail"] if d.get("label") == "In the picture"), None)
    if own is not None:
        names = [str(p.get("runs_are") or "the pipe") for p in pipes if p["crop"].get("runs")]
        more = (f" Blue: {' and '.join(dict.fromkeys(names))}." if names else "") + (" Pink rings: the pipes." if any(p["crop"].get("marks") for p in pipes) else "")
        it["detail"] = [dict(d, value=str(d["value"]).rstrip(". ") + "." + more) if d is own else d for d in it["detail"]]
    it["note"] = " ".join([str(column.get("note") or ""), *said]).strip()
    if any(p["status"] == C.STATUS_FLAG for p in pipes):
        worst = [p for p in pipes if p["status"] == C.STATUS_FLAG]
        it.update(status=C.STATUS_FLAG, label=C.FLAG_LABEL, rank=min([column.get("rank", 9), *(p.get("rank", 9) for p in worst)]))
    return it
