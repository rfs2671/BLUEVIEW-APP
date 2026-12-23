"""THE LEDGER OF SHEETS: every current page ends in exactly one of three groups.

    used    a step reads it, and the entry says for what
    aside   set aside, with the true reason (a schedule, a detail sheet, a duplicate ...)
    named   not read, or not used: whatever is left over, named with what stands in the way

A new way for a title to fail needs no new case: a page nothing claims lands in `named`. Pure: rows in, entries out.

"AT LEAST" MEANS SOMETHING OF THIS KIND MAY REALLY BE MISSING, and nothing else:
    by kind    a sheet touches only the totals its trade could hold; a sheet of unknown trade, every one
    by floor   only where the building could have a floor of that kind without a plan: a floor the used plans or the
               section prove exists that this trade has no used plan for, or when no floor is known at all
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

USED, ASIDE, NAMED = "used", "aside", "named"

#: the trades a quantity is taken from, or a plan is compared for
_QUANTITY_TRADES = {"A", "M", "S", "P"}
_TRADE = {"A": "architectural", "M": "mechanical", "S": "structural", "P": "plumbing", "E": "electrical",
          "FA": "fire alarm", "SP": "sprinkler", "G": "general", "Z": "zoning", "L": "landscape", "C": "civil"}

#: a sheet that is a document, not a plan of a floor. Over a title that ALSO names a floor's PLAN, these do not set it
#: aside: it may be that floor's plan, so it is named.
_DOCUMENT = ((r"\bSCHEDULES?\b", "a schedule sheet"), (r"\bDETAILS?\b", "a detail sheet"),
             (r"\bSECTIONS?\b", "a section sheet"), (r"\bELEVATIONS?\b", "an elevation sheet"),
             (r"\b(NOTES?|LEGENDS?|SYMBOLS?|ABBREVIATIONS?)\b", "a notes or legend sheet"),
             (r"\b(DIAGRAMS?|RISERS?)\b", "a diagram"), (r"\bTYPES\b", "a types sheet"),
             (r"\b(SPECIFICATIONS?|CALCULATIONS?)\b", "a text sheet"),
             (r"\b(COVER|INDEX|DRAWING\s+LIST|TITLE\s+SHEET)\b", "a cover or index sheet"))
#: a plan made for something else: never a floor's plan, whatever floor it names
_PURPOSE = ((r"\b(DEMOLITION|DEMO)\b", "a demolition plan"), (r"\b(REFLECTED|CEILINGS?|RCP)\b", "a ceiling plan"),
            (r"\bFURNITURE\b", "a furniture plan"), (r"\bFINISH(ES)?\b", "a finish plan"),
            (r"\b(POWER|LIGHTING)\b", "a power or lighting plan"),
            (r"\b(KEY\s+PLANS?|ENLARGED|UNIT\s+PLANS?)\b", "a key or enlarged plan"),
            (r"\b(SITE|PLOT|SURVEY|ZONING)\b", "a site or zoning sheet"), (r"\bENERGY\b", "an energy sheet"),
            (r"\b(ADA|ACCESSIBILITY|EGRESS|LIFE\s+SAFETY|OCCUPANCY|FIRE\s+SEPARATION|SMOKE)\b",
             "a life-safety or accessibility plan"),
            (r"\b(ISOMETRIC|RENDERS?|RENDERINGS?)\b", "an isometric or rendering"),
            (r"\b(KITCHEN|BATHROOM)S?\b", "an enlarged room plan"), (r"\bSLEEVES?\b", "a sleeve drawing"),
            (r"\bGRIDLINES?\b", "a gridline sheet"), (r"\b(MAP\s+OF|FLOOD\s+INSURANCE)\b", "a survey or map"),
            (r"\bFIRE\s+SAFETY\b", "a fire safety plan"))
#: sheet numbers that never carry a floor's plan
_NO_FLOOR_PREFIX = {"G", "Z", "L", "C"}
#: a floor's plan, by its title
_FLOOR_PLAN = r"\b(FLOOR|CELLAR|BASEMENT|ROOF|BULKHEAD|MEZZANINE|PENTHOUSE)\b.*\bPLANS?\b|\bFLOOR\s+PLANS?\b"
#: what on a roof sheet shows that it draws the bulkhead too: the bulkhead itself, or what stands in one
_BULKHEAD = (r"BULK?H?EAD|BLKHD|\bELEV(ATOR|\.)?\s*(MACHINE|MOTOR)\s*(ROOM|RM)\b|\bELEV(ATOR|\.)?\s+OVERRUN\b"
             r"|\bE\.?M\.?R\.?(?![A-Z])")
#: a pointer to the bulkhead's own sheet, which shows nothing of it here
_SEE_ELSEWHERE = r"\bSEE\b[^\n]{0,60}?(BULK?H?EAD|BLKHD)[^\n]*"
#: a drawing's scale: the word, or an architect's or engineer's ratio
_SCALE = r"\bSCALE\b|\d\s*/\s*\d+\s*\"\s*=|\d\s*\"\s*=\s*\d+\s*'"
#: words a floor's plan is titled with
_FLOOR_WORDS = r"\b(PLANS?|FLOORS?|FLRS?|LEVELS?|ROOF|CELLAR|BASEMENT|BULKHEAD|MEZZ\w*|PENTHOUSE)\b"


def _key(p: dict) -> str:
    return str(p.get("_id") or p.get("page_id") or f"{p.get('file_id')}:{p.get('page_number')}")


def _name(p: dict) -> str:
    return str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"


def _floor_order(f: str):
    return (0, int(f), "") if f.isdigit() else (1, 0, f)


def _levels(titles: Iterable[Any]) -> List[str]:
    """The floors any of these titles or level names name ("1", "cellar", "roof", "bulkhead" ..). "UNDERGROUND" is where
    pipe runs, not a floor the building has: only CELLAR or BASEMENT says there is a cellar."""
    from lib.plan_sheet_roles import title_levels
    got = set()
    for t in titles:
        t = re.sub(r"\bBULKEAD\b", "BULKHEAD", str(t or ""), flags=re.I)
        fs = {"bulkhead" if "bulkhead" in f else f for f in title_levels(t)}
        if re.search(r"\bUNDERGROUND\b", t, re.I) and not re.search(r"\b(CELLAR|BASEMENT)\b", t, re.I):
            fs.discard("cellar")
        got |= fs
    return sorted(got, key=_floor_order)


def _candidates(p: dict) -> List[str]:
    """Every name anything gave the sheet: a floor any of them names is a floor the sheet could hold."""
    out = [str(p.get("sheet_title") or "")]
    for v in ((p.get("title_read") or {}).get("sources") or {}).values() if isinstance(
            (p.get("title_read") or {}).get("sources"), dict) else ():
        out += [str(x) for x in (v if isinstance(v, list) else [v])]
    return [t for t in out if t]


def can_hold_a_floor(p: dict) -> bool:
    """Whether a sheet nothing reads could be some floor's plan, so that a total without it is "at least": nothing is
    known of its name, or some name anything gave it speaks of a plan or a floor."""
    from lib import plan_sheet_kind as K
    discs = set(K.disciplines_of(p))
    if discs and discs <= _NO_FLOOR_PREFIX:
        return False
    names = _candidates(p)
    return not names or any(re.search(_FLOOR_WORDS, n.upper()) or _levels([n]) for n in names)


def shows_bulkhead(p: dict) -> bool:
    """Whether the sheet itself shows a bulkhead: in its title, a drawing's caption, its own text or a room's label. The
    page reader's summary of the sheet is not the sheet."""
    said = _candidates(p) + [str(p.get("raw_text") or ""), str(p.get("spaces") or "")]
    text = "\n".join(said).upper().replace("\\N", "\n")
    return bool(re.search(_BULKHEAD, re.sub(_SEE_ELSEWHERE, " ", text)))


