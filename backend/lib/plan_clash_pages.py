"""WHAT WAS COMPARED: every plan page of the set, by name, and every kind of comparison.

`page_rows` ends every plumbing, sleeve, structural and architect PLAN page as "compared" or "not compared" with the reason. It starts
from the set's own index, never from what a step produced, so a page a step dropped is still named. "Compared" is said only of a page the
check itself reports for a floor it FINISHED (`used_pages`): rows that went in prove nothing. `lines` says, for the reader, which pages and
which kinds of drawing were not compared, each once. A page counts as already named only by a line ABOUT that sheet (`sheets_named`): a
pipe tagged P-3 is not sheet P-3."""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_sheet_kind as K
from lib.plan_parts import whose_words
from lib.plan_text import SHEET_LEAD, sheet_letters

ROLES = (("P", "plumbing"), ("S", "structural"), ("A", "architect"))
ROLE_WORD = {"plumbing": "Plumbing plan", "structural": "Structural plan", "architect": "Architect's plan", "sleeve": "Sleeve drawing"}
_OTHER = {"M": "mechanical (ducts and equipment)", "MH": "mechanical (ducts and equipment)", "H": "mechanical (ducts and equipment)",
          "E": "electrical", "EL": "electrical", "EN": "energy", "SP": "sprinkler", "FP": "sprinkler", "FA": "fire alarm", "FS": "fire suppression",
          "C": "civil", "L": "landscape", "T": "low voltage", "SSP": "site safety", "SOE": "support of excavation"}
_SHEET_KIND = (("diagram", r"\b(?:RISERS?|DIAGRAM|ISOMETRIC|AXONOMETRIC)"), ("sections", r"\bSECTION"), ("elevations", r"\bELEVATION"),
               ("schedules", r"\bSCHEDULE"), ("details", r"\bDETAIL"), ("notes and legends", r"\b(?:NOTES?|LEGEND|SYMBOL|SPEC|ABBREVIATION|CRITERIA)"),
               ("cover and index sheets", r"\b(?:COVER|TITLE SHEET|INDEX|(?:DRAWING|SHEET) LIST)\b"), ("survey and zoning sheets", r"\b(?:SURVEY|ZONING|MAP)\b"),
               ("views", r"\b(?:RENDER|PERSPECTIVE)"))
_PLAN_WORD = re.compile(r"\b(?:PLANS?|LAYOUTS?)\b")
_LEVEL_WORD = re.compile(r"\b(?:FL|FLR|FLOORS?|LEVELS?|LVL|ROOF|CELLAR|BASEMENT|MEZZANINE|PENTHOUSE|BULKHEAD|ATTIC|FOUNDATION)\b")
#: a reason that still carries words of the program, not of the trade, is replaced as a whole: this list is what never reaches the reader
_PROGRAM = re.compile(r"\b(?:tracks?|tokens?|pars(?:er|ed?)|vocabulary|model|regist\w+|anchors?|offsets?|series|margins?|peaks?|page_id|footprints?|"
                      r"residuals?|polygons?|unparsed|NCS|(?-i:None)|null|FLOOR_\w+|rows? held)\b|[\[\]{}_=]|\d\.\d{2,}|\d\s?pt\b", re.I)
NO_PIPE_LAYER = "no layer of the drawing could be proven to hold its pipes"
NOT_LINED_UP = "it could not be lined up with the architect's plan with enough certainty"


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or "").strip())


def _is_plan(page: dict) -> bool:
    from lib import plan_title_floors as TF
    return K.role_of(page) == "plan" or TF.sheet_role(str(page.get("sheet_title") or "")) == "plan"


def is_program(text: Any) -> bool:
    return bool(_PROGRAM.search(str(text or "")) or re.search(r"\b0 architectural plans", str(text or "")))


def _kind_of_sheet(title: str) -> Optional[str]:
    """What a sheet that is no floor plan clearly is ("details", "schedules" ...); None when its title does not say so plainly, or also says
    PLAN and a level: such a page is named to the reader, never counted among "other sheets"."""
    t = title.upper()
    if _PLAN_WORD.search(t) and _LEVEL_WORD.search(t):
        return None
    return next((w for w, rx in _SHEET_KIND if re.search(rx, t)), None)


