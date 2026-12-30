"""Which two plans a place of the problems list is shown on, side by side, each as it is drawn.

The first of a pair is the plan that says the one thing, the second the plan that says the other: concrete against a pipe is the structural plan
and the plumbing plan; concrete against the architect's walls is the structural plan and the architect's; drains that two plans do not agree on
are the plumbing plan and the architect's.

A sheet is shown only when it is PROVEN to be the one: every ring of the picture is a pipe that sheet itself draws, every pipe drawn sideways lies
on pipe lines that sheet itself draws, and each of them lands on the sheet where the sheet has it (plan_clash_concrete.LANDS_PT). When two plumbing
sheets draw all of it, the one the item names is shown; when it names both or neither, the architect's plan stays."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_clash as C, plan_clash_concrete as X

#: a pipe drawn sideways is looked at this often (pt) along its whole length: no piece of it may be off the sheet's own lines
STEP_PT = 3.0
#: what is read of the stored pipes of an architect's page
FIELDS = {"_id": 0, "record_type": 1, "arch_page_id": 1, "plumbing_page_id": 1, "plumbing_sheet": 1, "registration": 1, "at_arch": 1, "stack_at": 1,
          "symbols.x": 1, "symbols.y": 1, "symbols.at_arch": 1, "segments": 1, "segments_p": 1, "curves": 1, "curves_p": 1}
RECORDS = ("stack", "pipe_symbols", "pipe_segments")


def _circles(row: dict) -> List[Tuple[Sequence, Sequence]]:
    """[(on the architect's plan, on its own sheet)] of the upright pipes and drains one stored row holds."""
    if row.get("record_type") == "pipe_symbols":
        return [(s["at_arch"], (s["x"], s["y"])) for s in row.get("symbols") or [] if s.get("at_arch") and "x" in s and "y" in s]
    return [(row["at_arch"], row["stack_at"])] if row.get("at_arch") and row.get("stack_at") else []


def _lines(row: dict) -> List[Tuple[List, List]]:
    """The same of the pipes drawn sideways, straight pieces and curved ones."""
    a, p = row.get("segments") or [], row.get("segments_p") or []
    out = [([s[0:2], s[2:4]], [q[0:2], q[2:4]]) for s, q in zip(a, p)] if len(a) == len(p) else []
    a, p = row.get("curves") or [], row.get("curves_p") or []
    return out + ([(s[0], q[0]) for s, q in zip(a, p)] if len(a) == len(p) else [])


def _along(run: Sequence[Sequence[float]]) -> np.ndarray:
    pts = [tuple(map(float, run[0][:2]))]
    for a, b in zip(run, run[1:]):
        n = max(1, math.ceil(math.dist(a[:2], b[:2]) / STEP_PT))
        pts += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return np.array(pts, dtype=float)


def _covered(run: Sequence[Sequence[float]], pieces: np.ndarray) -> bool:
    """Every point of the run lies on one of the pieces [[x0, y0, x1, y1]]."""
    if len(run) < 2 or not len(pieces):
        return False
    p, a, d = _along(run)[:, None, :], pieces[None, :, :2], (pieces[:, 2:] - pieces[:, :2])[None]
    t = np.clip(((p - a) * d).sum(-1) / np.maximum((d ** 2).sum(-1), 1e-9), 0.0, 1.0)
    return bool((np.linalg.norm(p - a - t[..., None] * d, axis=-1).min(1) <= X.LANDS_PT).all())


def pipes_sheet(crop: dict, rows: Sequence[dict], named: Sequence[Any] = ()) -> Optional[dict]:
    """Where the plumbing plan of a picture's pipes lies: {"page_id", "sheet", how it is laid on the architect's plan}, or None (see above).
    `rows`: the stored pipes (lib.plan_stacks); `named`: the sheets the item names."""
    marks, runs = [m for m in crop.get("marks") or [] if len(m) >= 2], [r for r in crop.get("runs") or [] if r]
    if not marks and not runs:
        return None
    at: Dict[tuple, dict] = {}
    for r in rows:
        on = r.get("registration") or {}
        if str(r.get("arch_page_id")) != str(crop.get("page_id")) or not r.get("plumbing_page_id") or on.get("usable") is not True:
            continue
        lay = {k: on[k] for k in X.LAY if on.get(k) is not None}
        if "dx" not in lay or "dy" not in lay:
            continue
        k = (str(r["plumbing_page_id"]), repr(sorted(lay.items())))
        got = at.setdefault(k, {"on": {"page_id": k[0], "sheet": X._sheet_plain(r.get("plumbing_sheet")), **lay}, "pts": [], "lines": []})
        if r.get("record_type") == "pipe_segments":
            if runs and all(X._lands(a, p, lay) for a, p in _lines(r)):
                got["lines"] += [q["points"] for q in C._pipes(r)]                 # its dashes joined, as they were compared with the concrete
        else:
            got["pts"] += [a for a, s in _circles(r) if X._lands([a], [s], lay)]
    good = []
    for v in at.values():
        if not all(any(math.dist(m[:2], p[:2]) <= X.LANDS_PT for p in v["pts"]) for m in marks):
            continue
        if runs:
            pieces = np.array([[*a[:2], *b[:2]] for line in v["lines"] for a, b in zip(line, line[1:])], dtype=float).reshape(-1, 4)
            if not all(_covered(r, pieces) for r in runs):
                continue
        good.append(v["on"])
    if len(good) > 1:
        said = {X._sheet_plain(s) for s in named}
        good = [g for g in good if g["sheet"] in said]
    return good[0] if len(good) == 1 else None


def _says(item: dict, sheet: Any) -> bool:
    return bool(sheet) and any(re.search(rf"(?<![\w-]){re.escape(str(sheet))}(?![\w-])", str(s)) for s in item.get("story") or ())


def lay_out(item: dict, structure: Sequence[dict], pipes: Sequence[dict]) -> dict:
    """The item's picture with where its plans lie: `drawn_on` the structural plan, `pipes_on` the plumbing plan, `beside` the plumbing plan of a place
    the item compares with the architect's in its own words (it names both sheets). Without one of them it is shown as it was."""
    crop = item["crop"]
    if not crop.get("drawn_on"):
        on = X.engineers_sheet(crop, structure)
        crop = dict(crop, drawn_on=on) if on else crop
    # where the plans do not agree on the concrete itself the question is the concrete, whatever pipe is drawn at it (lib.plan_clash_disputed)
    if (crop.get("marks") or crop.get("runs")) and not item.get("holds"):
        on = pipes_sheet(crop, pipes, item.get("sheets") or ())
        if on and crop.get("drawn_on"):
            crop = dict(crop, pipes_on=on)
        elif on and not (crop.get("member") or crop.get("members") or crop.get("hits")) and _says(item, on["sheet"]) and _says(item, crop.get("sheet")):
            crop = dict(crop, beside=on)
    return crop


def plans(crop: dict, there: Any = lambda c: True) -> List[Tuple[dict, str, str, float]]:
    """[(the cut of one plan, its name in few words, its full name, its size against the architect's)], one or two, in the order they are shown.
    `there`: whether the page of a cut is in the project's current set."""
    arch = (crop, "architect", "the architect's plan", 1.0)
    pipes = lambda on: (X.drawn_on(dict(crop, drawn_on=on)), "plumbing", "the plumbing plan", X.size_against(on))      # noqa: E731
    if crop.get("beside"):
        first = pipes(crop["beside"])
        return [first, arch] if there(first[0]) else [arch]
    one = X.drawn_on(crop)
    if not one or not there(one):
        return [arch]
    first = (one, "structural", "the structural plan", X.size_against(crop["drawn_on"]))
    if crop.get("pipes_on"):
        second = pipes(crop["pipes_on"])
        if there(second[0]):
            return [first, second]
    return [first, arch]
