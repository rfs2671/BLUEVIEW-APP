"""WHICH COUNTS ONE CONTRADICTION KEEPS BACK.

Every row of a sheet says how many labels of its schedule the sheet's own look found (payload.mech_count), so rows in hand that
number otherwise are a contradiction of that schedule on that sheet (lib.plan_search._invariant). It used to keep back every
equipment count of the set. What it really concerns:

  MORE rows than the look found     that schedule. Nothing is missing.
  FEWER, or two answers about it    rows are missing. That schedule, and every schedule the same sheet does not prove complete:
                                    one whose own rows there number what the look found is not concerned, one with no row there may
                                    have lost them all and is.

A schedule that is not in hand whole (a question about one mark brings the rows of that mark, and not all of its neighbours') is
short by itself: that says nothing of any other.

A MARK TWO SCHEDULES LIST is located once under each: whose it is, is not known, and it is that mark that has no number, not the
other marks of the two (shared_marks()).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

#: the end of every reason that keeps a sum back
from lib.plan_floor_once import NOT_ADDED, _and, _row_page


class Concern(NamedTuple):
    why: str
    names: frozenset
    #: True: `names` are the schedules concerned. False: every schedule but these
    only: bool


def concern(why: str, name: str, found: int, said: Iterable[int], proven: Iterable[str], whole: bool = True) -> Concern:
    """`found` rows of schedule `name` against what its own rows say (`said`); `proven`: the schedules the same sheet proves"""
    said = list(said)
    if not whole or len(said) == 1 and found > said[0]:
        return Concern(why, frozenset([name]), True)
    return Concern(why, frozenset(proven) - {name}, False)


def against(book: Any, name: Optional[str] = None) -> Dict[str, str]:
    """{floor: why} of the contradictions that concern the schedule `name` (all of them with none). A contradiction nothing is
    known of concerns every schedule."""
    if name is None:
        return dict(book.invariant)
    out = {}
    for k, why in book.invariant.items():
        known: Optional[List[Concern]] = book.concerns.get(k)
        mine = [c.why for c in known if (name in c.names) == c.only] if known else [why]
        if mine:
            out[k] = "; ".join(dict.fromkeys(mine))
    return out


def shared_marks(located: Sequence[Dict[str, Any]], name: str, tags: Sequence[str], lists: Dict[str, Set[str]]) -> Dict[str, Tuple[str, Set[tuple]]]:
    """{mark: (why it has no number, the sheets it stands on)} for the marks of schedule `name` that another schedule lists and
    that were located under that one too. `lists`: the marks of every schedule in hand."""
    others: Dict[str, Set[str]] = {}
    for r in located:
        fam, tag = (r.get("payload") or {}).get("family"), r.get("label")
        if tag in tags and fam != name and tag in lists.get(fam, ()):
            others.setdefault(str(tag), set()).add(str(fam))
    return {t: (f"{t} is a mark of {len(fs) + 1} schedules ({_and(sorted({name, *fs}))}), so {NOT_ADDED}",
                {_row_page(r) for r in located if r.get("label") == t}) for t, fs in others.items()}