def _used_by_pairing(groups: Sequence[Tuple[str, List[dict]]]) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, set]]:
    """({page: what for}, {page: why refused}, {page: floors of its partner}) from the same pairing the pass runs, one
    drawing track at a time."""
    from lib import plan_derive
    used: Dict[str, str] = {}
    refused: Dict[str, str] = {}
    partner: Dict[str, set] = {}
    for _track, pages in groups:
        rows = [dict(p, page_id=_key(p)) for p in pages]
        got = plan_derive.pair_plan_sheets(rows)
        for a, m in got.get("pairs") or []:
            used.setdefault(a["page_id"], "the floor plan")
            used.setdefault(m["page_id"], "the mechanical plan")
            both = _levels([a.get("sheet_title"), m.get("sheet_title")])
            partner.setdefault(a["page_id"], set()).update(both)
            partner.setdefault(m["page_id"], set()).update(both)
        for a in list(got.get("arch_only") or []) + list(got.get("multi_level") or []):
            used.setdefault(a["page_id"], "the floor plan")
        for m in got.get("unpaired_mech") or []:
            used.setdefault(m["page_id"], "the mechanical plan")
        for p, why, _role in got.get("refused") or []:
            refused.setdefault(p["page_id"], why)
    return used, refused, partner


def _conflict(p: dict) -> str:
    said = (p.get("title_read") or {}).get("sources")
    said = said if isinstance(said, dict) else {}
    words = {"title_block": "the title block says", "drawing_list": "the drawing list says",
             "model": "the page reader says", "caption": "the drawing's caption says"}
    bits = [f"{words.get(k, k)} {', '.join(v) if isinstance(v, list) else v}"
            for k, v in sorted(said.items(), key=lambda kv: list(words).index(kv[0]) if kv[0] in words else 9) if v]
    return ", ".join(bits) if bits else "its title is read two ways"


