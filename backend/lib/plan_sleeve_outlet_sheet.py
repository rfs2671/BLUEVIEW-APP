"""THE OUTLETS OF THE FIXTURES ON THE SHEET, IN THE CAD FILE, IN THE WORKBOOK AND ON THE SCREEN (what they are and where: lib.plan_sleeve_outlets).

A broken ring of its own colour, its own numbers F-1, F-2 .., its own legend line, schedule, lists and count: never taken for a pipe's sleeve, never counted
with them. Their distances stand in the schedule only: the plan keeps its room for the pipes' dimensions, and says so.

Small calls from the files that make a floor's sheet; a document without outlets draws nothing here."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Sequence, Tuple

from lib.plan_sleeve_engineer import names as nos_words
from lib.plan_sleeve_outlets import LEGEND
from lib.plan_sleeve_sizes import said

COLOUR = (0.45, 0.10, 0.55)
RED, INK, GREY, PAPER, PALE = (0.80, 0.05, 0.08), (0.10, 0.12, 0.15), (0.42, 0.45, 0.49), (1.0, 1.0, 1.0), (0.80, 0.82, 0.84)
S_TAG = 8.4
#: the ring of an outlet whose hole is not sized (points): to no scale
PLAIN_R = 3.6
SHORT = {"toilet": "WC", "tub": "TUB", "shower": "SHWR", "floor drain": "FD"}
KNOWN = {"pipe_end": "pipe end on plan", "drain_mark": "drain mark", "rough_in": "12 in rough-in"}
NOT_PLACED = "FIXTURES WITH NO PLACE FOR THEIR OUTLET"


def rows_of(doc: dict) -> List[dict]:
    return list(doc.get("outlets") or ())


def _marks(doc: dict) -> List[dict]:
    return [n for n in doc.get("outlets_not_placed") or () if n.get("at_pt") and not n.get("settled")]


def _radius(o: dict, ppi: float) -> float:
    return o["size"]["d_in"] / 2 * ppi if o["size"].get("d_in") else PLAIN_R


def tag_words(o: dict) -> str:
    return f"{o['no']} {SHORT[o['kind']]}" + (f" {said(o['size']['d_in'])}" if o["size"].get("d_in") else "") + (" (?)" if o["doubt"] else "")


def points(doc: dict) -> List[Sequence[float]]:
    """What the plan's box must hold."""
    return [o["at_pt"] for o in rows_of(doc)] + [n["at_pt"] for n in _marks(doc)]


#: how far from its ring a tag may stand (points)
_FAR = (5.0, 9.0, 15.0, 23.0, 33.0, 46.0, 62.0, 84.0, 110.0, 142.0, 180.0)
_ASIDE = (0.0, 10.0, -10.0, 20.0, -20.0, 32.0, -32.0, 48.0, -48.0, 66.0, -66.0, 90.0, -90.0, 120.0, -120.0, 155.0, -155.0)


# ── the plan ────────────────────────────────────────────────────────────────

def hold(plan, taken) -> None:
    """The marks take their room before a pipe's tag is placed."""
    for o in rows_of(plan.doc):
        (x, y), r = plan.at(o["at_pt"]), _radius(o, plan.ppi) + 1.5
        taken.add(("outlet", o["no"]), [(x - r, y - r, x + r, y + r)])
    for i, n in enumerate(_marks(plan.doc)):
        x, y = plan.at(n["at_pt"])
        taken.add(("fixture", i), [(x - 5, y - 5, x + 5, y + 5)], open=True)


def tags(plan, taken) -> Tuple[List[Tuple[dict, str, float, float, float, Tuple[float, float], Tuple[float, float]]], List[Tuple[Any, float]]]:
    """A tag beside each outlet, after the pipes have theirs: ([(outlet, words, x, foot, width, the ring's edge, the tag's edge)], what could not stand clear).
    Where the plan is full its number stands alone: the schedule says the rest."""
    out = _placed(plan, taken, rows_of(plan.doc))
    # leaders that cross lead the eye to the wrong ring: one of the two looks for a place where its leader crosses none
    for i, j in _crossed(out):
        for k in (i, j):
            who, at = out[k]
            if not any(_cross(at["ink"][-2:], t[1]["ink"][-2:]) for t in out if t[0] != who):
                break
            taken.lift(who)
            new = _placed(plan, taken, [at["ink"][0]], [t[1]["ink"][-2:] for t in out if t[0] != who])
            if new and new[0][1]["conflicts"] <= at["conflicts"] + 1e-6:
                out[k] = new[0]
                break
            taken.lift(who)
            taken.add(who, at["boxes"], at["segs"])
    from lib.plan_sleeve_place_text import THROUGH
    return [at["ink"] for _who, at in out], [(who, at["conflicts"]) for who, at in out if at["conflicts"] >= THROUGH]


