"""THE ASSISTANT SAYS OF A MARK WHAT THE TAKE-OFF SAYS OF IT: the same number, the same words of certainty, or none.

The take-off gives the plans' own count of a mark the schedule disagrees with when it is proven (the tag is printed at every
counted place, or a person confirmed the plans), and says that the schedule has another number. The assistant said only "they
disagree" and gave no number. And where the take-off says "at least", the assistant gave the bare number.

So a count question brings, beside the located symbols, one record a mark (RECORD_TYPE) with the take-off's own sentences, made by
the take-off's own code (lib.plan_count_questions.apply) from the asker's project. The answer repeats a sentence word for word: that
is the only way its numbers pass the gate (`without`). "There are 132 PTAC-7", with the schedule's other number left out, does not.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

RECORD_TYPE = "takeoff_count"


def is_one(r: Dict[str, Any]) -> bool:
    return r.get("record_type") == RECORD_TYPE


def _record(mark: str, says: Sequence[str], n: Any = None) -> Dict[str, Any]:
    """`n`: the number that is only a lowest number ("at least")"""
    return {"record_type": RECORD_TYPE, "mark": mark, "quote": "", "payload": {"says": list(says), "at_least": n}}


def _floor(level: str) -> str:
    """as the take-off names it; a title that is no one floor it knows stays as it is printed"""
    from lib import plan_takeoff_plain as PL
    keys = PL.floor_keys(level)
    return PL.floor_label(keys[0]) if len(keys) == 1 and keys[0] != "Other" else level


def in_doubt(rows: Sequence[Dict[str, Any]], subject: str) -> bool:
    """whether a mark that is asked about has another number in the schedule (else there is nothing to look up)"""
    from lib import plan_count_questions as nq
    return bool(rows) and bool(_asked(nq.equipment_items(rows, {}), subject))


def _asked(items: Sequence[Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    from lib import plan_search as S
    named = S._named_tags(subject, {i["mark"] for i in items})
    return [i for i in items if i["mark"] in named] if named or re.search(r"\b[A-Z]+-\d", str(subject).upper()) else list(items)


def settled(rows: Sequence[Dict[str, Any]], model: Dict[str, Any], answers: Dict[str, Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about whose number the take-off gives though the schedule has another one."""
    from lib import plan_count_questions as nq
    from lib import plan_takeoff_export as X
    here = {(i["track"], i["item"], i["mark"]) for i in nq.equipment_items(rows, {})}
    items = [i for i in model["items"] if i["source"] == nq.EQUIPMENT and (i["track"], i["item"], i["mark"]) in here]
    out = []
    for it in _asked(items, subject):
        whose = f" ({it['set_label']})" if sum(i["mark"] == it["mark"] for i in items) > 1 else ""       # two sets or two schedules: each named
        head = X.Line(it["trade"], it["item"], it["mark"], X.BUILDING, "", None, "ea", it["set_label"], "", "", "", "", it["base"])
        done = nq.apply(X.Takeoff([], [head]), dict(model, items=[it]), answers)
        if not done.lines or any(not ln.counted for ln in done.refused):
            continue                                                              # not every plan of it is settled: no number, as before
        total = f"{sum(ln.qty for ln in done.lines):g}"
        whole = [ln.reason.rstrip(".") for ln in done.refused] or [f"{it['mark']}: the plans show {total}, {done.lines[0].check}"]
        floors = [f"{it['mark']}, {_floor(ln.level)}: {ln.qty:g}, {ln.check}" for ln in done.lines]
        out.append(_record(it["mark"], [f"{s}{whose}." for s in whole + floors]))
    return out


def at_least(rows: Sequence[Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about whose number the take-off gives as "at least"."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    book = S.glyph_books(rows).totals
    out = []
    for name, fam in sorted(book.families.items()) if book is not None else ():
        if fam.why or fam.plan_only is not None:
            continue
        for it in _asked([{"mark": str(t)} for t in fam.tags], subject):
            n = S._building_count(book, fam, [it["mark"]])
            if n and X._mech_minimum(S._resolved(fam, [it["mark"]]), fam, it["mark"], n):
                out.append(_record(it["mark"], [f"{it['mark']}: {X._mech_minimum_check(fam, it['mark']).replace('at least this many', f'at least {n}', 1)}."], n))
    return out


def lines(records: Sequence[Dict[str, Any]]) -> List[str]:
    return list(dict.fromkeys(s for r in records or [] if is_one(r) for s in r["payload"]["says"]))         # (asked twice in one talk: said once)


def render(records: Sequence[Dict[str, Any]]) -> str:
    """What the model is shown. "" when there is nothing of the kind, and then nothing else it is shown changes."""
    said = lines(records)
    return "" if not said else "\n".join([
        "The take-off's own words for these marks. They stand in place of anything above that says to state no number, or that gives the "
        "number without \"at least\". Answer with the sentence that fits, word for word, and leave nothing of it out:"] + [f"- {s}" for s in said])


def fallback(records: Sequence[Dict[str, Any]]) -> str:
    """The answer when what the model wrote does not pass: the building's sentence of each mark."""
    return "\n".join(dict.fromkeys(r["payload"]["says"][0] for r in records or [] if is_one(r)))


def without(text: str, records: Sequence[Dict[str, Any]]) -> str:
    """`text` with the take-off's own sentences taken out, for the gate: what is left has to be proven like any other answer."""
    for s in sorted(lines(records), key=len, reverse=True):
        words = r"[\s*_]+".join(re.escape(w) for w in s.rstrip(".").split())
        text = re.sub(r"(?<![\w.,-])" + words + r"(?!\w|[.,]\d|-\w)", " ", text or "", flags=re.I)
    return text


def overstated(text: str, records: Sequence[Dict[str, Any]]) -> bool:
    """A number the take-off gives as "at least" is said as if it were exact."""
    from lib import plan_search as S
    low = [r for r in records or [] if is_one(r) and r["payload"].get("at_least")]
    if not low:
        return False
    rest = without(text, records)
    return any(S._named_tags(c, [r["mark"]]) and re.search(rf"(?<![\w.-]){r['payload']['at_least']}(?![\w-])", c) and not re.search(r"\bat least\b", c, re.I)
               for r in low for c in S._clauses(rest))
