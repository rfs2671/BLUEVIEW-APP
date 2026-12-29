"""THE ASSISTANT SAYS OF A MARK WHAT THE TAKE-OFF SAYS OF IT: the same number, the same words of certainty, or none.

The take-off gives the plans' own count of a mark the schedule disagrees with when it is proven (the tag is printed at every
counted place, or a person confirmed the plans), and says that the schedule has another number. The assistant said only "they
disagree" and gave no number. And where the take-off says "at least", the assistant gave the bare number.

So a count question brings, beside the located symbols, one record a mark (RECORD_TYPE) with the take-off's own sentences, made by
the take-off's own code (lib.plan_count_questions.apply) from the asker's project. The answer repeats a sentence word for word: that
is the only way its numbers pass the gate (`without`). "There are 132 PTAC-7", with the schedule's other number left out, does not.

A FLOOR'S FIGURE IS NO SURER THAN THE BUILDING'S. Where the take-off says "at least", so does every figure of the mark: the floors' and
the apartments' too, as the model is shown them (`doubt`, `figure`) and as they are sent (`overstated`). Where the schedule has another
number and nothing proves the plans', the take-off gives none, and neither does the assistant, for a floor either: tags the reading
missed are missing on some floor, and nobody knows on which.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

RECORD_TYPE = "takeoff_count"


def is_one(r: Dict[str, Any]) -> bool:
    return r.get("record_type") == RECORD_TYPE


def _record(mark: str, says: Sequence[str], instead: str = "") -> Dict[str, Any]:
    """`says`: the sentences the answer may repeat; `instead`: what is sent when an answer about the mark does not pass"""
    return {"record_type": RECORD_TYPE, "mark": mark, "quote": "", "payload": {"says": list(says), "instead": instead or " ".join(says[:1])}}


def doubt(book: Any, fam: Any) -> Tuple[Set[str], Set[str]]:
    """(held, low): the marks of a schedule the take-off gives no bare number for, on any floor and in any apartment.
    held: the schedule has another number (or it is not sure each floor is counted once): only the take-off's own sentences have figures.
    low: the take-off's number is "at least"; so is every part of it."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    held, low = set(), set()
    if fam.why or fam.plan_only is not None or book.opening:
        return held, low
    refused = S._building_refused(book, fam)
    for t in map(str, fam.tags):
        rows = S._resolved(fam, [t])
        n = S._resolved_n(fam, [t])
        if n and not refused and S._qty_check(fam, [t], n)[0] in ("disagrees", "twice"):
            held.add(t)
        elif X._mech_minimum(rows, fam, t, n):
            low.add(t)
    return held, low


def figure(n: Any, least: bool) -> str:
    return f"at least {n}" if least else str(n)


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