def _cross(one, other) -> bool:
    """Whether two straight lines, each from end to end, cross."""
    side = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    (a, b), (c, d) = one, other
    return side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0


def _crossed(tags) -> List[Tuple[int, int]]:
    """The pairs of tags whose leaders cross."""
    ends = [t[1]["ink"][-2:] for t in tags]
    return [(i, j) for i, a in enumerate(ends) for j, b in enumerate(ends[:i]) if _cross(a, b)]


def _placed(plan, taken, rows: List[dict], clear_of: Sequence[tuple] = ()) -> List[Tuple[Any, Dict[str, Any]]]:
    """`clear_of`: leaders that these must not cross."""
    from lib import plan_sleeve_place_text as T
    out = []
    for o in rows:
        p, r = plan.at(o["at_pt"]), _radius(o, plan.ppi)
        own = [(p[0] - r - 1.5, p[1] - r - 1.5, p[0] + r + 1.5, p[1] + r + 1.5)]
        best = None
        for words in (tag_words(o), str(o["no"]) + (" (?)" if o["doubt"] else "")):
            t = _tag(o, words, p, r, own)
            if clear_of:
                t.choices = [c for c in t.choices if not any(_cross(t.made(c[1])[2][-2:], x) for x in clear_of)]
            t.place(taken)
            taken.lift(t.who)
            if t.at and (best is None or t.at["conflicts"] < best.at["conflicts"] - 1e-6):
                best = t
            if best and best.at["conflicts"] < T.THROUGH:
                break
        if best is None:
            continue
        taken.add(best.who, best.at["boxes"], best.at["segs"])
        out.append((best.who, best.at))
    return out


def _tag(o: dict, words: str, p, r: float, own):
    from lib import plan_sleeve_place_text as T
    from lib.plan_sleeve_pdf import width
    w = width(words, S_TAG, True)
    row = w + 14.0 * len(o["trouble"])

    def made(how):
        side, d, a = how
        x = p[0] + r + d if side > 0 else p[0] - r - d - row
        y = p[1] + a
        e = (x - 1.5 if side > 0 else x + row + 1.5, y)
        q = max(math.dist(p, e), 1e-6)
        s = (p[0] + (e[0] - p[0]) * r / q, p[1] + (e[1] - p[1]) * r / q)
        foot = y + 0.36 * S_TAG
        return [(x - 1, foot - 0.98 * S_TAG, x + row + 1, foot + 0.24 * S_TAG)], [(*s, *e)], (o, words, x, foot, w, s, e)
    return T.Thing(("outlet tag", o["no"]), [(math.hypot(d, a) + (0 if side > 0 else 0.5), (side, d, a)) for d in _FAR for a in _ASIDE for side in (1, -1)], made, own)


def _ring(page, x: float, y: float, r: float, colour) -> None:
    page.circle(x, y, r, PAPER, colour, 1.2, (2.2, 1.5))
    page.line([(x - r - 1.8, y), (x + r + 1.8, y)], colour, 0.45)
    page.line([(x, y - r - 1.8), (x, y + r + 1.8)], colour, 0.45)


def _lost(page, x: float, y: float) -> None:
    """A fixture the plan draws whose outlet has no place: a cross in a broken square, so it is not taken for a hole."""
    page.rect(x - 4.6, y - 4.6, x + 4.6, y + 4.6, PAPER, COLOUR, 0.8, (1.6, 1.2))
    page.line([(x - 2.6, y - 2.6), (x + 2.6, y + 2.6)], COLOUR, 0.8)
    page.line([(x - 2.6, y + 2.6), (x + 2.6, y - 2.6)], COLOUR, 0.8)