def _say_why(why: str) -> str:
    """A pairing's reason without the bracketed working it carries for the record."""
    return re.sub(r"\s*\[[^\]]*\]\s*$", "", str(why or "")).strip().rstrip(".")


def sheet_trades(p: dict) -> Optional[frozenset]:
    """The quantity trades a sheet could hold: its title's trade words first ("PLUMBING PLAN" under an A number is
    plumbing), else its number's or its index's. None when nothing says (it could hold any); empty when it is a trade no
    quantity is taken from."""
    from lib import plan_sheet_kind as K
    from lib import plan_sheet_roles as R
    from lib.plan_title_floors import readable
    title = readable(p.get("sheet_title"))
    said = {d for rx, d in R._TITLE_DISC if rx.search(title)} or set(K.disciplines_of(p))
    return frozenset(said & _QUANTITY_TRADES) if said else None


def _paper(p: dict) -> bool:
    """A page of running text and no drawing (a letter, an agreement, a form): the page reader took it for text, it
    prints no drawing's sheet number and no scale, it names no room and its title no floor's plan. The stored rows hold
    no measure of line work, so a page the reader took for a plan or a detail is never called paper."""
    from lib import plan_text
    num = str(p.get("sheet_number") or "").strip()
    if num and plan_text.looks_like_a_sheet_number(num):
        return False
    if str(p.get("sheet_type") or "").lower() not in ("notes", "cover", "other") or p.get("spaces"):
        return False
    if re.search(_FLOOR_PLAN, str(p.get("sheet_title") or "").upper()):
        return False
    text = " ".join(str(p.get(k) or "") for k in ("raw_text", "notes", "summary"))
    return len(text) >= 80 and not re.search(_SCALE, text.upper())


def _shape(num: Any) -> str:
    """A sheet number's system: "A-101.00" -> "A-#", "A.1.1" -> "A.#.#"."""
    n = re.sub(r"\.0\d$", "", str(num or "").strip().upper())
    return re.sub(r"\d+", "#", n)


def _natural(num: str):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", num)]


def _span(nums: Sequence[str]) -> str:
    got = sorted({re.sub(r"\.0\d$", "", n) for n in nums}, key=_natural)
    return got[0] if len(got) == 1 else f"{got[0]} to {got[-1]}"


