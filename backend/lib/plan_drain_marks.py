"""THE MARK LETTERED BESIDE A DRAIN ON A PLUMBING PLAN: AD-1, FD-1, C.F.R.D. A plan that draws its drains on a layer of their own prints no size there; the
riser diagram prints it in front of the same mark (3"AD-1, lib.plan_riser_sizes). So the mark is what ties the two.

    beside(page, drains) -> [{"at": [x, y], "marks": [..]}]     the marks each of these drains may have: the one nearest to it, and any nearly as near. A mark that stands
                                                                nearer to another drain is that one's; one that stands as near to both is said of both ("shared")
    size_of(readings, marks, floor, shared) -> {..} | None              what the riser diagrams print in front of that mark on that floor

No list of marks is kept: any letters with or without a number are a mark, and only one that both sheets print counts.

Pure but for the opened page."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_riser_sizes as RS, plan_sleeve_sizes as Z, plan_stroke_text as T

#: a mark stands no farther from its drain than so many heights of its lettering; another nearly as near (points of a letter's height more) may be its own as well
NEAR, AS_NEAR = 4.0, 1.0
#: how far round a drain is looked, and the largest stroke that is lettering (points)
ROUND_PT, LETTER_PT = 60.0, 14.0


def _words(polys: Sequence[list]) -> List[Tuple[str, Tuple[float, float, float, float]]]:
    """The words of stroke lettering, each with its own box."""
    out = []
    for row in T.lines(polys):
        row = sorted(row, key=lambda p: T.box(p)[0])
        boxes = [T.box(p) for p in row]
        h = max(b[3] for b in boxes) - min(b[1] for b in boxes)
        word: List[list] = []
        hi = 0.0
        for p, b in [*zip(row, boxes), (None, None)]:
            if word and (p is None or b[0] - hi > 0.5 * h):
                out.append((T.read_line(word).strip(), T.box([pl for q in word for pl in q])))
                word = []
            if p is not None:
                hi = max(hi, b[2]) if word else b[2]
                word.append(p)
    return out


def _gap(b, x: float, y: float) -> float:
    return math.hypot(max(b[0] - x, x - b[2], 0.0), max(b[1] - y, y - b[3], 0.0))


def beside(page, drains: Iterable[Sequence[float]], others: Iterable[Sequence[float]] = ()) -> List[Dict[str, Any]]:
    """`drains`: (x, y, radius) in the sheet's points. `others`: the drains of the plan that need no mark here, and may be the ones a mark is of."""
    drains = [tuple(map(float, d)) for d in drains]
    every = drains + [tuple(map(float, d)) for d in others]
    if not drains:
        return []
    ink = RS._polys(page)
    near = RS._Near([(i, d["box"]) for i, d in enumerate(ink) if d["box"][2] - d["box"][0] <= LETTER_PT and d["box"][3] - d["box"][1] <= LETTER_PT])
    printed = [(w[0], tuple(w[1:5])) for w in page.directed_word_boxes if w[5] == "ltr"]
    out = []
    for x, y, r in drains:
        by: Dict[tuple, List[list]] = defaultdict(list)
        for k in near.look(x - ROUND_PT, y - ROUND_PT, x + ROUND_PT, y + ROUND_PT):
            b = ink[k]["box"]
            if max(abs(b[0] - x), abs(b[2] - x), abs(b[1] - y), abs(b[3] - y)) > 1.1 * r:      # the drain's own strokes are no lettering
                by[ink[k]["style"]] += ink[k]["polys"]
        words = [w for polys in by.values() if len(polys) <= 1500 for w in _words(polys)]
        words += [(t, b) for t, b in printed if _gap(b, x, y) <= ROUND_PT]
        led = [b for t, b in words if t.upper() in ("TO", "SEE")]            # "UP TO AD" names a drain that is somewhere else
        off = lambda b, x, y, r: max(_gap(b, x, y) - r, 0.0) / (b[3] - b[1])                 # noqa: E731  how far a mark stands from a drain, in heights of its letters
        got = sorted(((off(b, x, y, r), RS.mark_of(t), min((off(b, *o) for o in every if o[:2] != (x, y)), default=math.inf)) for t, b in words if b[3] - b[1] >= 3.0 and RS.mark_of(t)
                      and not any(0.0 <= b[0] - o[2] <= 1.5 * (b[3] - b[1]) and abs(b[3] - o[3]) <= 0.3 * (b[3] - b[1]) for o in led)), key=lambda g: g[0])
        got = [g for g in got if g[0] <= NEAR and g[2] > g[0] - AS_NEAR]                    # the others stand clearly nearer to another drain
        if got:
            mine = [g for g in got if g[0] <= got[0][0] + AS_NEAR]
            both = sorted({m for g, m, o in mine if o < g + AS_NEAR})
            out.append({"at": [round(x, 2), round(y, 2)], "marks": sorted({m for _g, m, _o in mine}), **({"shared": both} if both else {})})
    return out