def plain_reason(reason: Any) -> str:
    """The reason a sheet was refused, for somebody who has never heard of a registration. Words of the program never pass (_PROGRAM)."""
    t = " ".join(str(reason or "").split()).strip(" .")
    low = t.lower()
    if not t:
        return ""
    from lib import plan_sheet_pieces as PC
    if PC.told(t):
        return PC.told(t)
    if re.search(r"no registration stored|corner counts", low):
        return "how it was laid on the architect's plan is not on record, so it could not be trusted"
    if re.search(r"majority offset|series \S+ runs|no one series offset|the (?:track|set)'s offset is|states no series offset|climb the building in another order", low):
        return "its sheet number and its title do not agree on which architect's plan it belongs to"
    near = re.search(rf"stands beside ({SHEET_LEAD}[\w.-]+)|stands between ({SHEET_LEAD}[\w.-]+) .*? and ({SHEET_LEAD}[\w.-]+)", t)
    if near and "contradicts its title" in low:
        by = " and ".join(_no(n) for n in near.groups() if n)
        return f"its title and its number do not agree on the floor beside {by}: one of these titles or numbers is wrong, so ask which"
    if re.search(r"contradicts its (?:title|number)|two numbers cross", low):
        return "its sheet number and its title, or those of a sheet beside it, do not agree on the floor"
    if whose_words(t):
        return whose_words(t)
    if re.search(r"registration|anchor|best peak|margin \d|wall check|offset \(", low):
        return NOT_LINED_UP
    if low.startswith(NO_PIPE_LAYER):                # (the layers' names are the drawing's own)
        return t
    if "arrow points at no pipe" in low:
        return "the arrow of its tag does not end at a pipe that could be read on the drawing"
    if re.search(r"\bleaders?\b", low):
        return "the line from the tag could not be followed to a pipe"
    if "no shear wall or braced frame is placed" in low:
        return "no wall or frame of the structural drawings could be placed on the same floor plan"
    if re.search(r"scale (?:of the plan )?(?:could not be|is not) read", low):
        return "its scale could not be read, so no size on it could be compared"
    if "is not titled plainly" in low or "title cannot be read" in low or "does not name a floor" in low:
        return "the floor in its title could not be read"
    m = re.search(r"\b(?:no|0) architectural plans?\b.*?\btitled(?: at level| for)? (?:the )?([A-Za-z0-9_ ]+?)(?: \(|;|$)", t)
    if m:
        lv = re.sub(r"FLOOR_(\w+)", r"floor \1", m.group(1)).strip().lower()
        rest = re.search(r";\s*(\d+ architectural plans? could not be used:.*)$", t)
        more = "; " + rest.group(1) if rest and not _PROGRAM.search(rest.group(1)) else ""
        lv = lv.replace("_", " ")
        if not lv.startswith(("floor", "the ")):
            lv = "the " + lv
        return f"no usable architect's floor plan names {lv} in its title" + more
    t = re.sub(r"^(?:the (?:sleeve|structural) sheet is not (?:read|paired with an architect plan)|the plumbing sheet's pipes are not placed on an architectural plan|"
               r"the stack has no footprint on an architectural plan|the sleeves are not placed on the plan): ", "", t)
    t = re.sub("^" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?: ", "", t)
    if _PROGRAM.search(t):
        return "it could not be read or lined up well enough to be compared"
    return t[:1].lower() + t[1:] if not re.match(SHEET_LEAD + r"[A-Z]{1,3}-?\d", t) else t


#: a refusal's subject -> how the reader knows it; {} is its label with plain sheet numbers
_SUBJECT = {"structure pair": "Structural drawing {}", "plumbing pair": "Plumbing plan {}", "pipes": "The pipes of plumbing plan {}", "stack": "Pipe {}"}


def refusal_line(n: dict) -> Optional[str]:
    """One whole plain sentence for a stored refusal whose reason carries words of the program; None when the reason reads as it is. The stored
    reason is not touched: only what the reader gets is."""
    why, what = str(n.get("reason") or n.get("why") or ""), str(n.get("what") or "")
    if what == "sleeve versions":
        return f"{n.get('label')} could not be told: {why}."
    if what == "sleeve background":
        return f"The sleeve drawing {n.get('label')}: {why}. Its holes were read."
    if what == "sleeve symbols":
        one = str(n.get("label")).startswith("1 ")
        return f"{n.get('label')} {'was' if one else 'were'} not compared: {'it is' if one else 'they are'} {why}."
    if what == "plan" and re.search(r"scale could not be read", why):
        no = re.sub(r"\b([A-Z]{1,4}-?\d+)\.00\b", r"\1", str(n.get("label") or "")).strip()
        return f"Plan {no} was not used for measuring: its scale could not be read, so no distance on it could be told." if no else None
    if what not in _SUBJECT or not (is_program(why) or why.startswith(NO_PIPE_LAYER) or "no shear wall or braced frame is placed" in why.lower()):
        return None
    label = re.sub(r"\b([A-Z]{1,4}-?\d+)\.00\b", r"\1", str(n.get("label") or "")).strip()
    if what == "pipes":
        label = re.sub(r"\s+pipes$", "", label)
    if what == "stack":
        m = re.fullmatch(r"(\S+) (.+)", label)
        label = f"{m.group(2)} on plumbing plan {m.group(1)}" if m else label
    if not label:
        return None
    if n.get("round_tags"):
        label += f" ({n['round_tags']} of them with a round tag)"
    with_ = " with the structural plans and the sleeve drawings" if what == "pipes" else ""
    return f"{_SUBJECT[what].format(label)} {'were' if what == 'pipes' else 'was'} not compared{with_}: {re.sub(r'^it could', 'the drawing could', plain_reason(why)).rstrip('.')}."


#: pipe tags said in one line before "and N more"
TAGS_SAID = 6


def pipe_lines(not_checked: Sequence[dict]) -> Tuple[List[dict], List[dict]]:
    """(one line per plumbing plan and reason for the pipes with a round tag that were not compared, the refusals left): {"what", "why", "line", "track", "level",
    "count"}. A sheet has dozens of pipes, and one cause. A line says WHICH comparison was not made: the pipes may well have been compared with the
    architect's walls and rooms, which needs no second drawing."""
    groups: Dict[Tuple, List[dict]] = {}
    rest = []
    for n in not_checked:
        sheet = _no(n.get("plumbing_sheet")) or _first_no(n.get("label"))
        if n.get("what") != "stack" or not sheet:
            rest.append(n)
            continue
        groups.setdefault((n.get("track"), sheet, plain_reason(n.get("reason") or n.get("why"))), []).append(n)
    out = []
    for (track, sheet, why), rows in groups.items():
        # the whole sheet is already refused for that very reason: one line, with the number
        whole = next((n for n in rest if n.get("what") == "pipes" and n.get("track") == track and (_no(n.get("plumbing_sheet")) or _first_no(n.get("label"))) == sheet
                      and plain_reason(n.get("reason") or n.get("why")) == why and refusal_line(n)), None)
        if whole:
            rest[rest.index(whole)] = dict(whole, round_tags=len(rows))
            continue
        tags = [re.sub(r"^\S+\s+", "", str(r.get("label") or "")).strip() if len(str(r.get("label") or "").split()) > 1 else "" for r in rows]
        blank = any(t in ("", "None", "tag unread") for t in tags)
        tags = list(dict.fromkeys(t for t in tags if t not in ("", "None", "tag unread")))
        k = len(rows)
        said = ", ".join(tags[:TAGS_SAID]) + (f" and {len(tags) - TAGS_SAID} more" if len(tags) > TAGS_SAID else "")
        said += ("; " if said else "") + ("some tags" if tags else "tag" if k == 1 else "tags") + " could not be read" if blank else ""
        why = re.sub(r"^the arrow of its tag does not end at a pipe", "the arrow of the tag does not end at a pipe", why) or "they could not be placed on the architect's plan"
        why = re.sub(r"^it could", "the drawing could", why)
        what = f"{k} pipe{'' if k == 1 else 's'} with a round tag on plumbing plan {sheet}"
        line = f"{what}{' (' + said + ')' if said else ''} {'was' if k == 1 else 'were'} not compared with the structural plans and the sleeve drawings: {why.rstrip('.')}."
        out.append({"what": what, "why": why, "line": line, "track": track, "level": None, "count": k})
    return out, rest


def _title_why(title: str) -> str:
    """Why the floor of a plan could not be told from its title, in plain words."""
    from lib import plan_title_floors as TF
    got = TF.parse(title)
    others = [str(x).lower() for x in got.get("other_levels") or []]
    if got.get("status") == "other" and others:
        return f"this check cannot place the level in its title ({_list(others)}) among the floors"
    if not _is_plan({"sheet_title": title}):
        return "its title does not say plainly that it is the plan of one floor"
    return "its title does not say plainly which floor it is"


def used_pages(result: Dict[str, Any]) -> set:
    """{(set, page id)} of the pages the check really compared: the ones the concrete check names for each floor it finished (`page_ids` of its
    coverage rows), and those of the steel check, where pipes and a wall or frame lie on one architect's plan (it finishes every such plan)."""
    out = {(c.get("track"), str(p)) for c in result.get("coverage") or [] for p in c.get("page_ids") or []}
    gated = result.get("gated") or {}
    ref = lambda r, k: str((r.get(k) or {}).get("page_id"))
    steel: Dict[Tuple, set] = defaultdict(set)
    for r in gated.get("structure") or []:
        if r.get("polygon_a") and (r.get("attrs") or {}).get("material") != "concrete" and (r.get("attrs") or {}).get("drawn_as") != "below":
            steel[(r.get("track"), ref(r, "a_sheet"))].add(ref(r, "s_sheet"))
    for r in gated.get("plumbing") or []:
        key = (r.get("track"), ref(r, "a_sheet") if r.get("a_sheet") else str(r.get("arch_page_id")))
        if key not in steel or r.get("level") == "BELOW_SLAB":
            continue
        if (r.get("record_type") == "stack" and r.get("footprint_arch")) or (r.get("record_type") == "pipe_segments" and (r.get("segments") or r.get("curves") or r.get("runs"))):
            out |= {(key[0], x) for x in {key[1], str(r.get("plumbing_page_id"))} | steel[key]}
    return {(t, p) for t, p in out if p not in ("None", "")}


def floor_groups(result: Dict[str, Any]) -> List[Tuple[Any, set]]:
    """[(set, page ids laid over each other on one floor)] of the pipe, hole and structure comparison: what a sheet was compared WITH."""
    out = [(c.get("track"), {str(p) for p in c.get("page_ids") or []}) for c in result.get("coverage") or []]
    gated = result.get("gated") or {}
    ref = lambda r, k: str((r.get(k) or {}).get("page_id"))
    used = used_pages(dict(result, coverage=[]))
    steel: Dict[Tuple, set] = defaultdict(set)
    for r in gated.get("structure") or []:
        steel[(r.get("track"), ref(r, "a_sheet"))] |= {ref(r, "a_sheet"), ref(r, "s_sheet")}
    for r in gated.get("plumbing") or []:
        steel[(r.get("track"), ref(r, "a_sheet") if r.get("a_sheet") else str(r.get("arch_page_id")))].add(str(r.get("plumbing_page_id")))
    return out + [(t, {p for p in ps if (t, p) in used}) for (t, _a), ps in steel.items() if sum((t, p) in used for p in ps) > 1]


#: what a sheet of each kind is laid over for the pipe, hole and structure comparison
_PARTNERS = {"plumbing": "the structural plans and the sleeve drawings", "structural": "the plumbing plans and the sleeve drawings",
             "sleeve": "the plumbing plans and the structural plans", "architect": "the plumbing, structural and sleeve drawings"}


def _checks(t: Any, pid: str, role: str, number: Dict[str, str], groups: Sequence[Tuple[Any, set]], lines: Sequence[dict], against: Sequence[dict]) -> dict:
    """{"checks": what this sheet was really compared with or for, "missing": what it was not}."""
    with_ = sorted({number[p] for gt, ps in groups if gt in (None, t) and pid in ps for p in ps - {pid} if number.get(p)})
    out = [f"laid over {_list(with_)}"] if with_ else []
    if role in ("structural", "architect") and any(r.get("track") in (None, t) and pid in {str(p) for p in r.get("page_ids") or []} for r in against):
        out.append("columns and concrete walls on the structural plans against the architect's plans")
    out += [str(r["text"]) for r in lines if r.get("record_type") == "clash_line" and r.get("state") == "compared" and r.get("track") in (None, t)
            and pid in (r.get("page_ids") or [])]
    return {"checks": list(dict.fromkeys(out)), **({} if with_ else {"missing": "it was not laid over " + _PARTNERS[role]})}


def _first_no(label: Any) -> str:
    m = re.match(r"\s*(" + SHEET_LEAD + r"[A-Z]{1,4}[-. ]?\d[\w.]*)", str(label or ""))
    return _no(m.group(1)) if m else ""


def sheets_named(not_checked: Sequence[dict]) -> List[Tuple[Any, str, str, str]]:
    """[(set, role, sheet number, reason)] of the refusals that are ABOUT a whole sheet. A refusal of one pipe, one wall or one hatched area is
    about that thing, however its sheet or its tag is spelled."""
    out = []
    for n in not_checked:
        what = str(n.get("what") or "")
        role = ("structural" if what == "structure pair" else "plumbing" if what in ("plumbing pair", "pipes", "plumbing sheet") else
                "architect" if what == "plan" else None)
        no = _no(n.get("plumbing_sheet")) if role == "plumbing" and n.get("plumbing_sheet") else _first_no(n.get("label"))
        if role and no:
            out.append((n.get("track"), role, no, str(n.get("reason") or n.get("why") or "")))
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
              sleeve_sheets: Sequence[dict] = (), not_checked: Sequence[dict] = (), gaps: Sequence[dict] = (),
              structure: Sequence[dict] = (), sleeves: Sequence[dict] = (), lines: Sequence[dict] = (),
              groups: Sequence[Tuple[Any, set]] = (), against: Sequence[dict] = ()) -> List[dict]:
    """[{"record_type": "clash_page", track, page_id, sheet, title, role, state, why}] for every plumbing, structural, architect and sleeve
    plan page of `pages`, and one row per page of any other kind (role "other", state "not_compared")."""
    used = {(t, str(u)) for t, u in used}
    number = {str(p.get("page_id")): _no(p.get("sheet_number")) for p in pages}
    sleeve_ids = {str((r.get("sheet") or {}).get("page_id")): r for r in sleeve_sheets if (r.get("sheet") or {}).get("page_id")}
    rows_of: Dict[str, List[dict]] = defaultdict(list)
    for r in plumbing:
        if r.get("plumbing_page_id"):
            rows_of[str(r["plumbing_page_id"])].append(r)
    told: Dict[Tuple[Any, str, str], List[str]] = defaultdict(list)          # (set, role, sheet number) -> refusals of that sheet
    for t_, role_, no_, why_ in sheets_named(not_checked):
        told[(t_, role_, no_)].append(why_)
    for n in gaps:
        if n.get("sheet") and not n.get("extra"):
            told[(n.get("track"), "architect", _no(n["sheet"]))].append(str(n.get("why") or ""))
    # the architect's plans the check stopped at, and the drawings that were laid on them: those are not compared for the same reason
    stopped = {(n.get("track"), str((n.get("a_sheet") or {}).get("page_id"))): (_no((n.get("a_sheet") or {}).get("sheet_number")), plain_reason(n.get("reason")))
               for n in not_checked if n.get("what") == "plan" and (n.get("a_sheet") or {}).get("page_id")}
    laid_on: Dict[Tuple[Any, str], List[str]] = defaultdict(list)
    for rows_, key in ((structure, lambda r: (r.get("s_sheet") or {}).get("page_id")), (plumbing, lambda r: r.get("plumbing_page_id")),
                       (sleeves, lambda r: (r.get("sheet") or {}).get("page_id"))):
        for r in rows_ if stopped else ():
            a_ = str((r.get("a_sheet") or {}).get("page_id") or r.get("arch_page_id"))
            if (r.get("track"), a_) in stopped and a_ not in laid_on[(r.get("track"), str(key(r)))]:
                laid_on[(r.get("track"), str(key(r)))].append(a_)
    lined: Dict[Tuple[Any, str], List[str]] = defaultdict(list)     # a structural plan -> the architect's plans it was lined up with
    for r in structure:
        a_, s_ = _no((r.get("a_sheet") or {}).get("sheet_number")), (r.get("track"), str((r.get("s_sheet") or {}).get("page_id")))
        if r.get("placement") == "placed" and r.get("polygon_a") and a_ and a_ not in lined[s_]:
            lined[s_].append(a_)
    out: List[dict] = []
    for p, t in _by_set(pages, page_tracks or {}, sleeve_ids):
        pid = str(p.get("page_id"))
        title = str(p.get("sheet_title") or "").strip()
        no = _no(p.get("sheet_number"))
        role = _role(p, sleeve_ids)
        row = {"record_type": "clash_page", "track": t, "page_id": pid, "sheet": no or None, "title": title or None, "role": role or "other"}
        if role is None:
            codes = K.disciplines_of(p)
            num = sheet_letters(p.get("sheet_number"))
            key = num if num in _OTHER else (codes[0] if codes else "")
            # a sheet of a trade nobody could tell, which may be a floor plan for all its title says, is named
            maybe = key not in _OTHER and (not title or _LEVEL_WORD.search(title.upper()) and not _kind_of_sheet(title))
            # "T" is telephone and data on some sets and the title sheet on others: a cover sheet is told by its title
            what = "cover" if key == "T" and _kind_of_sheet(title) == "cover and index sheets" else _OTHER.get(key, "other")
            out.append(dict(row, state="not_compared", what=what, why="this kind of drawing is not part of this check",
                            **({"maybe_plan": True} if maybe else {})))
            continue
        kind = _kind_of_sheet(title) if role != "sleeve" and title and not _is_plan(p) else None
        if kind and (t, pid) not in used and (None, pid) not in used:
            out.append(dict(row, role="other", state="not_compared", what=f"{role} {kind}", why="this check compares floor plans only"))
            continue
        if (t, pid) in used or (None, pid) in used:          # a check that names no set speaks for the page in every set
            out.append(dict(row, state="compared", why=None, **_checks(t, pid, role, number, groups, lines, against)))
            continue
        mine = [r for r in rows_of.get(pid) or [] if r.get("track") == t] or rows_of.get(pid) or []
        why = ""
        if role == "sleeve":
            why = plain_reason(sleeve_ids[pid].get("reason")) if sleeve_ids[pid].get("status") != "read" else ""
        elif any(r.get("level") == "BELOW_SLAB" for r in mine) or (role == "plumbing" and re.search(r"UNDERGROUND|UNDER ?SLAB|BELOW ?SLAB", title.upper())):
            ref = next((r.get("placement_refused") for r in mine if r.get("placement_refused")), None)
            why = ("it shows the pipes in the ground under the lowest floor" + (f", and {plain_reason(ref)}" if ref else "")
                   + ": those pipes were not compared with foundation walls, footings, grade beams or columns")
        else:
            ref = next((r.get("placement_refused") for r in mine if r.get("placement_refused")), None)
            on = next((stopped[(t, a_)] for a_ in laid_on.get((t, pid)) or []), None)
            why = plain_reason(ref) or next((plain_reason(w) for w in told.get((t, role, no)) or [] if w), "") or (stopped.get((t, pid)) or ("", ""))[1]
            if not why and on:
                why = f"it was laid on the architect's plan {on[0] or 'of that floor'}, which could not be checked: " + re.sub(r"^(?:its|the) ", "the ", on[1])
        if not why and role == "sleeve":
            on = next((stopped[(t, a_)] for a_ in laid_on.get((t, pid)) or []), None)
            if on:
                why = f"it was laid on the architect's plan {on[0] or 'of that floor'}, which could not be checked: " + re.sub(r"^(?:its|the) ", "the ", on[1])
        if not why and title:
            m = re.search(r"made for another purpose \((.+?)\)", K.other_purpose_why(None, title) or "")
            why = f"it is a plan made for another purpose ({m.group(1)})" if m else ""
        if not why:
            met = lined.get((t, pid)) or [] if role == "structural" else []
            if met:                                                # it WAS lined up: what stopped the comparison is on the other plan
                no_ = " and ".join(met)
                its = next((plain_reason(w) for a_ in met for w in told.get((t, "architect", a_)) or [] if w), "")
                why = f"it was lined up with the architect's plan {no_}, " + (f"but the two could not be compared: {its}" if its else
                                                                             "but nothing else that could be compared with it was lined up there")
            elif not title:
                why = "it has no title that could be read, so its floor is not known"
            elif not K.floors_of(title):
                why = _title_why(title)
            elif role == "architect":
                why = "no two other drawings could be laid on it, so there was nothing to compare there"
            elif role == "sleeve":
                why = "no other drawing was lined up on the same floor plan"
            elif mine and not any(r.get("footprint_arch") or r.get("segments") or r.get("curves") for r in mine):
                why = "no pipe could be read on it"
            else:
                why = "no other drawing was lined up on the same floor plan, or nothing on it could be read"
        out.append(dict(row, state="not_compared", why=why.rstrip(".")))
    return out