def settled(rows: Sequence[Dict[str, Any]], model: Optional[Dict[str, Any]], answers: Dict[str, Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about that the schedule has another number for: the take-off's number with the schedule's beside it, or its own
    words that it gives none. `model` None: the take-off's questions are not built yet, and nothing is known to be settled."""
    from lib import plan_count_questions as nq
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    book = S.glyph_books(rows).totals
    held = {(name, t) for name, fam in book.families.items() for t in doubt(book, fam)[0]} if book is not None else set()
    mine = nq.equipment_items(rows, {})
    here = {(i["track"], i["item"], i["mark"]) for i in mine}
    items = [i for i in model["items"] if i["source"] == nq.EQUIPMENT and (i["track"], i["item"], i["mark"]) in here] if model else mine
    out = []
    for it in _asked(items, subject):
        whose = f" ({it['set_label']})" if sum(i["mark"] == it["mark"] for i in items) > 1 else ""       # two sets or two schedules: each named
        head = X.Line(it["trade"], it["item"], it["mark"], X.BUILDING, "", None, "ea", it["set_label"], "", "", "", "", it["base"])
        done = nq.apply(X.Takeoff([], [head]), dict(model, items=[it]), answers) if model else X.Takeoff([], [head])
        if any(not ln.counted for ln in done.refused) and (it["item"], it["mark"]) not in held:
            continue                                                              # (the symbols of both sets together are the schedule's number)
        total = f"{sum(ln.qty for ln in done.lines):g}"
        whole = [ln.reason.rstrip(".") for ln in done.refused] or [f"{it['mark']}: the plans show {total}, {done.lines[0].check}"]
        whole = [w if w.startswith(it["mark"]) else f"{it['mark']}: {w}" for w in whole]
        floors = [f"{it['mark']}, {_floor(ln.level)}: {ln.qty:g}, {ln.check}" for ln in done.lines]
        out.append(_record(it["mark"], [f"{s}{whose}." for s in whole + floors]))
    return out


def at_least(rows: Sequence[Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about whose number the take-off gives as "at least": the building's sentence, and its floors for an answer that
    does not pass."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    book = S.glyph_books(rows).totals
    out = []
    for name, fam in sorted(book.families.items()) if book is not None else ():
        for it in _asked([{"mark": t} for t in map(str, fam.tags) if t in doubt(book, fam)[1]], subject):
            t = it["mark"]
            n, why = S._building_count(book, fam, [t]), X._mech_minimum_check(fam, t)
            says = [f"{t}: {why.replace('at least this many', f'at least {n}', 1)}."] if n else []
            by = [(_floor(book.titles.get(k) or k), S._floor_count(book, fam, [t], k)) for k in sorted({S._row_floor(r) for r in S._resolved(fam, [t])} - {None, ""})]
            by = [f"{lv} at least {m}" for lv, m in by if m]
            text = says + ([f"{t} by floor: {'; '.join(by)}."] if by else [])
            if text:
                out.append(_record(t, says, "\n".join(text)))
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
    return "\n".join(dict.fromkeys(r["payload"]["instead"] for r in records or [] if is_one(r)))


def without(text: str, records: Sequence[Dict[str, Any]]) -> str:
    """`text` with the take-off's own sentences taken out, for the gate: what is left has to be proven like any other answer."""
    ours = lines(records) + [s for r in records or [] if is_one(r) for s in r["payload"]["instead"].split("\n") if s]
    for s in sorted(set(ours), key=len, reverse=True):
        words = r"[\s*_]+".join(re.escape(w) for w in s.rstrip(".").split())
        text = re.sub(r"(?<![\w.,-])" + words + r"(?!\w|[.,]\d|-\w)", " ", text or "", flags=re.I)
    return text


_N = r"\d[\d,]*(?:\.\d+)?"
_WORDS = (r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty"
          r"|hundred|dozen|a\s+(?:couple|pair|single)|(?:only|just|exactly|is|are|has|have)\s+one)")
#: a number said as the lowest it can be
_LEAST = re.compile(rf"\b(?:at\s+least|no\s+fewer\s+than|a\s+minimum\s+of)\s+(?:{_N}|{_WORDS}|one)(?![\w-])|(?<![\w.-])(?:{_N}|{_WORDS}|one)\s+or\s+more\b", re.I)
#: a place, not a count: "floor 2", "floors 2, 3 and 4" is split at its commas, "2nd floor", "apartment 2"
_PLACE = re.compile(r"\b(?:floors?|levels?|apartments?|apts?\.?|units?|sheets?|pages?)\s+#?\d+[A-Z]?\b|\b\d+(?:st|nd|rd|th)\b", re.I)
_FIGURE = re.compile(rf"(?<![\w.-])[x\u00d7]?\s?({_N})\s?(?:[x\u00d7]|ea\b|pcs?\b)?(?!\w)|\b({_WORDS})\b", re.I)


#: a line that is about a place or a sum, and names no mark: it goes on about the one before ("WH-1:", then "- Roof: 2")
_GOES_ON = re.compile(r"\b(?:floor|level|roof|cellar|basement|mezzanine|bulkhead|penthouse|apartment|apt|unit|total|altogether|in all|all together|of them|each"
                      r"|there (?:is|are)|\d{1,2}[A-Z])\b", re.I)
_NUMBER = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
                                      "nineteen twenty".split(), 1)}


def _figures(book: Any, fam: Any) -> Set[int]:
    """every number that is a count of this schedule's marks: each mark's and all of them, in the building, on a floor, in an apartment"""
    from lib import plan_search as S
    out = set()
    for tags in [[str(t)] for t in fam.tags] + [list(fam.tags)]:
        rows = S._resolved(fam, tags)
        out |= {S._resolved_n(fam, tags), len(rows)}
        for key in (S._row_floor, lambda r: r.get("unit"), lambda r: (S._row_floor(r), r.get("unit"))):
            out |= set(Counter(key(r) for r in rows).values())
    return out - {0}


def overstated(text: str, records: Sequence[Dict[str, Any]], intent: str = "count") -> bool:
    """A figure of a mark the take-off gives as "at least" is said without it, or one of a mark in doubt outside the take-off's own
    sentence: for the building, a floor or an apartment, in digits or in words."""
    from lib import plan_search as S
    if not any(S.is_glyph_evidence(r) for r in records or ()):
        return False
    books = S.glyph_books(records)
    if books.totals is None:
        return False
    fams = books.totals.families
    marks = {name: doubt(books.totals, fam) for name, fam in fams.items()}
    if not any(h or w for h, w in marks.values()):
        return False
    strict = (intent or "").strip().lower() == "count"
    counts = {} if strict else {name: _figures(books.totals, fam) for name, fam in fams.items()}
    cites = S._citation_texts(records)
    about: List[Tuple[str, Set[str]]] = []
    for c in S._clauses(without(text, records)):
        now = [(f.name, set(map(str, tags))) for f, tags in S._clause_subjects(c, books.totals) or [] if f.name in marks]
        # (also where another word hides whose count it is)
        now += [(n, set(map(str, S._named_tags(c, f.tags)))) for n, f in fams.items() if S._named_tags(c, f.tags)]
        if now or not _GOES_ON.search(c):
            about = now
        held = any(marks[n][0] & tags for n, tags in about)
        if not held and not any(marks[n][1] & tags for n, tags in about):
            continue
        bare = S._strip_citations(c, cites)
        for tag in sorted({str(t) for f in fams.values() for t in f.tags}, key=len, reverse=True):
            bare = re.sub(S._ALNUM_BEFORE + re.escape(tag) + S._ALNUM_AFTER, " ", bare, flags=re.I)
        bare = _PLACE.sub(" ", bare if held else _LEAST.sub(" ", bare))
        said = [(m.group(1) or m.group(2)).lower().replace(",", "") for m in _FIGURE.finditer(bare)]
        if not strict:                                                            # "HP-1 is 1.5 tons": only what is a count of it
            mine = set().union(*(counts[n] for n, _t in about))
            said = [v for v in said if not v[0].isdigit() and _NUMBER.get(v.split()[-1], 0) in mine | {0} or v.isdigit() and int(v) in mine]
        if said:
            return True
    return False


def not_as_said(text: str, hits: Sequence[Dict[str, Any]]) -> str:
    """For an answer no gate has read (a private chat): "" when it keeps the certainty, else what is sent in its place. `hits`: what each
    search of this turn found, one job a search."""
    bad = [h.get("records") or [] for h in hits or () if overstated(text, h.get("records") or [], "")]
    return "\n".join(dict.fromkeys(x for x in map(fallback, bad) if x)) or NO_NUMBER if bad else ""


NO_NUMBER = "The take-off does not give an exact number for this. Look at the take-off's list for what it says."


def note(instead: str) -> str:
    return ("Before this goes out: a count in your answer is said more surely than the take-off says it. Keep \"at least\" with every such "
            f"number, for a floor or an apartment too, or use these words as they are, and answer again: {instead}")