def papers(page, notes: Dict[str, Any]) -> None:
    """The white under each tag: after the lines, before the marks and the words."""
    for o, _t, x, foot, w, _s, _e in notes.get("outlets") or ():
        page.rect(x - 1, foot - 0.86 * S_TAG, x + w + 1 + 14.0 * len(o["trouble"]), foot + 0.26 * S_TAG, PAPER)


def leaders(page, notes: Dict[str, Any]) -> None:
    for o, _t, _x, _f, _w, s, e in notes.get("outlets") or ():
        page.line([s, e], RED if o["trouble"] else COLOUR, 0.45)


def marks(page, plan) -> List[Tuple[float, Any]]:
    """[(how large, the way to draw it)]: the sheet draws the large ones first, so that none lies over a smaller one."""
    lost = [(4.6, lambda n=n: _lost(page, *plan.at(n["at_pt"]))) for n in _marks(plan.doc)]
    return lost + [(_radius(o, plan.ppi), lambda o=o: _ring(page, *plan.at(o["at_pt"]), _radius(o, plan.ppi), RED if o["trouble"] else COLOUR)) for o in rows_of(plan.doc)]


def words(page, notes: Dict[str, Any], triangle) -> None:
    """`triangle(x, y, no)`: the sheet's way to put a line of the engineer's list beside a tag."""
    for o, t, x, foot, w, _s, _e in notes.get("outlets") or ():
        page.text(x, foot, t, S_TAG, RED if o["trouble"] else COLOUR, bold=True)
        for i, n in enumerate(o["trouble"]):
            triangle(x + w + 9.5 + 14.0 * i, foot - 0.30 * S_TAG, n)


def legend(doc: dict, mark) -> None:
    """The legend's own lines. `mark(sample, text, draw)`: the sheet's way to add one."""
    out = rows_of(doc)
    if out:
        what = ", ".join(f"{n} {k}{'s' if n > 1 else ''}" for k, n in Counter(o["kind"] for o in out).items())
        mark(None, f"F-1, F-2 ..: {LEGEND}  ({what})", lambda page, x, y: _ring(page, x, y, 5.0, COLOUR))
    if _marks(doc):
        mark(None, f"A fixture whose outlet has no place that the drawings prove. No hole is drawn: see {NOT_PLACED}", _lost)


# ── the lists ───────────────────────────────────────────────────────────────

def groups(doc: dict) -> List[Tuple[List[str], str]]:
    """[(the outlets, what is to confirm of them)], one line for each reason, the doubts of a place first. What an engineer must decide is in his list."""
    by: Dict[Tuple[int, str], List[str]] = defaultdict(list)
    for o in rows_of(doc):
        for t in o["doubt"]:
            by[(0, t)].append(o["no"])
        for t in o["confirm"]:
            by[(1, t)].append(o["no"])
        by[(2, ("the hole: " if o["size"].get("d_in") else "size to confirm: ") + o["size"]["basis"])].append(o["no"])
    first = lambda ns: int(ns[0].split("-")[1])
    return [(ns, t) for (_k, t), ns in sorted(by.items(), key=lambda kv: (kv[0][0], first(kv[1]), kv[0][1]))]


def not_placed_groups(doc: dict, settled: bool = False) -> List[Dict[str, Any]]:
    g: Dict[tuple, List[dict]] = defaultdict(list)
    for n in doc.get("outlets_not_placed") or ():
        if bool(n.get("settled")) == settled:
            g[(n["kind"], n["sheet"], n["reason"])].append(n)
    return sorted(({"count": len(ns), "kind": k, "names": sorted({n["tag"] for n in ns if n.get("tag")}), "sheet": s, "reason": r} for (k, s, r), ns in g.items()), key=lambda r: (-r["count"], r["kind"], r["reason"]))


def _many(kind: str, n: int) -> str:
    return f"{n} {kind}{'s' if n > 1 else ''}"


def lines_not_placed(doc: dict) -> List[str]:
    return [f"{_many(r['kind'], r['count'])}{' (' + ', '.join(r['names']) + ')' if r['names'] else ''}, {r['sheet']}: {r['reason']}." for r in not_placed_groups(doc)]


def notes_of(doc: dict) -> List[str]:
    out = list(doc.get("outlet_notes") or ())
    if rows_of(doc):
        far = "The distances of the outlets stand in their schedule only. " if any(o.get("dims") for o in rows_of(doc)) else ""
        out.insert(0, far + "The outlets are not in the count of the sleeves.")
    return out


