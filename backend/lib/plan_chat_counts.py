"""THE ASSISTANT SAYS OF A MARK WHAT THE TAKE-OFF SAYS OF IT: the same number, the same words of certainty, or none.

The take-off gives the plans' own count of a mark the schedule disagrees with when it is proven (the tag is printed at every
counted place, or a person confirmed the plans), and says that the schedule has another number. The assistant said only "they
disagree" and gave no number. And where the take-off says "at least", the assistant gave the bare number.

So a count question brings, beside the located symbols, one record a mark (RECORD_TYPE) with the take-off's own sentences, made by
the take-off's own code (lib.plan_count_questions.apply) from the asker's project. The answer repeats a sentence word for word: that
is the only way its numbers pass the gate (`without`). "There are 132 PTAC-7", with the schedule's other number left out, does not.

A FLOOR'S FIGURE IS NO SURER THAN THE BUILDING'S. Where the take-off says "at least" and nobody knows where one may be missing, so does
every figure of the mark: the floors' and the apartments' too, as the model is shown them (`doubt`, `figure`) and as they are sent
(`overstated`). Where the drawing prints a tag that is not counted, only the floors it may be on say it (`low_on`), as the take-off's own
lines do. Where the schedule has another
number and nothing proves the plans', the take-off gives none, and neither does the assistant, for a floor either: tags the reading
missed are missing on some floor, and nobody knows on which.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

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
        if n and not refused and (S._qty_check(fam, [t], n)[0] in ("disagrees", "twice") or _twice(fam, t)):
            held.add(t)
        elif X._mech_minimum(rows, fam, t, n):
            low.add(t)
    return held, low


def _twice(fam: Any, tag: str) -> str:
    """why a mark's number is not settled: part of a floor is on its sheet twice, "" when it is not"""
    from lib import plan_floor_once as FO
    from lib import plan_search as S
    return FO.drawn_twice(S._resolved(fam, [tag]))[0]


