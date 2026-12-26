"""THE LEDGER OF A FLOOR'S PIPE MARKS: every round mark, ring with a tag, tag and drain mark the plumbing plans draw is written in once, and has exactly
one end for a slab: a hole, the outlet of a fixture, a question, or a name in the lists with one reason.

A sheet draws one pipe as one mark, whatever the reading called it: a ring read by its tag and read again by its shape is ONE entry, because it stands at
one place of one sheet. So nothing is counted twice, nothing is a hole and "not placed" at once, and what no rule took up is still there at the end and is
said by name.

Pure: places and names in, plain data out."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: two marks of one sheet nearer than this (points) are one mark
ONE_MARK_PT = 1.5
HOLE, OUTLET, ASKED, NAMED = "hole", "outlet", "asked", "named"
_FIRST = {HOLE: 0, OUTLET: 1, ASKED: 2, NAMED: 3}
NO_END = "this mark was read and nothing could be said of it: check it on the plan"


class Book:
    """The marks of a set's plumbing sheets, floor by floor."""

    def __init__(self):
        self.of: Dict[str, List[int]] = defaultdict(list)
        self.marks: List[Dict[str, Any]] = []

    def enter(self, floor: str, page: Any, sheet: Any, at: Optional[Sequence[float]], what: str, tag: Optional[str] = None) -> int:
        """The number of this mark; the same number again for what stands at the same place of the same sheet."""
        if at is not None:
            for i in self.of[floor]:
                m = self.marks[i]
                if m["page"] == str(page) and any(math.dist(p, at[:2]) <= ONE_MARK_PT for p in m["places"]):
                    m["what"] = m["what"] if what in m["what"] else m["what"] + [what]
                    m["tag"] = m["tag"] or tag
                    return i
        place = None if at is None else (float(at[0]), float(at[1]))
        self.marks.append({"page": str(page), "sheet": sheet, "at": place, "places": [place] if place else [], "what": [what], "tag": tag})
        self.of[floor].append(len(self.marks) - 1)
        return len(self.marks) - 1

    def also_at(self, i: int, at: Optional[Sequence[float]]) -> None:
        """A riser's tag is the same mark as the ring its arrow ends at: what else is read at the tag is read of this riser."""
        if at:
            self.marks[i]["places"].append((float(at[0]), float(at[1])))


class Ends:
    """The ends of the marks one slab has to answer for."""

    def __init__(self, book: Book, due: Iterable[int]):
        self.book, self.due, self.end = book, list(dict.fromkeys(due)), {}

    def give(self, ids: Iterable[int], end: str, ref: Any = None) -> None:
        for i in ids:
            old = self.end.get(i)
            if old is None or _FIRST[end] < _FIRST[old[0]]:
                self.end[i] = (end, ref)

    def has(self, ids: Sequence[int]) -> bool:
        return bool(ids) and all(i in self.end for i in ids)

    def left(self) -> List[int]:
        return [i for i in self.due if i not in self.end]

    def closed(self) -> Dict[str, Any]:
        """{"marks", "holes", "outlets", "asked", "named", "rows": [{sheet, at_sheet_pt, what, tag, end, ref}]}; marks = holes + outlets + asked + named, always."""
        rows = []
        for i in self.due:
            end, ref = self.end[i]
            m = self.book.marks[i]
            rows.append({"sheet": m["sheet"], "at_sheet_pt": [round(v, 1) for v in m["at"]] if m["at"] else None, "what": "+".join(m["what"]), "tag": m["tag"], "end": end, "ref": ref})
        return summed(rows)