COLUMNS = (("No.", 34), ("Fixture", 62), ("Tag", 42), ("Hole", 100), ("Across the plan", 98), ("Up the plan", 98), ("Known from", 84), ("Decide", 51))


def blocks(doc: dict, w: float, f: float) -> Dict[str, Any]:
    """{"schedule", "open", "notes"}: the outlets' schedule and lists for the sheet, None for one that has nothing to say."""
    from lib import plan_sleeve_sheet as H
    more = notes_of(doc)
    rows = []
    cols = [(n, cw * w / sum(c[1] for c in COLUMNS)) for n, cw in COLUMNS]
    lead = f + 1.6
    datum = doc["grids"].get("datum")

    def head(page, x, y, _w):
        page.rect(x, y - 3, x + w, y + f + 4, (0.90, 0.92, 0.94))
        for name, cw in cols:
            page.text(x + 3, y + f, name, f, INK, bold=True)
            x += cw
    for o in rows_of(doc):
        d = o.get("dims") or {}
        cells = [o["no"], o["kind"], o.get("tag") or "-", o["size"]["text"], H.dim_words(d.get("x"), o["tolerance_in"], datum) or "-", H.dim_words(d.get("y"), o["tolerance_in"], datum) or "-",
                 KNOWN[o["basis"]] + (" (?)" if o["doubt"] else ""), ", ".join(map(str, o["trouble"]))]
        lines = [H.wrap(c, f, cw - 5) or [""] for c, (_n, cw) in zip(cells, cols)]
        h = 3.8 + lead * max(len(ln) for ln in lines)

        def ink(page, x, y, _w, lines=lines, h=h, o=o):
            x0 = x
            for j, (ln, (_n, cw)) in enumerate(zip(lines, cols)):
                for k, t in enumerate(ln):
                    page.text(x + 3, y + f + 0.8 + lead * k, t, f, RED if j == 7 or j == 3 and not o["size"].get("d_in") or j == 0 and o["trouble"] else INK, bold=j == 0)
                x += cw
            page.line([(x0, y + h), (x0 + w, y + h)], PALE, 0.4)
        rows.append((h, ink))
    lost = lines_not_placed(doc)
    return {"schedule": H._Block(f"PLUMBING: OUTLET SCHEDULE   {len(rows)} outlets of fixtures, not counted with the sleeves".replace(" 1 outlets", " 1 outlet") + ": place and size to confirm by the plumber", rows, (f + 5.5, head)) if rows else None,
            "open": H._Block(f"{NOT_PLACED}   {sum(r['count'] for r in not_placed_groups(doc))}", [r for t in lost for r in H._para(t, w, f, gap=3.5)]) if lost else None,
            "notes": H._Block("NOTES ON FIXTURES", [r for t in more for r in H._para(t, w, f, gap=3.5)]) if more else None}


# ── the files ───────────────────────────────────────────────────────────────

def dxf(f, doc: dict, notes: Dict[str, Any], on, at, ppi: float) -> None:
    """Each kind on a layer of its own, the tags on another: the outlets can be put out of sight without touching a pipe. `on`: a place of the plan, `at`: a
    place of the sheet, both in real inches."""
    for o in rows_of(doc):
        name = f.layer("PLUMBING-OUTLET-" + o["kind"].upper().replace(" ", "-"), 200, "DASHED")
        x, y = on(o["at_pt"])
        r = o["size"]["d_in"] / 2 if o["size"].get("d_in") else PLAIN_R / ppi
        f.circle(name, (x, y), r, 1 if o["trouble"] else None)
        f.line(name, (x - r - 1.5, y), (x + r + 1.5, y))
        f.line(name, (x, y - r - 1.5), (x, y + r + 1.5))
    for o, t, x, foot, _w, s, e in notes.get("outlets") or ():
        f.layer("PLUMBING-OUTLET-TAGS", 200)
        f.line("PLUMBING-OUTLET-TAGS", at(s), at(e))
        f.text("PLUMBING-OUTLET-TAGS", at((x, foot)), 0.70 * S_TAG / ppi, t + (f"  [{', '.join(map(str, o['trouble']))}]" if o["trouble"] else ""))
    for n in _marks(doc):
        name = f.layer("PLUMBING-OUTLET-NOT-PLACED", 9)
        x, y = on(n["at_pt"])
        r = 4.6 / ppi
        f.ring(name, [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)])
        f.line(name, (x - 0.6 * r, y - 0.6 * r), (x + 0.6 * r, y + 0.6 * r))
        f.line(name, (x - 0.6 * r, y + 0.6 * r), (x + 0.6 * r, y - 0.6 * r))