def not_settled(rows: Sequence[Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about that can be counted twice: no number, and why. The take-off shows what is counted so far."""
    from lib import plan_search as S
    book = S.glyph_books(rows).totals
    why = {t: w for fam in book.families.values() for t in map(str, fam.tags) for w in [_twice(fam, t)] if w} if book is not None else {}
    return [_record(it["mark"], [f"{it['mark']}: no settled number, because {why[it['mark']]}. The take-off shows what is counted so far."])
            for it in _asked([{"mark": t} for t in sorted(why)], subject)] if why else []


def low_on(fam: Any, tag: str, floor: Any) -> bool:
    """whether the number of a mark the take-off gives as "at least" is "at least" on this floor too"""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    if not (getattr(fam, "short", None) or {}).get(tag) or not X._agrees(fam, tag):
        return True                                       # (no number of the schedule says that none was missed)
    return bool(X.short_on(fam, tag, [r for r in S._resolved(fam, [tag]) if S._row_floor(r) == floor]))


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
    out, open_marks = [], {r["mark"] for r in not_settled(rows, subject)}
    for it in _asked(items, subject):
        if it["mark"] in open_marks:
            continue
        whose = f" ({it['set_label']})" if sum(i["mark"] == it["mark"] for i in items) > 1 else ""       # two sets or two schedules: each named
        head = X.Line(it["trade"], it["item"], it["mark"], X.BUILDING, "", None, "ea", it["set_label"], "", "", "", "", it["base"])
        done = nq.apply(X.Takeoff([], [head]), dict(model, items=[it]), answers) if model else X.Takeoff([], [head])
        done = X.Takeoff([ln for ln in done.lines if ln.tag == it["mark"]], [ln for ln in done.refused if ln.tag == it["mark"]])
        if any(not ln.counted for ln in done.refused) and (it["item"], it["mark"]) not in held:
            continue                                                              # (the symbols of both sets together are the schedule's number)
        total = f"{sum(ln.qty for ln in done.lines):g}"
        whole = [ln.reason.rstrip(".") for ln in done.refused] or [f"{it['mark']}: {total}, {done.lines[0].check}"]
        whole = [w if w.startswith(it["mark"]) else f"{it['mark']}: {w}" for w in whole]
        floors = [f"{it['mark']}, {_floor(ln.level)}: " + (f"at least {ln.qty:g}" if ln.minimum else f"{ln.qty:g}, {ln.check}") for ln in done.lines]
        out.append(_record(it["mark"], [f"{s}{whose}." for s in whole + floors]))
    return out


def at_least(rows: Sequence[Dict[str, Any]], subject: str) -> List[Dict[str, Any]]:
    """The marks asked about whose number the take-off gives as "at least": the building's sentence, and its floors for an answer that
    does not pass."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    book = S.glyph_books(rows).totals
    out, open_marks = [], {r["mark"] for r in not_settled(rows, subject)}            # (a mark of two schedules: not settled in one is not settled)
    for name, fam in sorted(book.families.items()) if book is not None else ():
        for it in _asked([{"mark": t} for t in map(str, fam.tags) if t in doubt(book, fam)[1] and t not in open_marks], subject):
            t = it["mark"]
            n, why = S._building_count(book, fam, [t]), X._mech_minimum_check(fam, t)
            says = [f"{t}: {why.replace('at least this many', f'at least {n}', 1)}."] if n else []
            by = [(_floor(book.titles.get(k) or k), S._floor_count(book, fam, [t], k), low_on(fam, t, k))
                  for k in sorted({S._row_floor(r) for r in S._resolved(fam, [t])} - {None, ""})]
            by = [f"{lv} {figure(m, low)}" for lv, m, low in by if m]
            text = says + ([f"{t} by floor: {'; '.join(by)}."] if by else [])
            if text:
                out.append(_record(t, says, "\n".join(text)))
    return out


def also_printed(rows: Sequence[Dict[str, Any]], subject: str, said: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """The marks asked about with printed tags that are not counted, but those with a record already (`said`): the number the schedule
    agrees with, and a mark that has no number. In the take-off's words. And what the take-off says once for a schedule, for the marks
    asked about: of each where they are few."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    book = S.glyph_books(rows).totals
    out = []
    for name, fam in sorted(book.families.items()) if book is not None else ():
        together = X.said_once(fam)
        nowhere = {t for _s, ts in together for t in ts if fam.short[t]["only"]}
        for it in _asked([{"mark": t} for t in sorted(fam.short or {}) if t not in said and t not in nowhere and X.left_out(fam, t)], subject):
            t = it["mark"]
            if _twice(fam, t):
                continue
            n = S._building_count(book, fam, [t]) if t in fam.tags and X._agrees(fam, t) else None
            also = X.left_out(fam, t)
            out.append(_record(t, [f"{t}: {f'{n}, as the schedule says' if n else 'no number is given'}. {also[:1].upper()}{also[1:]}."]))
        for sentence, marks in together:
            here = [it["mark"] for it in _asked([{"mark": t} for t in marks], subject)]
            once = [(here[0], sentence)] if len(here) >= X.ONCE_FROM else [(t, X._own_again(fam, t)) for t in here]
            out += [_record(t, [f"{s[:1].upper()}{s[1:]}."]) for t, s in once]
        blank = X.blank_once(fam)
        asked = [it["mark"] for it in _asked([{"mark": t} for t in map(str, fam.tags) if t in fam.short and X._has_a_line(fam, t)], subject)] if blank else []
        out += [_record(t, [f"{blank[:1].upper()}{blank[1:]}."]) for t in asked[:1]]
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


def _figures(book: Any, fam: Any, tag: str) -> Set[int]:
    """every number that is a count of this mark, or of all its schedule's marks with it: in the building, on a floor, in an apartment"""
    from lib import plan_search as S
    out = set()
    for tags in ([tag], list(map(str, fam.tags))):
        rows = S._resolved(fam, tags)
        out |= {S._resolved_n(fam, tags), len(rows)}
        for key in (S._row_floor, lambda r: r.get("unit"), lambda r: (S._row_floor(r), r.get("unit"))):
            out |= set(Counter(key(r) for r in rows).values())
    return out - {0}


def _is_the_figure(book: Any, marks: Set[str], value: int, where: str) -> bool:
    """whether `value` is the take-off's own number of these marks for the place that is said: the building when none is"""
    from lib import plan_count_figures as F
    from lib import plan_search as S
    fams = [(fam, tags) for fam in book.families.values() for tags in [[t for t in map(str, fam.tags) if t.upper() in marks]] if tags]
    said = F.place(where)
    if len(fams) != 1 or said is None:
        return False
    fam, tags = fams[0]
    floors, lost = S._clause_floors(said, book)
    units, gone = S._clause_units(said, book)
    if lost or gone or len(units) > 1:
        return False
    if units:
        (u, k), = units.items()
        return (S._unit_counts(book, fam, tags, k) or {}).get(u) == value
    if floors:
        ns = [S._floor_count(book, fam, tags, k) for k in floors]
        return None not in ns and sum(ns) == value
    return S._building_count(book, fam, tags) == value


def overstated(text: str, records: Sequence[Dict[str, Any]], intent: str = "count", subject: str = "", question: str = "",
               beside: Sequence[Sequence[Dict[str, Any]]] = (), elsewhere: Sequence[str] = (), about: Sequence[str] = ()) -> bool:
    """A figure of a mark the take-off gives as "at least" is said without it, or one of a mark in doubt outside the take-off's own sentence:
    for the building, a floor or an apartment, in digits or in words, whether or not the mark is named (lib.plan_count_figures says whose a
    figure is). One nobody can be named for counts as the mark's when it is one of the mark's numbers and the mark's count was asked.
    `subject`, `question`: what was looked up and what the person wrote; `beside`, `elsewhere`, `about`: the records of the turn's other plan
    look-ups, what its other tools returned, and what those look-ups were about."""
    return _checked(text, records, intent, subject, question, beside, elsewhere, about)[0]


def _checked(text: str, records: Sequence[Dict[str, Any]], intent: str = "count", subject: str = "", question: str = "",
             beside: Sequence[Sequence[Dict[str, Any]]] = (), elsewhere: Sequence[str] = (), about: Sequence[str] = ()) -> Tuple[bool, List[Tuple[Any, bool]]]:
    """(whether the text is overstated, each figure with whether it is proven to be the take-off's lowest number for its place)"""
    from lib import plan_count_figures as F
    from lib import plan_search as S
    if not any(S.is_glyph_evidence(r) for r in records or ()):
        return False, []
    book = S.glyph_books(records).totals
    if book is None:
        return False, []
    marks = {name: doubt(book, fam) for name, fam in book.families.items()}
    held, low = (set().union(*(m[i] for m in marks.values())) for i in (0, 1))
    if not held and not low:
        return False, []
    strict = (intent or "").strip().lower() == "count"
    books = [book] + [b for b in (S.glyph_books(rs).totals for rs in beside if any(S.is_glyph_evidence(r) for r in rs)) if b is not None]
    known: Dict[str, Set[int]] = {}
    for b in books:
        for fam in b.families.values():
            for t in map(str, fam.tags):
                known.setdefault(t.upper(), set()).update(_figures(b, fam, t))
    ours = {t.upper() for t in held | low}
    for r in records:                                                             # (the numbers its own sentences give: the schedule's too)
        if is_one(r) and str(r["mark"]).upper() in ours:
            t = str(r["mark"]).upper()
            known[t] = known.get(t, set()) | {f.value for f in F.read(" ".join([*r["payload"]["says"], r["payload"]["instead"]]), [F.Mark(t, t, None)]) if t in f.owner}

    def kind_of(clause: str) -> Set[str]:
        if not re.search(r"[A-Za-z]{2}", clause):
            return set()
        return {str(t).upper() for b in books for _f, tags in S._clause_subjects(clause, b) or [] for t in tags}

    # whose count was asked: the marks named, else every mark of what was looked up
    wanted = strict or bool(F.ASKS.search(F.fold(question)) and (not intent or S._named_tags(question, held | low) or kind_of(question) & ours))
    named = {t.upper() for t in S._named_tags(f"{subject} {question}", {str(t) for b in books for f in b.families.values() for t in f.tags})}
    looked_up = {str(r["mark"]).upper() for r in records if is_one(r)}            # (search_plans adds these only where a count was asked)
    asked = (ours & named if named or re.search(r"\b[A-Z]+-\d", str(subject).upper()) else ours) if wanted else ours & looked_up
    mine = {w for n, m in marks.items() if m[0] or m[1] for w in S.family_words(n)}

    def ours_too(rs: Sequence[Dict[str, Any]]) -> bool:                           # (the same thing looked up again by another name)
        return bool(S._named_tags(" ".join(f"{r.get('quote') or ''} {r.get('label') or ''} {' '.join(map(str, r.get('tags') or []))}" for r in rs), held | low))
    # nouns of other things: what the other look-ups were about, and what else the person asked the number of
    said = [a for a, rs in zip(about, beside) if not ours_too(rs)]
    phrases = [(p, bool(S._named_tags(p, held | low) or kind_of(p) & ours)) for p in F.things_asked(question)]
    said += [p for p, us in phrases if not us] if any(us for _p, us in phrases) else []
    others = {S._stem(w) for a in said for w in re.findall(r"[^\W\d_]{3,}", F.fold(a))}
    quotes = [str(r.get("quote") or "") for rs in (records, *beside) for r in rs if not S.is_glyph_evidence(r) and not is_one(r)]
    bare = S._strip_citations(without(text, records), S._citation_texts(records))
    figures = [(f, f.owner & ours or (asked if not f.owner else set()))
               for f in F.read(bare, [F.Mark(t, t, frozenset(v)) for t, v in known.items()], kind_of, others - mine, [*elsewhere, *quotes])]
    unsure = {t.upper() for t in held}

    def sure_there(of: Set[str], where: str) -> bool:
        """nothing printed of these marks is left out on the floors that are said (low_on)"""
        said = F.place(where)
        if said is None:
            return False
        floors = {*S._clause_floors(said, book)[0], *S._clause_units(said, book)[0].values()} - {None, ""}
        return bool(floors) and not any(low_on(fam, t, k) for name, fam in book.families.items() for t in marks[name][1] if t.upper() in of for k in floors)
    proven = [(f, bool(of and not of & unsure and (f.least or f.soft or sure_there(of, f.where)) and _is_the_figure(book, of, f.value, f.where))) for f, of in figures]
    counted = any(f.least and of & asked and any(f.value in known[t] for t in of) for f, of in figures)
    for (f, of), (_f, right) in zip(figures, proven):
        if not of or not f.named and not asked and not f.goes_on:
            continue
        if f.holds and (counted or not of & asked):                               # ("5 rooms have one" stands for the count only where none is given)
            continue
        if not any(f.value in known[t] for t in of) and not (strict and f.named) and not (f.soft and of & asked):
            continue
        if of & unsure or not f.least and not right:
            return True, proven
    return False, proven


def settled_out(text: str, records: Sequence[Dict[str, Any]], intent: str) -> str:
    """For the group's gate, which refuses a figure of a sentence that names no mark: `text` without the figures that are proven here. "At
    least 5", "5 or more", "minimum 5" where 5 is the take-off's own number for the place that is said; and a weight, a size or a power that
    a record prints just so, which is no count."""
    from lib import plan_count_figures as F
    from lib import plan_search as S
    spans = []
    wrong, figures = _checked(text, records, intent)
    if not wrong:
        lowest = F.lowest_in_digits(text)
        said = [(f, right) for f, right in figures if f.digits and (f.least or f.soft)]
        if [v for v, _a, _b in lowest] == [f.value for f, _r in said]:            # (each figure found is the one that was read)
            spans += [(a, b) for (_v, a, b), (_f, right) in zip(lowest, said) if right]
            at = F.place(F.fold(text))                                             # every figure is proven for its floor: the floor's number is no other
            if figures and all(right for _f, right in figures) and at is not None and not S._clause_floors(at, S.glyph_books(records).totals)[1]:
                spans += [m.span(1) for m in F.FLOOR_NAME.finditer(text)]

    def key(m: "re.Match[str]") -> Tuple[str, str]:
        return m.group(1).replace(",", ""), re.sub(r"[\s.]|S$", "", m.group(2).upper())
    printed = {key(m) for r in records if not is_one(r) for m in F.PROPERTY.finditer(str(r.get("quote") or ""))}
    spans += [m.span(1) for m in F.PROPERTY.finditer(text) if key(m) in printed]
    for a, b in spans:
        text = text[:a] + " " * (b - a) + text[b:]
    return text


def not_as_said(text: str, hits: Sequence[Dict[str, Any]], question: str = "", trace: Sequence[Dict[str, Any]] = ()) -> str:
    """For an answer no gate has read (a private chat): "" when it keeps the certainty, else what is sent in its place. `hits`: what each
    search of this turn found, one job a search; `question`: what the person wrote; `trace`: what every tool of the turn returned."""
    hits = [h for h in hits or () if h.get("records")]
    told = [str(t.get("result") or "") for t in trace or () if t.get("tool") not in PLAN_TOOLS]
    bad = []
    for h in hits:
        rest = [x for x in hits if x is not h and x.get("subject") != h.get("subject")]
        if overstated(text, h["records"], h.get("intent") or "", h.get("subject") or "", question, [x["records"] for x in rest], told,
                      [x.get("subject") or "" for x in rest]):
            bad.append(h["records"])
    return "\n".join(dict.fromkeys(x for x in map(fallback, bad) if x)) or NO_NUMBER if bad else ""


#: tools whose answer is the plans' own: a figure in it is what is being checked, not another thing's
PLAN_TOOLS = ("search_plans", "query_plan", "send_plan_file")
NO_NUMBER = "The take-off does not give an exact number for this. Look at the take-off's list for what it says."


def note(instead: str) -> str:
    return ("Before this goes out: a count in your answer is said more surely than the take-off says it. Keep \"at least\" with every such "
            f"number, for a floor or an apartment too, or use these words as they are, and answer again: {instead}")
