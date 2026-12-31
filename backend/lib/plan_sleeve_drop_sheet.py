"""THE PIPES THAT DROP TO A FIXTURE AND END THERE, ON THE SHEET, IN THE CAD FILE, IN THE WORKBOOK AND ON THE SCREEN (which they are: lib.plan_drops).

A thin broken ring without a cross, "DROP, no hole" beside it, and a small table of its own with the sheets that show it: a pipe that the plan marks DROP is never
simply left out, so a proof that is wrong can be seen on paper. No hole is counted for it, and none is dimensioned.

Small calls from the files that make a floor's sheet; a document without such drops draws nothing here."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

GREY, INK, PAPER, PALE = (0.42, 0.45, 0.49), (0.10, 0.12, 0.15), (1.0, 1.0, 1.0), (0.80, 0.82, 0.84)
COLOUR = (0.30, 0.42, 0.58)
S_TAG = 7.6
#: the ring of a drop (points): to no scale, for it is no hole
R = 4.2
NO_HOLE = "DROP, no hole"
TITLE = "DROPS THAT END ON THIS FLOOR: NO HOLE"
LAYER, TAG_LAYER = "PLUMBING-DROP-NO-HOLE", "PLUMBING-DROP-NO-HOLE-TAGS"
_FAR = (5.0, 9.0, 15.0, 23.0, 33.0, 46.0, 62.0, 84.0, 110.0, 142.0, 180.0)
_ASIDE = (0.0, 10.0, -10.0, 20.0, -20.0, 32.0, -32.0, 48.0, -48.0, 66.0, -66.0, 90.0, -90.0, 120.0, -120.0, 155.0, -155.0)


def rows_of(doc: dict) -> List[dict]:
    """The drops of a floor with their numbers, top to bottom as the sleeves are: [{"no", "tag", "service", "line", "sheet", "at_pt", "state", "sheets", "by", "said"}]."""
    from lib.plan_sleeve_places import drops_in
    ppi = (doc.get("frame") or {}).get("ppi") or 1.0
    band = lambda n: (math.floor(n["at_pt"][1] / (60.0 * ppi)), n["at_pt"][0], n["at_pt"][1]) if n.get("at_pt") else (1e9, 0, 0)       # noqa: E731
    return [{"no": f"DR-{i}", "tag": n.get("tag"), "service": n.get("service"), "line": n["drop"]["line"], "sheet": n["sheet"], "at_pt": n.get("at_pt"), "state": n["drop"]["state"],
             "sheets": list(n["drop"].get("sheets") or ()), "by": n["drop"].get("by"), "said": n["reason"]} for i, n in enumerate(sorted(drops_in(doc), key=band), 1)]


def _drawn(doc: dict) -> List[dict]:
    return [d for d in rows_of(doc) if d["at_pt"]]


def points(doc: dict) -> List[Sequence[float]]:
    return [d["at_pt"] for d in _drawn(doc)]


def tag_words(d: dict) -> str:
    return " ".join(x for x in (d["no"], d["tag"], NO_HOLE) if x) + (" (?)" if d["state"] == "called" else "")


def proof_words(d: dict) -> str:
    """What shows that it ends, for the table: the sheets, or the person and the day."""
    if d["state"] == "person":
        return f"confirmed by {d['by']}"
    return ", ".join(d["sheets"]) + (": to be checked" if d["state"] == "called" else "")


def why_words(d: dict) -> str:
    """The reason without the note and the sheet, which stand in columns of their own."""
    t = str(d["said"]).partition(": ")[2] or str(d["said"])
    return t.removeprefix("ends at the fixture, so no hole; ")           # the heading says it of them all


# ── the plan ────────────────────────────────────────────────────────────────

def hold(plan, taken) -> None:
    for d in _drawn(plan.doc):
        x, y = plan.at(d["at_pt"])
        taken.add(("drop", d["no"]), [(x - R - 1, y - R - 1, x + R + 1, y + R + 1)])


def tags(plan, taken) -> List[Tuple[Any, float]]:
    """A tag beside each ring, after the holes and the outlets have theirs. Where the plan is full its number stands alone."""
    from lib import plan_sleeve_place_text as T
    from lib.plan_sleeve_pdf import width
    out, tight = [], []
    for d in _drawn(plan.doc):
        p, best = plan.at(d["at_pt"]), None
        own = [(p[0] - R - 1, p[1] - R - 1, p[0] + R + 1, p[1] + R + 1)]
        for words in (tag_words(d), f"{d['no']} {NO_HOLE}", d["no"]):
            w = width(words, S_TAG, False)

            def made(how, w=w, words=words):
                side, far, a = how
                x, y = (p[0] + R + far if side > 0 else p[0] - R - far - w), p[1] + a
                e = (x - 1.5 if side > 0 else x + w + 1.5, y)
                q = max(math.dist(p, e), 1e-6)
                s = (p[0] + (e[0] - p[0]) * R / q, p[1] + (e[1] - p[1]) * R / q)
                foot = y + 0.36 * S_TAG
                return [(x - 1, foot - 0.98 * S_TAG, x + w + 1, foot + 0.24 * S_TAG)], [(*s, *e)], (d, words, x, foot, w, s, e)
            t = T.Thing(("drop tag", d["no"]), [(math.hypot(far, a) + (0 if side > 0 else 0.5), (side, far, a)) for far in _FAR for a in _ASIDE for side in (1, -1)], made, own)
            t.place(taken)
            taken.lift(t.who)
            if t.at and (best is None or t.at["conflicts"] < best.at["conflicts"] - 1e-6):
                best = t
            if best and best.at["conflicts"] < T.THROUGH:
                break
        if best is not None:
            taken.add(best.who, best.at["boxes"], best.at["segs"])
            out.append(best.at["ink"])
            if best.at["conflicts"] >= T.THROUGH:
                tight.append((best.who, best.at["conflicts"]))
    return out, tight


def _ring(page, x: float, y: float) -> None:
    page.circle(x, y, R, PAPER, COLOUR, 0.7, (1.8, 1.4))


def leaders(page, notes: Dict[str, Any]) -> None:
    for _d, _t, _x, _f, _w, s, e in notes.get("drops") or ():
        page.line([s, e], COLOUR, 0.35)


def papers(page, notes: Dict[str, Any]) -> None:
    for _d, _t, x, foot, w, _s, _e in notes.get("drops") or ():
        page.rect(x - 1, foot - 0.86 * S_TAG, x + w + 1, foot + 0.26 * S_TAG, PAPER)


def marks(page, plan) -> List[Tuple[float, Any]]:
    return [(R, lambda d=d: _ring(page, *plan.at(d["at_pt"]))) for d in _drawn(plan.doc)]


def words(page, notes: Dict[str, Any]) -> None:
    for _d, t, x, foot, _w, _s, _e in notes.get("drops") or ():
        page.text(x, foot, t, S_TAG, COLOUR)


def legend(doc: dict, mark) -> None:
    n = len(rows_of(doc))
    if n:
        mark(None, f"DR-1, DR-2 ..: a pipe marked DROP that comes down to its fixture and ends on this floor. NO HOLE. The sheets that show it stand in their table  ({n})", _ring)


# ── the lists ───────────────────────────────────────────────────────────────

COLUMNS = (("No.", 34), ("Riser", 50), ("Pipe", 72), ("Note on the plan", 110), ("Plan", 60), ("Shown by", 243))


def block(doc: dict, w: float, f: float):
    """The small table, None when no drop of the floor ends on it."""
    from lib import plan_sleeve_sheet as H
    ds = rows_of(doc)
    if not ds:
        return None
    cols = [(n, cw * w / sum(c[1] for c in COLUMNS)) for n, cw in COLUMNS]
    lead, rows = f + 1.6, []

    def head(page, x, y, _w):
        page.rect(x, y - 3, x + w, y + f + 4, (0.90, 0.92, 0.94))
        for name, cw in cols:
            page.text(x + 3, y + f, name, f, INK, bold=True)
            x += cw
    for d in ds:
        cells = [d["no"], d["tag"] or "-", H.service_word(d["service"] or "pipe"), d["line"], str(d["sheet"]), why_words(d)]
        lines = [H.wrap(c, f, cw - 5) or [""] for c, (_n, cw) in zip(cells, cols)]
        h = 3.8 + lead * max(len(ln) for ln in lines)

        def ink(page, x, y, _w, lines=lines, h=h):
            x0 = x
            for j, (ln, (_n, cw)) in enumerate(zip(lines, cols)):
                for k, t in enumerate(ln):
                    page.text(x + 3, y + f + 0.8 + lead * k, t, f, INK, bold=j == 0)
                x += cw
            page.line([(x0, y + h), (x0 + w, y + h)], PALE, 0.4)
        rows.append((h, ink))
    return H._Block(f"{TITLE}   {len(ds)}, not counted with the sleeves", rows, (f + 5.5, head))


def counted(doc: dict) -> str:
    """For the line under the plan: "3 drops without a hole"."""
    n = len(rows_of(doc))
    return f"{n} drop{'s' if n > 1 else ''} without a hole" if n else ""


# ── the files ───────────────────────────────────────────────────────────────

def dxf(f, doc: dict, notes: Dict[str, Any], on, at, ppi: float) -> None:
    """The rings on a layer of their own, their words on another: `on`, a place of the plan, and `at`, one of the sheet, in real inches."""
    for d in _drawn(doc):
        f.circle(f.layer(LAYER, 8, "DASHED"), on(d["at_pt"]), R / ppi, None, "DASHED")
    for _d, t, x, foot, _w, s, e in notes.get("drops") or ():
        f.layer(TAG_LAYER, 8)
        f.line(TAG_LAYER, at(s), at(e))
        f.text(TAG_LAYER, at((x, foot)), 0.70 * S_TAG / ppi, t)


def text_lines(doc: dict) -> List[str]:
    ds = rows_of(doc)
    return ([f"DR-1, DR-2 ..: pipes marked DROP that end on this floor. NO HOLE. They are on the layer {LAYER}."] if ds else []) + [f"{d['no']}{' ' + d['tag'] if d['tag'] else ''}: {d['said']}." for d in ds]


def sheets_xlsx(sheet, docs: Sequence[dict]) -> None:
    from lib import plan_sleeve_sheet as H
    rows = [[d["floor"]["label"], r["no"], r["tag"] or "", H.service_word(r["service"] or "pipe"), r["line"], str(r["sheet"]), "none", proof_words(r), why_words(r)] for d in docs for r in rows_of(d)]
    if rows:
        sheet("Drops, no hole", [("Floor", 14), ("No.", 8), ("Riser", 12), ("Pipe", 20), ("Note on the plan", 26), ("Plan", 14), ("Hole", 8), ("Shown by", 34), ("How it is known to end on this floor", 90)], rows)


def screen(doc: dict) -> Dict[str, Any]:
    from lib import plan_sleeve_sheet as H
    return {"drops": [{"no": r["no"], "riser": r["tag"], "service": H.service_word(r["service"] or "pipe"), "note": r["line"], "sheet": r["sheet"], "check": r["state"] == "called", "why": why_words(r)} for r in rows_of(doc)]}


__all__ = ["rows_of", "points", "hold", "tags", "papers", "leaders", "marks", "words", "legend", "block", "counted", "dxf", "text_lines", "sheets_xlsx", "screen", "tag_words", "proof_words", "LAYER", "NO_HOLE"]