def read(pages: Iterable[dict], tracks: Optional[Sequence[Tuple[str, List[dict]]]] = None,
         levels: Sequence[str] = ()) -> Tuple[List[Dict[str, Any]], Dict[str, List[str]]]:
    """(one entry per page of `pages`, {trade: floors it has no used plan for}). `pages` are the project's current index
    rows; `tracks` is what the pass reads, per drawing track (server._glyph_track_pages), without it the pages are one
    set; `levels` are level names the building section prints. An entry: {"page", "key", "name", "group", "what", "step",
    "trades" (the totals it may leave short), "own", "floors" (the floors it may be), "structural"}. `step` is the kind of
    thing said about the sheet, None when nothing is."""
    from lib import plan_sheet_kind as K
    from lib import plan_sheet_roles as R
    from lib import plan_title_block as tb
    from lib import plan_title_floors as TF
    from lib.plan_stacks import below_slab_title

    pages = list(pages or ())
    if tracks is None:
        tracks = [("filed", pages)]
    in_tracks = {_key(p) for _t, ps in tracks for p in ps}
    used, refused, partner = _used_by_pairing(tracks)
    out: List[Dict[str, Any]] = []
    later: List[Dict[str, Any]] = []       # second plans of a floor: judged once every used floor is known

    def put(p, group, what, step=None):
        e = {"page": p, "key": _key(p), "name": _name(p), "group": group, "what": what, "step": step,
             "own": sheet_trades(p), "trades": [], "floors": _levels(_candidates(p)),
             "structural": "S" in K.disciplines_of(p)}
        out.append(e)
        return e

    for p in pages:
        k = _key(p)
        title = TF.readable(p.get("sheet_title"))
        read_ = p.get("title_read") or {}
        status = read_.get("status")
        if k not in in_tracks:
            put(p, ASIDE, "replaced by a newer copy of the sheet, or set aside by an answer or its drawing set")
            continue
        # a floor a drawing's caption alone names: said of a sheet that is read
        caption = "caption" if tb.from_caption(p) and _levels([p.get("sheet_title")]) else None
        if k in used:
            put(p, USED, used[k], caption)
            continue
        if _paper(p):
            put(p, ASIDE, "a text page", "paper")
            continue
        if p.get("is_spec_page"):
            put(p, ASIDE, "a specification or text page, not a drawing")
            continue
        if not title:
            if p.get("index_state") == "failed":
                put(p, NAMED, "the page could not be read", "failed")
            elif status == tb.CONFLICT:
                put(p, NAMED, _conflict(p), "conflict")
            else:
                put(p, NAMED, "its title could not be read", "title")
            continue
        if tb.TITLE_CUT in title:
            put(p, NAMED, "part of its title could not be read", "cut")
            continue
        discs = set(K.disciplines_of(p))
        own = sheet_trades(p) or frozenset()
        info = R.classify_sheet(p)
        floors = info["levels"] or list(K.floors_of(title))
        is_plan = bool(info["plan"] or TF.sheet_role(title) == "plan")
        floor_plan = is_plan and bool(floors)
        up = title.upper()
        purpose = next((said for rx, said in _PURPOSE if re.search(rx, up)), None)
        if "S" in own and re.search(r"\bFOUNDATION\b", up) and re.search(r"\bPLANS?\b", up) and not purpose \
                and not re.search(r"\b(DETAILS?|SECTIONS?|SCHEDULES?|NOTES?)\b", up):
            put(p, USED, "the foundation plan", caption)
            continue
        # pipe under the slab is read by the plumbing stacks (lib.plan_stacks.below_slab_title), whatever floor is named
        if "P" in own and below_slab_title(title) and re.search(r"\bPLANS?\b", up) and not purpose:
            put(p, USED, "the below-slab plumbing plan", caption)
            continue
        # a structural or plumbing floor plan, an underground one included, unless it shows only part of its floor
        if (discs | own) & {"S", "P"} and floor_plan and not purpose and K.coverage_of(title) != "partial" \
                and TF.purpose(title) != "secondary":
            put(p, USED, "the framing plan" if "S" in (own or discs) else "the plumbing plan", caption)
            continue
        document = next((said for rx, said in _DOCUMENT if re.search(rx, up)), None)
        if purpose and not (floor_plan and re.search(r"(&|\bAND\b)\s*FLOOR\s+PLAN|\bFLOOR\s+PLANS?\s*(&|\bAND\b)", up)):
            put(p, ASIDE, f"{purpose}: not a floor's plan")
            continue
        if document and not (floors and re.search(r"\bPLANS?\b", up)):
            put(p, ASIDE, document)
            continue
        if discs and not discs & _QUANTITY_TRADES:
            put(p, ASIDE, f"{_an(_TRADE.get(sorted(discs)[0], 'other-trade'))} sheet: no quantity is taken from it")
            continue
        if TF.purpose(title) == "secondary":
            later.append(put(p, NAMED, "it is a plan made for another purpose, and no floor plan of its floor is used",
                             "unused"))
            continue
        put(p, NAMED, _say_why(refused.get(k)) or f"titled {p.get('sheet_title')!r}: no step reads it", "unused")

    # ── what each trade has a used plan for ────────────────────────────────
    covers: Dict[str, set] = {t: set() for t in _QUANTITY_TRADES}
    floorless, foundation, systems = set(), set(), {}
    for e in out:
        if e["group"] != USED or not e["own"]:
            continue
        got = set(_levels([e["page"].get("sheet_title")]))
        below = e["what"] == "the below-slab plumbing plan"
        pipe_only = not got and (below or bool(R.title_levels(e["page"].get("sheet_title"))))   # an underground plan
        if not got and not pipe_only:
            got = set(partner.get(e["key"], set()))       # a plan that names no floor covers its partner's
        if "roof" in got and shows_bulkhead(e["page"]):
            got.add("bulkhead")
        num = str(e["page"].get("sheet_number") or "").strip()
        for t in e["own"]:
            if num:
                systems.setdefault(t, []).append(num)
            if e["what"] == "the foundation plan" and not got:
                foundation.add(t)
            elif got:
                covers[t] |= got
            elif not pipe_only:
                floorless.add(t)
    known = set().union(*covers.values()) | set(_levels(levels))
    numbered = [int(f) for f in known if f.isdigit()]
    if numbered:
        known |= {str(n) for n in range(min(numbered), max(numbered) + 1)}
    for t in foundation:       # a foundation plan is the lowest level's
        covers[t].add("cellar" if "cellar" in known or not known else "1")
        known.add("cellar" if "cellar" in known or not known else "1")
    missing = {t: sorted(known - have, key=_floor_order) for t, have in covers.items()
               if have and t not in floorless and known - have}

    for e in later:
        if e["floors"] and e["own"] and all(set(e["floors"]) <= covers[t] for t in e["own"]):
            e.update(group=ASIDE, what="another plan of a floor whose floor plan is used", step=None)

    # ── a second set of floor plans, numbered another way ──────────────────
    other: Dict[Tuple[str, str], List[dict]] = {}
    for e in out:
        num = str(e["page"].get("sheet_number") or "").strip()
        up = TF.readable(e["page"].get("sheet_title")).upper()
        if e["group"] == USED or not num or not e["own"] or len(e["own"]) != 1 or e["step"] == "paper" \
                or not re.search(_FLOOR_PLAN, up) or any(re.search(rx, up) for rx, _s in _PURPOSE + _DOCUMENT):
            continue
        t = next(iter(e["own"]))
        if systems.get(t) and _shape(num) not in {_shape(n) for n in systems[t]}:
            other.setdefault((t, _shape(num)), []).append(e)
    for (t, _s), found in other.items():
        if len(found) < 2:
            continue
        said = (f"A second set of floor plans ({_span([e['name'] for e in found])}) is in the files. The numbers come "
                f"from {_span(systems[t])}. Is that the right set?")
        for e in found:
            e.update(group=NAMED, what=said, step="second")

    # ── which totals each named sheet may leave short ──────────────────────
    for e in out:
        if e["step"] in (None, "paper"):
            continue
        if e["step"] == "caption":
            e["trades"] = sorted(_QUANTITY_TRADES if e["own"] is None else e["own"])
            continue
        if not can_hold_a_floor(e["page"]):
            continue
        for t in sorted(_QUANTITY_TRADES if e["own"] is None else e["own"]):
            if e["floors"]:
                short = set(e["floors"]) - covers[t]
            else:
                short = not known or t in floorless or not covers[t] or known - covers[t]
            if short:
                e["trades"].append(t)
    return out, missing


def ledger(pages: Iterable[dict], tracks: Optional[Sequence[Tuple[str, List[dict]]]] = None,
           levels: Sequence[str] = ()) -> List[Dict[str, Any]]:
    return read(pages, tracks, levels)[0]


def _an(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word
