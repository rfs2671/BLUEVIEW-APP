"""WHAT WAS COMPARED: every plan page of the set, by name, and every kind of comparison.

`page_rows` ends every plumbing, sleeve, structural and architect PLAN page as "compared" or "not compared" with the reason. It starts
from the set's own index, never from what a step produced, so a page a step dropped is still named. `lines` says, for the reader, which
pages and which kinds of drawing were not compared, each once."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_sheet_kind as K

ROLES = (("P", "plumbing"), ("S", "structural"), ("A", "architect"))
ROLE_WORD = {"plumbing": "Plumbing plan", "structural": "Structural plan", "architect": "Architect's plan", "sleeve": "Sleeve drawing"}
_OTHER = {"M": "mechanical (ducts and equipment)", "MH": "mechanical (ducts and equipment)", "H": "mechanical (ducts and equipment)",
          "E": "electrical", "EL": "electrical", "EN": "energy", "SP": "sprinkler", "FP": "sprinkler", "FA": "fire alarm", "FS": "fire suppression",
          "C": "civil", "L": "landscape", "T": "low voltage", "SSP": "site safety", "SOE": "support of excavation"}
_SHEET_KIND = (("diagram", r"\b(?:RISER|DIAGRAM|ISOMETRIC)"), ("sections", r"\bSECTION"), ("elevations", r"\bELEVATION"),
               ("schedules", r"\bSCHEDULE"), ("details", r"\bDETAIL"), ("notes and legends", r"\b(?:NOTES?|LEGEND|SYMBOL|SPEC)"))


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or "").strip())


def _is_plan(page: dict) -> bool:
    from lib import plan_title_floors as TF
    return K.role_of(page) == "plan" or TF.sheet_role(str(page.get("sheet_title") or "")) == "plan"


def plain_reason(reason: Any) -> str:
    """The reason a sheet was refused, for somebody who has never heard of a registration."""
    t = " ".join(str(reason or "").split()).strip(" .")
    low = t.lower()
    if not t:
        return ""
    if re.search(r"no registration stored|corner counts", low):
        return "how it was laid on the architect's plan is not on record, so it could not be trusted"
    if re.search(r"registration|anchor|best peak|margin \d|wall check|offset \(", low):
        return "it could not be lined up with the architect's plan with enough certainty"
    if re.search(r"majority offset|series \S+ runs", low):
        return "its sheet number and its title do not agree on which architect's plan it belongs to"
    if "no shear wall or braced frame is placed" in low:
        return "no wall or frame of the structural drawings could be placed on the same floor plan"
    if "is not titled plainly" in low or "title cannot be read" in low:
        return "the floor in its title could not be read"
    t = re.sub(r"^(?:the (?:sleeve|structural) sheet is not (?:read|paired with an architect plan)|the plumbing sheet's pipes are not placed on an architectural plan|"
               r"the stack has no footprint on an architectural plan|the sleeves are not placed on the plan): ", "", t)
    t = re.sub(r"^[A-Z]{1,3}-?\d+(?:\.\d+)?: ", "", t)
    return t[:1].lower() + t[1:] if not re.match(r"[A-Z]{1,3}-?\d", t) else t


def used_pages(gated: Dict[str, Sequence[dict]]) -> set:
    """{(set, page id)} of the pages whose rows really met rows of another drawing: on one architect's plan there must be things from at
    least two drawings (pipes, holes, structure), or nothing was compared there."""
    on: Dict[Tuple, Dict[str, set]] = defaultdict(lambda: defaultdict(set))
    ref = lambda r, k: str((r.get(k) or {}).get("page_id"))
    for r in gated.get("structure") or []:
        if r.get("polygon_a"):
            on[(r.get("track"), ref(r, "a_sheet"))]["s"].add(ref(r, "s_sheet"))
    for r in gated.get("plumbing") or []:
        if r.get("level") == "BELOW_SLAB":
            continue
        if (r.get("record_type") == "stack" and r.get("footprint_arch")) or (r.get("record_type") == "pipe_segments" and (r.get("segments") or r.get("curves") or r.get("runs"))):
            on[(r.get("track"), ref(r, "a_sheet") if r.get("a_sheet") else str(r.get("arch_page_id")))]["p"].add(str(r.get("plumbing_page_id")))
    for r in gated.get("sleeves") or []:
        if r.get("footprint_arch"):
            on[(r.get("track"), ref(r, "a_sheet"))]["h"].add(ref(r, "sheet"))
    out = set()
    for (t, a), by in on.items():
        if len(by) >= 2:
            out |= {(t, str(x)) for x in {a}.union(*by.values()) if x not in (None, "None", "")}
    return out


def _role(p: dict, sleeve_ids: Any) -> Optional[str]:
    return "sleeve" if str(p.get("page_id")) in sleeve_ids else next((w for code, w in ROLES if K.is_discipline(p, code)), None)


def _by_set(pages: Sequence[dict], page_tracks: Dict[str, Any], sleeve_ids: Any) -> List[Tuple[dict, Any]]:
    """[(page, set)]: each page once in its own set, and again in every set that has no plan of that trade of its own: a later set often
    brings only its architect's plans, and is compared with the first set's pipes and structure."""
    own, have, seen = [], defaultdict(set), set()
    for p in pages:
        pid = str(p.get("page_id"))
        if pid not in seen:
            seen.add(pid)
            t = page_tracks.get(pid, p.get("track"))
            own.append((p, t))
            have[t].add(_role(p, sleeve_ids))
    if len(have) < 2:
        return own
    base = own[0][1]
    return own + [(p, t) for t in have if t != base for p, t0 in own if t0 == base for r in [_role(p, sleeve_ids)]
                  if r in ("plumbing", "structural", "sleeve") and r not in have[t]]


def page_rows(*, pages: Sequence[dict], page_tracks: Optional[Dict[str, Any]], used: Iterable[Tuple[Any, str]], plumbing: Sequence[dict] = (),
              sleeve_sheets: Sequence[dict] = (), not_checked: Sequence[dict] = (), gaps: Sequence[dict] = ()) -> List[dict]:
    """[{"record_type": "clash_page", track, page_id, sheet, title, role, state, why}] for every plumbing, structural, architect and sleeve
    plan page of `pages`, and one row per page of any other kind (role "other", state "not_compared")."""
    used = {(t, str(u)) for t, u in used}
    sleeve_ids = {str((r.get("sheet") or {}).get("page_id")): r for r in sleeve_sheets if (r.get("sheet") or {}).get("page_id")}
    rows_of: Dict[str, List[dict]] = defaultdict(list)
    for r in plumbing:
        if r.get("plumbing_page_id"):
            rows_of[str(r["plumbing_page_id"])].append(r)
    told: Dict[Tuple[Any, str], List[str]] = defaultdict(list)          # (track, sheet number) -> refusals that name it
    for n in not_checked:
        names = {_no(n.get("plumbing_sheet"))} | {_no(m) for m in re.findall(r"\b[A-Z]{1,3}[-.]?\d[\d.]*\b", str(n.get("label") or ""))}
        for nm in names - {""}:
            told[(n.get("track"), nm)].append(str(n.get("reason") or n.get("why") or ""))
    for n in gaps:
        if n.get("sheet"):
            told[(n.get("track"), _no(n["sheet"]))].append(str(n.get("why") or ""))
    out: List[dict] = []
    for p, t in _by_set(pages, page_tracks or {}, sleeve_ids):
        pid = str(p.get("page_id"))
        title = str(p.get("sheet_title") or "").strip()
        no = _no(p.get("sheet_number"))
        role = _role(p, sleeve_ids)
        row = {"record_type": "clash_page", "track": t, "page_id": pid, "sheet": no or None, "title": title or None, "role": role or "other"}
        if role is None:
            codes = K.disciplines_of(p)
            num = re.match(r"([A-Z]+)", str(p.get("sheet_number") or "").upper())
            key = num.group(1) if num and num.group(1) in _OTHER else (codes[0] if codes else "")
            out.append(dict(row, state="not_compared", what=_OTHER.get(key, "other"), why="this kind of drawing is not part of this check"))
            continue
        if role != "sleeve" and title and not _is_plan(p):
            kind = next((w for w, rx in _SHEET_KIND if re.search(rx, title.upper())), "other sheets")
            out.append(dict(row, role="other", state="not_compared", what=f"{role} {kind}", why="this check compares floor plans only"))
            continue
        if (t, pid) in used or (None, pid) in used:          # a check that names no set speaks for the page in every set
            out.append(dict(row, state="compared", why=None))
            continue
        mine = [r for r in rows_of.get(pid) or [] if r.get("track") == t] or rows_of.get(pid) or []
        why = ""
        if role == "sleeve":
            why = plain_reason(sleeve_ids[pid].get("reason")) if sleeve_ids[pid].get("status") != "read" else ""
        elif any(r.get("level") == "BELOW_SLAB" for r in mine) or (role == "plumbing" and re.search(r"UNDERGROUND|UNDER ?SLAB|BELOW ?SLAB", title.upper())):
            ref = next((r.get("placement_refused") for r in mine if r.get("placement_refused")), None)
            why = ("it shows the pipes in the ground under the lowest floor" + (f", and {plain_reason(ref)}" if ref else "")
                   + ": those pipes were not compared with footings, walls or columns")
        else:
            ref = next((r.get("placement_refused") for r in mine if r.get("placement_refused")), None)
            why = plain_reason(ref) or next((plain_reason(w) for w in told.get((t, no)) or [] if w), "")
        if not why:
            why = plain_reason(K.other_purpose_why(None, title) or "") if title else ""
            why = re.sub(r"^a sheet \(.*?\) is ", "it is ", why)
        if not why:
            f = K.floors_why(title) if title else None
            if not title:
                why = "it has no title that could be read, so its floor is not known"
            elif not K.floors_of(title):
                why = "its title does not say plainly which floor it is" + (f" ({f})" if f else "")
            elif role == "architect":
                why = "no plumbing, sleeve or structural drawing could be laid on it together with another one"
            elif role == "sleeve":
                why = "no other drawing was lined up on the same floor plan"
            elif mine and not any(r.get("footprint_arch") or r.get("segments") or r.get("curves") for r in mine):
                why = "no pipe could be read on it"
            else:
                why = "nothing on it was compared: no other drawing was lined up on the same floor plan, or nothing on it could be read"
        out.append(dict(row, state="not_compared", why=why.rstrip(".")))
    return out


def _list(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def lines(rows: Sequence[dict], said: str = "") -> List[dict]:
    """The reader's lines for the pages that were not compared, one per role and reason. A page the list already names (`said`, the text
    of its other lines) is not said again. Then the other kinds of drawing, once."""
    out: List[dict] = []
    tracks = list(dict.fromkeys(r.get("track") for r in rows))
    for t in tracks:
        mine = [r for r in rows if r.get("track") == t]
        by: Dict[Tuple[str, str], List[str]] = {}
        compared = {r.get("sheet") for r in mine if r["state"] == "compared" and r.get("sheet")}
        for r in mine:
            if r["state"] != "not_compared" or r["role"] == "other":
                continue
            name = r.get("sheet") or f"\u201c{r.get('title') or 'a sheet with no number or title'}\u201d"
            if r.get("sheet") and re.search(rf"\b{re.escape(r['sheet'])}(?![\d.]*\d)", said):
                continue
            if r.get("sheet") in compared and r.get("title"):               # two pages print one number: say which of them
                name += f" (\u201c{r['title']}\u201d)"
            by.setdefault((r["role"], r["why"]), []).append(name)
        for (role, why), names in by.items():
            names = list(dict.fromkeys(names))
            w = ROLE_WORD[role] if "no title that could be read" not in why else ROLE_WORD[role].replace("plan", "drawing")
            many = len(names) > 1
            if many:
                why = re.sub(r"\bit is\b", "they are", re.sub(r"\bits title does\b", "their titles do", re.sub(r"\bit is a\b", "each is a", why)))
            out.append({"what": f"{w}{'s' if many else ''} {_list(names)}", "why": why, "track": t,
                        "line": f"{w}{'s' if many else ''} {_list(names)} {'were' if many else 'was'} not compared: {why}."})
        other: Dict[str, int] = {}
        for r in mine:
            if r["role"] == "other" and r.get("what") not in (None, "other"):
                other[r["what"]] = other.get(r["what"], 0) + 1
        n_un = sum(1 for r in mine if r["role"] == "other" and r.get("what") == "other")
        if other or n_un:
            bits = [f"{w} ({n} sheet{'s' if n != 1 else ''})" for w, n in sorted(other.items())] + ([f"{n_un} other sheet{'s' if n_un != 1 else ''}"] if n_un else [])
            out.append({"what": "Other drawings in this set", "why": "are not compared", "track": t,
                        "line": f"Other drawings in this set that are not compared: {_list(bits)}."})
    return out


__all__ = ["page_rows", "used_pages", "lines", "plain_reason"]