def summed(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = {k: sum(r["end"] == k for r in rows) for k in _FIRST}
    return {"marks": len(rows), "holes": n[HOLE], "outlets": n[OUTLET], "asked": n[ASKED], "named": n[NAMED], "rows": rows}


def with_outlets(ledger: Dict[str, Any], outlets: Sequence[dict], listed: Sequence[dict]) -> Dict[str, Any]:
    """The ledger once the fixtures' outlets are placed: a pipe end a fixture took ends as that outlet, by its number, or with the reason its outlet has no
    place. `ref` was the end's own mark until now; an outlet and a listed fixture carry the marks they stand on (`marks`)."""
    put = {k: o["no"] for o in outlets for k in o.get("marks") or ()}
    why = {k: n["reason"] for n in listed for k in n.get("marks") or ()}
    rows = [r if r["end"] != OUTLET else dict(r, ref=put[r["ref"]]) if r["ref"] in put else dict(r, end=NAMED, ref=why.get(r["ref"], NO_END)) for r in ledger["rows"]]
    return summed(rows)


def once(marks: Sequence[Any], loose: Sequence[dict]) -> List[dict]:
    """The loose readings of a floor without those that are a mark already, or another loose reading, at the same place. Of two loose ones the riser's tag
    says more than the bare mark."""
    seen = {i for m in marks for i in m.ids}
    out = []
    for x in sorted(loose, key=lambda x: bool(x.get("mark"))):
        if x["ids"] and all(i in seen for i in x["ids"]):
            continue
        seen |= set(x["ids"])
        out.append(x)
    return [x for x in loose if any(x is y for y in out)]


def one_place(here: List[Any], near: float) -> List[Any]:
    """`here` without the ends drawn without a tag that stand on another mark: two pipes cannot stand within an inch of one another, so the second drawing of
    the place (the drain sheet's and the water sheet's, a ring and its fill) is the same pipe. What it is drawn as is kept when it says something else."""
    out: List[Any] = []
    for m in sorted(here, key=lambda m: m.kind == "pipe" and not m.tags and not m.rows):
        host = None
        if m.kind == "pipe" and not m.tags and not m.rows and not m.through:
            d = [(math.dist(q.at, m.at), k) for k, q in enumerate(out) if q.page == m.page and "drain" not in str(q.kind)]
            host = out[min(d)[1]] if d and min(d)[0] <= near else None
        if host is None:
            out.append(m)
            continue
        host.ids = host.ids + m.ids
        if m.service and host.service and m.service != host.service:
            host.also = sorted(set(host.also or ()) | {m.service})
    return [m for m in here if any(m is q for q in out)]


def words(ledger: Dict[str, Any], sleeves: int = 0) -> str:
    """The sum of a floor in one sentence for the notes of its sheet."""
    n = ledger["marks"]
    parts = [f"{ledger['holes']} belong{'s' if ledger['holes'] == 1 else ''} to the {sleeves} sleeve{'s' if sleeves != 1 else ''} drawn (a pipe that both plans draw has two marks or more)" if ledger["holes"] and sleeves else f"{ledger['holes']} {'are' if ledger['holes'] != 1 else 'is'} drawn as sleeves" if ledger["holes"] else "none is drawn as a sleeve"]
    parts += [f"{ledger['outlets']} {'are' if ledger['outlets'] != 1 else 'is'} drawn as {'outlets of fixtures' if ledger['outlets'] != 1 else 'the outlet of a fixture'}"] if ledger.get("outlets") else []
    parts += [f"{ledger['asked']} wait{'s' if ledger['asked'] == 1 else ''} for an answer"] if ledger["asked"] else []
    parts += [f"{ledger['named']} {'are' if ledger['named'] != 1 else 'is'} listed or counted in these notes with the reason"] if ledger["named"] else []
    return (f"The plumbing plans draw {n} mark{'s' if n != 1 else ''} that a hole of this slab could belong to (pipes, tags and drains of this floor, and pipes that go up from the floor below): "
            + ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] + ".")


__all__ = ["Book", "Ends", "once", "one_place", "words", "summed", "with_outlets", "HOLE", "OUTLET", "ASKED", "NAMED", "NO_END", "ONE_MARK_PT"]