def text_lines(doc: dict) -> List[str]:
    """The same words for the CAD file, which has no schedule."""
    out = [f"F-1, F-2 ..: {LEGEND}. They are on the layers PLUMBING-OUTLET-.., apart from the sleeves."] if rows_of(doc) else []
    out += [f"{nos_words(ns)}: {t}" for ns, t in groups(doc)]
    return out + [f"No place for its outlet: {t}" for t in lines_not_placed(doc)] + list(doc.get("outlet_notes") or ())


def sheets_xlsx(sheet, docs: Sequence[dict]) -> None:
    """Two sheets of the workbook, when there is something to put on them. `sheet(name, columns, rows, why_red)`: the workbook's way to add one."""
    from lib import plan_sleeve_sheet as H
    rows = []
    for d in docs:
        datum = d["grids"].get("datum")
        for o in rows_of(d):
            dims = o.get("dims") or {}
            rows.append([d["floor"]["label"], o["no"], o["kind"], o.get("tag") or "", o["size"]["text"], H.dim_words(dims.get("x"), o["tolerance_in"], datum) or "no dimension",
                         H.dim_words(dims.get("y"), o["tolerance_in"], datum) or "no dimension", o["size"].get("pipe_in"), o["size"].get("d_in"), o["place_basis"], ", ".join(map(str, o["trouble"])), "; ".join([*o["doubt"], *o["confirm"], o["size"]["basis"]])])
    if rows:
        sheet("Plumbing fixture outlets", [("Floor", 14), ("No.", 8), ("Fixture", 14), ("Tag", 10), ("Hole", 22), ("Across the plan, to the centre", 26), ("Up the plan, to the centre", 26), ("Drain, inches", 10), ("Hole, inches", 10),
                                      ("How the place is known", 44), ("Engineer must decide, line", 16), ("The plumber confirms", 80)], rows, lambda r: [k for k, v in ((5, r[8] is None), (2, r[10]), (11, r[10])) if v])
    lost = [[d["floor"]["label"], g["count"], g["kind"], ", ".join(g["names"]), g["sheet"], g["reason"]] for d in docs for g in not_placed_groups(d)]
    if lost:
        sheet("Outlets not placed", [("Floor", 14), ("How many", 10), ("Fixture", 14), ("Tag", 12), ("Sheet", 14), ("Why its outlet has no place here", 90)], lost)


def notes_xlsx(doc: dict) -> List[List[str]]:
    return [[doc["floor"]["label"], "Fixtures", t] for t in doc.get("outlet_notes") or ()]


def screen(doc: dict) -> Dict[str, Any]:
    """The outlets of one floor for the screen."""
    from lib import plan_sleeve_sheet as H
    datum = doc["grids"].get("datum")
    dim = lambda o, k: H.dim_words((o.get("dims") or {}).get(k), o["tolerance_in"], datum)
    return {"outlets": [{"no": o["no"], "kind": o["kind"], "tag": o.get("tag"), "hole": o["size"]["text"], "x": dim(o, "x"), "y": dim(o, "y"), "known": KNOWN[o["basis"]], "place": o["place_basis"], "doubt": bool(o["doubt"]),
                         "decide": o["trouble"]} for o in rows_of(doc)],
            "outlet_groups": [{"text": f"{nos_words(ns)}: {t}"} for ns, t in groups(doc)],
            "outlets_not_placed": lines_not_placed(doc), "outlets_not_placed_count": sum(r["count"] for r in not_placed_groups(doc)), "outlet_notes": list(doc.get("outlet_notes") or ())}


__all__ = ["rows_of", "points", "hold", "tags", "papers", "leaders", "marks", "words", "legend", "blocks", "groups", "not_placed_groups", "lines_not_placed", "notes_of", "nos_words", "tag_words", "dxf", "text_lines", "sheets_xlsx", "notes_xlsx", "screen"]