def _list(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


#: one sheet -> several sheets
_MANY = (("it has no title that could be read, so its floor is not known", "they have no title that could be read, so their floors are not known"),
         ("its title does not say plainly that it is the plan of one floor", "their titles do not say plainly that they are the plan of one floor"),
         ("its title does not say plainly which floor it is", "their titles do not say plainly which floor each is"),
         ("the level in its title", "the level in their titles"), ("the floor in its title", "the floor in their titles"),
         ("its sheet number and its title do not agree on which architect's plan it belongs to", "their sheet numbers and titles do not agree on which architect's plan each belongs to"),
         ("its scale", "their scale"), ("it is a plan", "each is a plan"), ("it was laid", "they were laid"), ("it could not", "they could not"),
         ("it shows", "they show"), ("how it was laid", "how they were laid"), ("so it could not be trusted", "so they could not be trusted"),
         ("laid on it,", "laid on any of them,"), ("on it could be read", "on them could be read"), ("read on it", "read on them"))


def _many(why: str) -> str:
    for one, many in _MANY:
        why = re.sub(r"(?<![a-z])" + re.escape(one), many, why)
    return why


def lines(rows: Sequence[dict], named: Iterable[Tuple[Any, str, str, str]] = ()) -> List[dict]:
    """The reader's lines for the pages that were not compared, one per role and reason. A sheet another line of the list is about (`named`,
    from sheets_named) is not said again. Then the other kinds of drawing, once."""
    out: List[dict] = []
    said = {(t, role, no) for t, role, no, _why in named}
    tracks = list(dict.fromkeys(r.get("track") for r in rows))
    for t in tracks:
        mine = [r for r in rows if r.get("track") == t]
        by: Dict[Tuple[str, str], List[str]] = {}
        compared = {r.get("sheet") for r in mine if r["state"] == "compared" and r.get("sheet")}
        for r in mine:
            if r["state"] != "not_compared" or r["role"] == "other":
                continue
            name = r.get("sheet") or f"\u201c{r.get('title') or 'a sheet with no number or title'}\u201d"
            twins = sum(1 for q in mine if q["role"] == r["role"] and q.get("sheet") == r.get("sheet"))
            if r.get("sheet") and twins == 1 and ((t, r["role"], r["sheet"]) in said or (None, r["role"], r["sheet"]) in said):
                continue
            # two pages print one number, or the title is no plain plan title: say which sheet it is
            if r.get("sheet") and r.get("title") and (r.get("sheet") in compared or twins > 1 or not _is_plan({"sheet_title": r["title"], "sheet_number": r["sheet"]})):
                name += f" (\u201c{r['title']}\u201d)"
            by.setdefault((r["role"], r["why"]), []).append(name)
        for (role, why), names in by.items():
            names = list(dict.fromkeys(names))
            w = ROLE_WORD[role] if "no title that could be read" not in why and "that it is the plan" not in why else ROLE_WORD[role].replace("plan", "drawing")
            many = len(names) > 1
            if many:
                why = _many(why)
            out.append({"what": f"{w}{'s' if many else ''} {_list(names)}", "why": why, "track": t,
                        "line": f"{w}{'s' if many else ''} {_list(names)} {'were' if many else 'was'} not compared: {why}."})
        other: Dict[str, int] = {}
        for r in mine:
            if r["role"] == "other" and r.get("what") not in (None, "other"):
                other[r["what"]] = other.get(r["what"], 0) + 1
        n_un = sum(1 for r in mine if r["role"] == "other" and r.get("what") == "other")
        if other or n_un:
            who = list(dict.fromkeys(r.get("sheet") or f"\u201c{r.get('title') or 'no number or title'}\u201d" for r in mine if r.get("maybe_plan")))
            bits = [f"{w} ({n} sheet{'s' if n != 1 else ''})" for w, n in sorted(other.items())] \
                + ([f"{n_un} other sheet{'s' if n_un != 1 else ''}" + (f", among them {_list(who)}, whose trade could not be told" if who else "")] if n_un else [])
            out.append({"what": "Other drawings in this set", "why": "are not compared", "track": t,
                        "line": f"Other drawings in this set that are not compared: {_list(bits)}."})
    return out


__all__ = ["floor_groups", "page_rows", "used_pages", "sheets_named", "lines", "plain_reason", "refusal_line"]
