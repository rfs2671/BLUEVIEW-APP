"""THE LEDGER OF SHEETS: every current page ends in exactly one of three groups.

    used    a step reads it, and the entry says for what
    aside   set aside, with the true reason (a schedule, a detail sheet, a duplicate ...)
    named   not read, or not used: whatever is left over, named with what stands in the way

A new way for a title to fail needs no new case: a page nothing claims lands in `named`. A named page could hold a
floor, so every total it could belong to says "at least" (lib.plan_takeoff_plain). Pure: rows in, entries out.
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
#: words a floor's plan is titled with
_FLOOR_WORDS = r"\b(PLANS?|FLOORS?|FLRS?|LEVELS?|ROOF|CELLAR|BASEMENT|BULKHEAD|MEZZ\w*|PENTHOUSE)\b"


def _key(p: dict) -> str:
    return str(p.get("_id") or p.get("page_id") or f"{p.get('file_id')}:{p.get('page_number')}")


def _name(p: dict) -> str:
    return str(p.get("sheet_number") or "").strip() or f"{p.get('file_name')} p{p.get('page_number')}"


def _floors(*titles: Any) -> List[str]:
    from lib import plan_takeoff_plain as pl
    got: List[str] = []
    for t in titles:
        for f in pl.floor_keys(t):
            if f != "Other" and f not in got:
                got.append(f)
    return got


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
    return not names or any(re.search(_FLOOR_WORDS, n.upper()) or _floors(n) for n in names)


def _used_by_pairing(groups: Sequence[Tuple[str, List[dict]]]) -> Tuple[Dict[str, str], Dict[str, str]]:
    """({page: what for}, {page: why refused}) from the same pairing the pass runs, one drawing track at a time."""
    from lib import plan_derive
    used: Dict[str, str] = {}
    refused: Dict[str, str] = {}
    for _track, pages in groups:
        rows = [dict(p, page_id=_key(p)) for p in pages]
        got = plan_derive.pair_plan_sheets(rows)
        for a, m in got.get("pairs") or []:
            used.setdefault(a["page_id"], "the floor plan")
            used.setdefault(m["page_id"], "the mechanical plan")
        for a in list(got.get("arch_only") or []) + list(got.get("multi_level") or []):
            used.setdefault(a["page_id"], "the floor plan")
        for m in got.get("unpaired_mech") or []:
            used.setdefault(m["page_id"], "the mechanical plan")
        for p, why, _role in got.get("refused") or []:
            refused.setdefault(p["page_id"], why)
    return used, refused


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


def ledger(pages: Iterable[dict], tracks: Optional[Sequence[Tuple[str, List[dict]]]] = None) -> List[Dict[str, Any]]:
    """One entry per page of `pages` (the project's current index rows): {"page", "key", "name", "group", "what",
    "step", "floors", "structural"}. `tracks` is what the pass reads, per drawing track (server._glyph_track_pages);
    without it the pages are one set. `step` is the kind of thing said about the sheet, None when nothing is."""
    from lib import plan_sheet_kind as K
    from lib import plan_sheet_roles as R
    from lib import plan_title_block as tb
    from lib import plan_title_floors as TF

    pages = list(pages or ())
    if tracks is None:
        tracks = [("filed", pages)]
    in_tracks = {_key(p) for _t, ps in tracks for p in ps}
    used, refused = _used_by_pairing(tracks)
    out: List[Dict[str, Any]] = []
    later: List[Dict[str, Any]] = []       # second plans of a floor: judged once every used floor is known

    def put(p, group, what, step=None):
        holds = step == "caption" or (step is not None and can_hold_a_floor(p))
        e = {"page": p, "key": _key(p), "name": _name(p), "group": group, "what": what, "step": step,
             "can_hold": holds, "floors": _floors(*_candidates(p)) if holds else [],
             "structural": "S" in K.disciplines_of(p)}
        out.append(e)
        return e

    for p in pages:
        k = _key(p)
        title = TF.readable(p.get("sheet_title"))
        read = p.get("title_read") or {}
        status = read.get("status")
        if k not in in_tracks:
            put(p, ASIDE, "replaced by a newer copy of the sheet, or set aside by an answer or its drawing set")
            continue
        # a floor a drawing's caption alone names: said of a sheet that is read
        caption = "caption" if tb.from_caption(p) and _floors(p.get("sheet_title")) else None
        if k in used:
            put(p, USED, used[k], caption)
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
        info = R.classify_sheet(p)
        floors = info["levels"] or list(K.floors_of(title))
        is_plan = bool(info["plan"] or TF.sheet_role(title) == "plan")
        floor_plan = is_plan and bool(floors)
        up = title.upper()
        purpose = next((said for rx, said in _PURPOSE if re.search(rx, up)), None)
        # a structural or plumbing floor plan, an underground one included, unless it shows only part of its floor
        if discs & {"S", "P"} and floor_plan and not purpose and K.coverage_of(title) != "partial" \
                and TF.purpose(title) != "secondary":
            put(p, USED, "the framing plan" if "S" in discs else "the plumbing plan", caption)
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

    held = {f for e in out if e["group"] == USED for f in _floors(e["page"].get("sheet_title"))}
    for e in later:
        if e["floors"] and set(e["floors"]) <= held:
            e.update(group=ASIDE, what="another plan of a floor whose floor plan is used", step=None, floors=[])
    return out


def _an(word: str) -> str:
    return ("an " if word[:1] in "aeiou" else "a ") + word