def _is(plan: str, diagram: str) -> bool:
    """One mark: the same letters, and the same number where both print one."""
    a, b = plan.partition("-"), diagram.partition("-")
    return a[0] == b[0] and (not a[2] or not b[2] or a[2] == b[2])


def size_of(readings: Optional[Iterable[dict]], marks: Sequence[str], floor: str, shared: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """{"status", "inches", "text", "sheet", "quote", "says", "why", "maybe"} as lib.plan_riser_sizes.Sizes.through gives it; None when no diagram prints a
    size in front of any mark this drain has. Only the prints on the drain's own floor give its size: the same mark on another floor is said and settles nothing. One mark for one drain:
    where two marks may be its own, or its mark (`shared`) may be another drain's, the size is to be confirmed."""
    marks = [p for p in marks if any(c.isdigit() for c in p) or any(_is(p, m["mark"]) for r in readings or () for d in r.get("diagrams") or () for m in d.get("marks") or ())]     # a word beside a drain is no mark
    all_ = [dict(m, sheet=r["sheet"], of=p) for r in readings or () for d in r.get("diagrams") or () for m in d.get("marks") or () for p in marks if _is(p, m["mark"])]
    known = {m["of"] for m in all_}
    if not all_:
        return None
    from lib.plan_sleeve_titles import said as floor_said
    here = [m for m in all_ if m["floor"] == floor]
    no = {"status": "to_confirm", "inches": None, "text": None, "sheet": None, "quote": "; ".join(dict.fromkeys(m["text"] for m in here or all_)), "says": None, "maybe": None}
    name = " or ".join(marks)
    if not here:
        vals = sorted({m["inches"] for m in all_})
        sheets = ", ".join(dict.fromkeys(str(m["sheet"]) for m in all_))
        return dict(no, why=f"{sheets} print{'' if ',' in sheets else 's'} {' and '.join(map(Z.said, vals))} at {name} for other floors, and nothing there for the {floor_said(floor)}", maybe=vals[0] if len(vals) == 1 else None)
    vals = sorted({m["inches"] for m in here})
    sheets = " and ".join(dict.fromkeys(str(m["sheet"]) for m in here))
    if len(vals) > 1:
        return dict(no, why=f"{sheets} prints {' and '.join(map(Z.said, vals))} at {name}, {floor_said(floor)}", differ=vals)
    if known != set(marks):                                  # another mark stands as near to it, and no diagram gives that one a size
        lost = [m for m in marks if m not in known]
        return dict(no, why=f"{name} stand as near to it as each other, and no riser diagram prints a size at {' or '.join(lost)}", maybe=vals[0])
    if len(marks) > 1:
        return dict(no, why=f"{' and '.join(marks)} stand as near to it as each other, and which of them is its mark is not certain; {sheets} prints {Z.said(vals[0])} there", maybe=vals[0])
    if set(shared) & set(marks):
        return dict(no, why=f"{name} stands as near to another drain of the plan as to this one, and which of the two it names is not certain; {sheets} prints {Z.said(vals[0])} at {name}", maybe=vals[0])
    return {"status": "printed", "inches": vals[0], "text": Z.said(vals[0]), "sheet": here[0]["sheet"], "quote": no["quote"], "says": f"size from {sheets}, printed at {name}, {floor_said(floor)}", "why": None, "maybe": None,
            "sides": vals}


__all__ = ["beside", "size_of"]
