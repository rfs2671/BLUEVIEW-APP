"""What the takeoff needs to know about a set, derived from the set itself.

    pair_plan_sheets  which mechanical plan goes with which architectural plan
    unit_tags         which apartments a floor has
    widest_door_in    the widest door the set schedules

Each answers or refuses, with the reason. NOTHING IS GUESSED: a floor whose
units cannot be read is a floor the takeoff refuses (plan_emit writes the
refusal as a record), never a floor given its neighbour's units.

Measured on the 588 Boyland set (16 files, 155 current pages), 2026-10-06:

  pairing   six plan pairs, A-100.01/M-100.00 through A-105.01/M-105.00.
            M-106.00 (BULKHEAD) has no partner - A-105.01 is "ROOF AND
            BULKHEAD", and two mechanical sheets are never paired to one
            architectural sheet (ruling). The second consultant's set numbers
            its plans A.1.1-A.1.7 and has no mechanical sheets at all.
  units     the OCCUPANCY table and the APT tags on the plan agree on every
            floor that has units; A-104.00 (mezzanine) has neither; A-105.01
            (roof) has a table whose only row is PASSIVE RECREATION - zero
            units, which is an answer.
  doors     one schedule in the whole set: A-400.00 (titled WINDOW SCHEDULE),
            an EXTERIOR DOOR SCHEDULE drawn as elevations. D1 4'-8" = 56in.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# ── pairing ────────────────────────────────────────────────────────────────

#: an NCS plan-series sheet: discipline, type digit 1 (plans), sequence, and
#: the revision suffix (.00, .01) that a reissue changes and pairing ignores
PLAN_SHEET = re.compile(r"^([A-Z])-(1\d\d)\.(\d\d)$")
#: a plan by its title, for a set that does not number its sheets that way
PLAN_TITLE = re.compile(r"\b(FLOOR\s+PLAN|MEZZANINE(\s+FLOOR)?\s+PLAN|ROOF\b.*\bPLAN|"
                        r"BULKHEAD\b.*\bPLAN)\b", re.I)


#: The role of a sheet the pairing refused: whether it can carry the
#: mechanical symbols a building total counts (operator ruling 2026-10-07).
#: Written on the refusal row by the pass, never guessed from a prefix later.
ROLE_MECHANICAL, ROLE_ARCHITECTURAL = "mechanical", "architectural"


#: A mechanical page, by its number, its discipline or its title's wording.
_MECH_WORDS = re.compile(r"\b(HVAC|MECHANICAL|VENTILATION)\b", re.I)
#: A plan of a level - as opposed to notes, schedules and details, which on
#: 588 Boyland are the only other mechanical sheets and never say PLAN.
_PLAN_WORD = re.compile(r"\bPLANS?\b", re.I)
_LEVEL_WORD = re.compile(r"\b(FLOOR|ROOF|BULKHEAD|MEZZANINE|CELLAR|BASEMENT|LEVEL|"
                         r"STOREY|STORY|PENTHOUSE)\b", re.I)


def looks_like_a_mechanical_plan(page: dict) -> bool:
    """Mechanical (number starts M, discipline ME, or HVAC / MECHANICAL /
    VENTILATION in the title) AND titled as a plan of a level (PLAN(S) with
    a level word, or with the mechanical wording itself: "HVAC PLAN").

    Measured 2026-10-10 on every current Boyland page that is mechanical by
    any of those tests: the seven plans say PLAN(S); M-001 (notes and symbol
    list), M-200 (schedules and details), M-201 and M-202 (details) never do.
    A false positive here refuses a sheet that could carry symbols, which
    blocks every building total - so the test is the plan-ness, not the
    discipline alone."""
    num = (page.get("sheet_number") or "").strip().upper()
    title = page.get("sheet_title") or ""
    disc = str(page.get("discipline") or "").strip().upper()
    mech = num.startswith("M") or disc in ("ME", "M", "MECH", "MECHANICAL") \
        or bool(_MECH_WORDS.search(title))
    return bool(mech and _PLAN_WORD.search(title)
                and (_LEVEL_WORD.search(title) or _MECH_WORDS.search(title)))


def _reads_as_a_mechanical_plan(page: dict) -> bool:
    """The ROUTING question only: is this a mechanical plan of a level the way
    plan_sheet_roles reads one - a bare level title ("MECHANICAL 1ST FLOOR")
    counts, where looks_like_a_mechanical_plan wants the word PLAN. Baily's
    mechanical plans carry no such word (M-300.00 .. M-305.00); with the
    narrower test the set took the strict number path and every A-1xx.yy
    plan was refused "no mechanical partner"."""
    if looks_like_a_mechanical_plan(page):
        return True
    from lib import plan_sheet_roles as _roles
    info = _roles.classify_sheet(page)
    return bool(info["plan"] and info["discipline"] == "M")


def _may_be_an_architects_plan(page: dict) -> bool:
    """A sheet of the A-1xx.yy numbers that can be a floor's plan: its title says so, or it prints none. A set whose floor plans are
    numbered A-0xx puts its schedules and legends on A-1xx, and those are no mechanical plan's partner."""
    from lib import plan_sheet_kind as _kind, plan_sheet_roles as _roles, plan_title_floors as _floors
    title = str(page.get("sheet_title") or "")
    if not title.strip() or PLAN_TITLE.search(title) or _roles.classify_sheet(page)["plan"]:
        return True
    return bool(_kind.floors_of(title)) and _floors.sheet_role(title) == "plan"        # (2ND FLOOR & SITE PLAN draws the floor)


#: The sheets whose stored schedules the pass reads, by number: the equipment's (server._schedules_and_notes), and where the
#: doors' and windows' usually are (server._opening_schedules takes them from any sheet that is not another trade's, and says
#: which pages those were).
EQUIPMENT_SCHEDULE_SHEET = r"^M-"
OPENING_SCHEDULE_SHEET = r"^A"


def _by_number(page: dict) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
    """How pair_plan_sheets reads one sheet of an A-1xx.yy / M-1xx.yy set:
    (role, discipline letter, sequence) in the plan series, (role, None, None)
    for a plan numbered outside it, None for a sheet it does not take."""
    num = (page.get("sheet_number") or "").strip().upper()
    m = PLAN_SHEET.match(num)
    if m and m.group(1) in ("A", "M"):
        return (ROLE_ARCHITECTURAL if m.group(1) == "A" else ROLE_MECHANICAL), m.group(1), m.group(2)
    if looks_like_a_mechanical_plan(page):
        return ROLE_MECHANICAL, None, None
    if PLAN_TITLE.search(_readable(page.get("sheet_title"))) and \
            (not num or re.match(r"^A[.\-]", num)):
        # ARCHITECTURAL or unnumbered only: FA-007 is a fire-alarm plan,
        # not an apartment plan missing its partner
        return ROLE_ARCHITECTURAL, None, None
    return None


def carries_or_places_symbols(page: dict) -> bool:
    """Whether a reading may take symbols, or their places, from this sheet: the
    reading's own tests, whichever way the set is numbered. A plan whose
    discipline cannot be read counts as one."""
    from lib import plan_only as _only, plan_openings as _openings, plan_sheet_roles as _roles
    num = str(page.get("sheet_number") or "").strip().upper()
    return (_by_number(page) is not None
            or _roles.pairing_discipline(_roles.classify_sheet(page)) is not None
            or _roles.classify_sheet(page)["discipline"] in ("A", "M")
            or any(re.match(rx, num) for rx in (EQUIPMENT_SCHEDULE_SHEET, OPENING_SCHEDULE_SHEET))
            or bool(_openings.SCHEDULE_PAGE_TITLE.search(str(page.get("sheet_title") or "")))
            or any(_only.is_family_plan(page, name) for name in _only.PLAN_ONLY))


def a_step_opens(page: dict) -> bool:
    """Whether a step of the reading beside the pairing (pair_plan_sheets) may open
    this sheet: the stacks, the plumbing, the structure, the clash list, the door
    and window schedules and the plan-only families, each by the test it chooses
    its own sheets with."""
    from lib import (plan_clash as _clash, plan_columns_by_mark as _columns, plan_only as _only, plan_openings as _openings, plan_plumbing_fixtures as _plumbing,
                     plan_stacks as _stacks, plan_structural as _structural)
    return (_stacks.takes_sheet(page) or _structural.takes_sheet(page) or _columns.takes_sheet(page) or _clash.takes_sheet(page)
            or _plumbing.sheet_kind(page) is not None or _plumbing.is_arch_plan(page)
            or bool(_openings.SCHEDULE_PAGE_TITLE.search(str(page.get("sheet_title") or "")))
            or any(_only.is_family_plan(page, name) for name in _only.PLAN_ONLY))


#: what a sheet is when its title plainly says it is no plan of anything
_NO_PLAN_ROLES = frozenset({"section", "elevation", "schedule", "detail", "notes", "diagram", "other"})


def title_says_no_plan(title) -> bool:
    """The title is printed and names something other than a plan (a schedule,
    a legend, notes, a diagram). An unread or unsure title says nothing."""
    from lib import plan_title_floors as tf
    t = str(title or "").strip()
    return bool(t) and tf.sheet_role(t) in _NO_PLAN_ROLES


def numbering_states_the_floors(pages: Sequence[dict]) -> bool:
    """Whether A-1xx.yy may be read as "floor plan, partnered with M-1xx.yy".
    A number is a habit of one office; the title says what the sheet is. It may
    not when a sheet of the A plan series is titled as something else, or a
    number pairs two sheets whose titles name different floors."""
    from lib import plan_sheet_roles as roles
    arch = [bool(PLAN_SHEET.match((p.get("sheet_number") or "").strip().upper())) for p in pages
            for i in [roles.classify_sheet(p)] if i["plan"] and i["levels"] and i["discipline"] == "A"]
    if arch and not any(arch):
        return False            # the architect's floor plans carry other numbers: no number pairs them
    by: Dict[Tuple[str, str], List[dict]] = {}
    for p in pages:
        m = PLAN_SHEET.match((p.get("sheet_number") or "").strip().upper())
        if not m or m.group(1) not in ("A", "M"):
            continue
        if m.group(1) == "A" and title_says_no_plan(p.get("sheet_title")):
            return False
        by.setdefault((m.group(1), m.group(2)), []).append(p)
    for (disc, seq), arch in by.items():
        mech = by.get(("M", seq)) if disc == "A" else None
        if not mech or len(arch) != 1 or len(mech) != 1:
            continue
        a, m = (set(roles.title_levels(x.get("sheet_title"))) for x in (arch[0], mech[0]))
        if a and m and not a & m:
            return False
    return True


def _readable(title) -> str:
    from lib.plan_title_floors import readable
    return readable(title)


def one_floor_pair(arch: Sequence[str], mech: Sequence[str]) -> bool:
    """May two sheets of one number go on as one floor's pair by their titles alone? Both name the same one floor, or one of them names
    none, or the roof with what stands on it. A sheet of several floors is first asked which floors it draws
    (plan_glyph_pass.resolve_arch_only), whoever its partner is: paired as it was, a typical floor was counted once."""
    from lib.plan_sheet_roles import _ROOFTOP
    if set(arch) | set(mech) <= _ROOFTOP:
        return True
    return max(len(arch), len(mech)) < 2 and not (arch and mech and arch != mech)


def _floors_words(levels: Sequence[str]) -> str:
    from lib.plan_set_health import floors_said
    return floors_said(levels) if levels else "no floor"


def _by_its_floors(m: dict, info: dict, why: str, seq: str) -> dict:
    """A mechanical plan with no partner of its own floor, or none yet: with its reading when it names several floors, or other floors than
    the sheet of its number, so that it is counted for the floors it names and for no other."""
    from lib import plan_sheet_roles as _roles
    if not why and one_floor_pair((), info["levels"]):
        return m
    q = _roles._with(m, m["sheet_number"], info, level=info["levels"][0] if len(info["levels"]) == 1 else None)
    return dict(q, **({"pair_number": seq, "sheet_scope_why": f"{m['sheet_number']} has no architectural partner: {why}"} if why else {}))


def pair_plan_sheets(pages: Iterable[dict]) -> dict:
    """{"pairs": [(arch, mech)], "refused": [(page, reason, role)],
    "unpaired_mech": [mech]}.

    A MECHANICAL PLAN WITH NO ARCHITECTURAL PARTNER IS NOT REFUSED
    (2026-10-07): its symbols are still located and named, at sheet scope,
    with placement refused - M-106.00 (the bulkhead) has no A-106, and it is
    the only sheet SAF-1 and DH-1 appear on. It is returned in
    `unpaired_mech` for the pass to count.

    `pages` are CURRENT pages only (a superseded sheet is the caller's to
    drop), each with "sheet_number" and "sheet_title". The key is the
    sequence number with the revision suffix dropped, IN THE PLAN SERIES
    ONLY: by number alone A-200.01 (elevations) would pair with M-200.00
    (HVAC schedules). Two current sheets of one discipline on one number is
    not a pair - both are refused as ambiguous.

    Refused: a plan-series sheet with no partner, and any page TITLED as a
    plan whose number is outside the series (the second consultant's A.1.x)
    - it has no mechanical partner it could ever be paired by number with.
    """
    from lib.plan_title_floors import without_set_count
    pages = without_set_count(pages)
    if not numbering_states_the_floors(pages):
        # FLOORS COME FROM THE TITLES: the plans are whatever the titles say
        # they are, and a mechanical plan partners the one plan of its floor.
        from lib import plan_sheet_roles as _roles
        return _roles.pair_generic(pages, ROLE_ARCHITECTURAL, ROLE_MECHANICAL, partner_by_floor=True)
    # A SET NUMBERED ANOTHER WAY (plan_sheet_roles): when no sheet of the set is
    # in the A-1xx.yy / M-1xx.yy plan series, sheets are read by number and
    # title together. So is a set that has A-1xx.yy plans and mechanical plans
    # but NO M-1xx.yy sheet at all: no A plan can ever be paired by number
    # (Baily: A-101.00..A-106.00; its mechanical plans are numbered another
    # way). A set that has an M-1xx.yy sheet keeps this function's reading,
    # unchanged - 588 Boyland's two consultants' sets among them.
    series = [(PLAN_SHEET.match((p.get("sheet_number") or "").strip().upper()) or [None, ""])[1]
              for p in pages]
    # A mechanical NOTES / SCHEDULE sheet that happens to be numbered M-1xx.yy is
    # no mechanical plan series (Baily's first MH page prints M-100.00, a notes
    # sheet): only an M-1xx.yy sheet that reads as a mechanical PLAN keeps the
    # strict pairing.
    m_plan_series = any(k == "M" and _reads_as_a_mechanical_plan(p) for k, p in zip(series, pages))
    if not any(k in ("A", "M") for k in series) or (
            not m_plan_series and any(_reads_as_a_mechanical_plan(p) for p in pages)):
        from lib import plan_sheet_roles as _roles
        return _roles.pair_generic(pages, ROLE_ARCHITECTURAL, ROLE_MECHANICAL)
    by_key: Dict[Tuple[str, str], List[dict]] = {}
    refused: List[Tuple[dict, str, str]] = []
    unpaired_mech: List[dict] = []
    role = {"A": ROLE_ARCHITECTURAL, "M": ROLE_MECHANICAL}
    for p in pages:
        num = (p.get("sheet_number") or "").strip().upper()
        read = _by_number(p)
        if read is None:
            continue
        kind, letter, seq = read
        if letter:
            by_key.setdefault((letter, seq), []).append(p)
        elif kind == ROLE_MECHANICAL:
            # A MECHANICAL PLAN THE PAIRING CANNOT READ IS REFUSED, BY NAME
            # (operator ruling 2026-10-10). Numbered outside the plan series
            # - M101, M1.01, unnumbered - it was skipped: no row and no
            # refusal, so a set numbered another way produced nothing and
            # said nothing. It is refused as MECHANICAL: it may carry symbols,
            # so no building total stands without it.
            refused.append((p, f"{num or 'unnumbered sheet'} ({p.get('sheet_title') or 'untitled'}) "
                               "looks like a mechanical plan, but its number is not in the "
                               "plan series M-1xx.yy: it cannot be paired or counted",
                            ROLE_MECHANICAL))
        else:
            refused.append((p, f"{num} is a plan with no mechanical partner by sheet number" if num else
                               f"{p.get('file_name')} p{p.get('page_number')} ({p.get('sheet_title')}) is a plan "
                               "whose sheet number could not be read, so which trade drew it is not known: it is "
                               "not taken as an architectural floor plan", ROLE_ARCHITECTURAL))
    pairs = []
    alone: List[dict] = []
    several: List[dict] = []
    from lib import plan_sheet_roles as _sr
    from lib.plan_sheet_kind import part_why
    from lib.plan_title_floors import floor_reason
    # THE SAME CLAIM CHECK AS A SET NUMBERED ANOTHER WAY: a second sheet of a floor is never read beside the floor's plan
    a_plans = [(p, i) for (disc, _seq), pp in sorted(by_key.items()) if disc == "A" for p in pp
               for i in [_sr.classify_sheet(p)] if i["levels"]]
    claimed = _sr.floor_claims(a_plans, {})
    reading = {id(p): i for p, i in a_plans}
    not_read = {id(p): claimed[k] for k, (p, _i) in enumerate(a_plans) if k in claimed}
    for seq in sorted({k[1] for k in by_key}):
        a, m = by_key.get(("A", seq), []), by_key.get(("M", seq), [])
        for disc, pp in (("A", a), ("M", m)):
            if len(pp) > 1:
                for p in pp:
                    refused.append((p, f"{len(pp)} current {disc}-{seq} sheets: "
                                       "ambiguous, not paired", role[disc]))
        if len(a) > 1:
            continue
        if len(m) > 1:         # which mechanical sheet is its partner is not known: the floor plan is still read, alone
            m = []
        part = part_why(m[0]) if m else None          # a plan of part of a floor is never the floor's
        if part:
            refused.append((m[0], f"{m[0]['sheet_number']} ({m[0].get('sheet_title')}): {part}", ROLE_MECHANICAL))
            m = []
        if a and id(a[0]) in not_read:
            refused.append((a[0], not_read[id(a[0])], ROLE_ARCHITECTURAL))
            a = []
        # a roof and bulkhead sheet whose roof has a plan of its own stands only for what its captions tell apart, and a
        # sheet of several floors that names none ("FLOOR PLANS & ELEVATIONS") is not the one floor its number would say
        info = (reading.get(id(a[0])) or _sr.classify_sheet(a[0])) if a else {}
        several_floors = bool(a) and not info["levels"] and re.search(r"\bFLOOR\s+PLANS\b", _readable(a[0].get("sheet_title")), re.I)
        not_a = bool(a and m) and not _may_be_an_architects_plan(a[0])
        # EQUAL NUMBERS ARE A HINT, THE FLOORS DECIDE: a schedule or a notes sheet is no floor's mechanical plan
        m_info = _sr.classify_sheet(m[0]) if m else {}
        if m and not m_info["plan"] and not m_info["levels"] and title_says_no_plan(m[0].get("sheet_title")):
            m, not_a = [], False
        one_floor = not (a and m) or one_floor_pair(info["levels"], m_info["levels"])
        if a and m and not not_a and not info.get("serves") and not several_floors and one_floor:
            pairs.append((a[0], m[0]))
        elif not_a:
            why = f"{a[0]['sheet_number']} carries its number and is no plan of a floor (its title is {a[0].get('sheet_title')!r})"
            refused.append((a[0], f"{why}: it is not paired with {m[0]['sheet_number']}", ROLE_ARCHITECTURAL))
            unpaired_mech.append(dict(m[0], sheet_scope_why=f"{m[0]['sheet_number']} has no architectural partner: {why}"))
        elif a:
            if m and not one_floor and not m_info["levels"]:
                refused.append((m[0], f"{m[0]['sheet_number']} ({m[0].get('sheet_title')}) names no floor, and {a[0]['sheet_number']} of its number is the plan "
                                      f"of {_floors_words(info['levels'])}: which of them it shows is not known", ROLE_MECHANICAL))
                m = []
            unpaired_mech += [_by_its_floors(p, m_info, f"{p['sheet_number']} is titled for {_floors_words(m_info['levels'])} and "
                                             f"{a[0]['sheet_number']} for {_floors_words(info['levels'])}", seq) for p in m]
            # A PARTNER ONLY PLACES MECHANICAL SYMBOLS. A floor plan without
            # one is still read for its walls, doors, windows and areas.
            why = floor_reason(a[0].get("sheet_title"))
            if info["plan"] and len(info["levels"]) == 1:
                alone.append(_sr._with(a[0], a[0]["sheet_number"], info, level=info["levels"][0]))
            elif info["plan"] and info["levels"]:          # several floors: its drawings are told apart
                several.append(dict(_sr._with(a[0], a[0]["sheet_number"], info), **({"pair_number": seq} if m else {})))
            elif several_floors:
                refused.append((a[0], f"{a[0]['sheet_number']} ({a[0].get('sheet_title')}) draws several floors on one sheet and its "
                                      "title does not say which", ROLE_ARCHITECTURAL))
            elif why:
                refused.append((a[0], f"{a[0]['sheet_number']} ({a[0].get('sheet_title')}): {why}", ROLE_ARCHITECTURAL))
            elif info["plan"] and not info["levels"]:
                refused.append((a[0], f"{a[0]['sheet_number']} ({a[0].get('sheet_title')}): its title names no floor", ROLE_ARCHITECTURAL))
            else:
                refused.append((a[0], f"{a[0]['sheet_number']} has no mechanical "
                                      f"partner M-{seq}", ROLE_ARCHITECTURAL))
        elif m:
            unpaired_mech.append(_by_its_floors(m[0], m_info, "", seq))
    out = {"pairs": pairs, "refused": refused, "unpaired_mech": unpaired_mech}
    if alone or several:
        out["arch_only"], out["multi_level"] = alone, several
    return out


# ── units ──────────────────────────────────────────────────────────────────

#: an apartment tag as these sets print it: 1A, 4D, 12B, PH1
UNIT_TAG = re.compile(r"^(?:[0-9]{1,2}[A-Z]{1,2}|PH[0-9A-Z]{1,3})$")


def _lines(words, tol=4.0):
    ws = sorted(words, key=lambda w: (w[2], w[1]))
    out, cur = [], []
    for w in ws:
        if cur and abs(w[2] - cur[-1][2]) > tol:
            out.append(sorted(cur, key=lambda w: w[1]))
            cur = []
        cur.append(w)
    if cur:
        out.append(sorted(cur, key=lambda w: w[1]))
    return out


def _table_tags(words) -> Tuple[bool, List[str]]:
    """(the sheet has an OCCUPANCY table, the APT tags it lists).

    TAGS ONLY, NEVER AREAS (ruling): the table's area is gross by its own
    header ("200 GROSS WITHIN THE DWELLING UNITS"). It equals the plan's NET
    on this set; that is the set's coincidence, not a rule.

    A ROW CAN SHARE A TEXT LINE WITH A NEIGHBOURING TABLE. On A.1.5 the APT
    4A UPPER row reads "####### ####### APT 4A UPPER ..." because the next
    table's cells sit on the same baseline, so the row is found by "APT
    <tag>" anywhere in a line, not by a line that starts with APT."""
    heads = [w for w in words if w[0].upper().startswith("OCCUPANCY")]
    tags: List[str] = []
    for h in heads:
        below = [w for w in words
                 if h[2] < w[2] < h[2] + 220 and h[1] - 220 < w[1] < h[1] + 260]
        for ln in _lines(below):
            toks = [t for t, _x, _y in ln]
            for i in range(len(toks) - 1):
                if toks[i].upper().rstrip(".") == "APT" and UNIT_TAG.match(toks[i + 1]):
                    if toks[i + 1] not in tags:
                        tags.append(toks[i + 1])
    return bool(heads), tags


def _plan_tags(words, extent, table_top) -> List[str]:
    """The APT tag bubbles on the plan: the word APT with a tag directly
    below it, inside the plan's extent and above the tables."""
    lo, hi = extent
    out: List[str] = []
    for t, x, y in words:
        if t.upper().rstrip(".") != "APT":
            continue
        if not (lo[0] <= x <= hi[0] and lo[1] <= y <= min(hi[1], table_top)):
            continue
        if any(abs(w[2] - y) < 3 and 0 < w[1] - x < 30 and UNIT_TAG.match(w[0])
               for w in words):
            continue                         # "APT 1B 320 SF." - a table row
        below = [w for w in words
                 if UNIT_TAG.match(w[0]) and abs(w[1] - x) < 20 and 0 < w[2] - y < 30]
        if below:
            tag = min(below, key=lambda w: w[2] - y)[0]
            if tag not in out:
                out.append(tag)
    return out


def unit_tags(words: Sequence[Tuple[str, float, float]], corners) -> dict:
    """{"tags", "method", "zero_units", "why"} for one architectural floor.

    The OCCUPANCY table first, the plan's APT tags second (ruling). Both
    present and different is the sheet contradicting itself: refused, never
    picked between. A table with no APT row and no tag on the plan is a
    floor with NO units - a derived answer (A-105.01, the roof). Neither a
    table nor a tag is a floor nothing can be said about: refused."""
    import numpy as np
    pts = np.asarray(corners, dtype=float).reshape(-1, 2)
    extent = (tuple(np.percentile(pts, 1, axis=0)), tuple(np.percentile(pts, 99, axis=0))) \
        if len(pts) else ((float("-inf"),) * 2, (float("inf"),) * 2)
    has_table, table = _table_tags(words)
    table_top = min([w[2] for w in words if w[0].upper().startswith("OCCUPANCY")]
                    or [float("inf")]) - 10
    plan = _plan_tags(words, extent, table_top)
    if table and plan and sorted(table) != sorted(plan):
        return {"tags": None, "method": None, "zero_units": False,
                "why": f"the occupancy table lists {sorted(table)} and the plan "
                       f"tags {sorted(plan)}: the sheet contradicts itself"}
    if table:
        return {"tags": sorted(table), "method": "occupancy_table",
                "zero_units": False, "why": None}
    if plan:
        return {"tags": sorted(plan), "method": "plan_tags",
                "zero_units": False, "why": None}
    if has_table:
        return {"tags": [], "method": "occupancy_table", "zero_units": True,
                "why": None}
    return {"tags": None, "method": None, "zero_units": False,
            "why": "no occupancy table and no unit tags on the sheet"}


# ── doors ──────────────────────────────────────────────────────────────────

FEET_INCHES = re.compile(r"""^(\d{1,2})'-(\d{1,2})(?:\s*(\d)/(\d{1,2}))?"?$""")
DOOR_MARK = re.compile(r"^D\d{1,3}$")


def _inches(text: str) -> Optional[float]:
    m = FEET_INCHES.match(text.strip())
    if not m:
        return None
    v = int(m.group(1)) * 12 + int(m.group(2))
    if m.group(3):
        v += int(m.group(3)) / int(m.group(4))
    return float(v)


def widest_door_in(directed_words: Sequence[Tuple[str, float, float, str]]) -> dict:
    """{"inches", "doors", "why"} - the widest door a door schedule shows.

    THE SCHEDULE ON THIS SET IS DRAWN, NOT TABULATED: A-400.00's EXTERIOR
    DOOR SCHEDULE is one elevation per door, under "NUMBER <D1>". A door's
    width is the horizontal feet-inch dimension in its panel; the vertical
    8'-0" beside it is its height and reads bottom-to-top. Direction is
    what separates them - the largest dimension in a panel is a height.

    No schedule, or a schedule with no readable width, is None: no doorway
    gap is closed and the layer path falls back (plan_space_layers)."""
    words = [(t, x, y, d) for t, x, y, d in directed_words]
    heads = [w for w in words if w[0].upper() == "SCHEDULE"
             and any(v[0].upper() == "DOOR" and abs(v[2] - w[2]) < 4
                     and 0 < w[1] - v[1] < 90 for v in words)]
    if not heads:
        return {"inches": None, "doors": {}, "why": "no door schedule on the sheet"}
    panels = []
    for t, x, y, d in words:
        if t.upper() != "NUMBER" or d != "ltr":
            continue
        mark = [v for v in words if DOOR_MARK.match(v[0]) and abs(v[2] - y) < 4
                and 0 < v[1] - x < 80]
        if mark:
            panels.append((min(mark, key=lambda v: v[1] - x)[0], x, y))
    if not panels:
        return {"inches": None, "doors": {},
                "why": "a door schedule with no NUMBER <Dn> panel to read"}
    panels.sort(key=lambda p: (round(p[2]), p[1]))
    doors: Dict[str, float] = {}
    for mark, x, y in panels:
        right = min([p[1] for p in panels if abs(p[2] - y) < 4 and p[1] > x]
                    or [x + 260])
        widths = [_inches(t) for t, wx, wy, d in words
                  if d == "ltr" and x - 20 <= wx < right - 10 and y < wy < y + 450
                  and _inches(t)]
        if widths:
            doors[mark] = max(widths)
    if not doors:
        return {"inches": None, "doors": {},
                "why": "door panels carry no horizontal width dimension"}
    return {"inches": max(doors.values()), "doors": doors, "why": None}


# ══════════════════════════════════════════════════════════════════════════
# A unit that continues on another sheet
# ══════════════════════════════════════════════════════════════════════════
#
# MEASURED ON 588 BOYLAND, 2026-10-07. A-103.00's four apartments are the
# LOWER halves of duplexes: each prints "1 BEDROOM APT. LOWER" inside it, and
# each holds a private stair labelled "UP 16" that lands on the mezzanine,
# where M-104.00 puts one more exhaust fan and two more PTACs in each. A count
# of 4A's fans read off A-103.00 alone said 2; the apartment has 3.
#
# TWO SIGNALS, EITHER ONE (operator ruling 2026-10-07), each read INSIDE the
# unit by the same membership map the pass places into:
#   a level word  - LOWER / UPPER / DUPLEX / ... - printed in the unit;
#   a stair label - UP / DN - printed in the unit: a stair leaving the
#                   apartment. The core stair sits outside every unit, which
#                   is what keeps floors 1-3 (every UP/DN outside a unit)
#                   from firing.
# On Boyland both signals agree: exactly 4A-4D, and nothing on floors 1-3.
# Requiring both would miss a duplex whose stair is unlabelled or whose
# level is unnamed, so either one marks the unit.

MULTI_LEVEL_WORD = re.compile(r"^(LOWER|UPPER|DUPLEX|TRIPLEX|LOFT|MEZZANINE)\.?$", re.I)
STAIR_LABEL = re.compile(r"^(UP|DN|DOWN)$", re.I)


def multi_level_units(directed_words: Iterable[Tuple[str, float, float, str]],
                      unit_at, tags: Sequence[str]) -> Dict[str, List[str]]:
    """tag -> what on the sheet says the unit continues on another sheet;
    an empty list for a unit nothing says so for. EVERY tag gets a key, so a
    row can carry an affirmative "single-sheet" - absence of the key means
    the evidence was never read, and the gate refuses on it.

    `unit_at(x, y)` is the pass's membership map (plan_takeoff.Units.at): a
    unit tag, or '' / '!<tags>' for no unit or a refused merged region -
    neither of which is a unit a word can be inside."""
    out: Dict[str, List[str]] = {str(t): [] for t in (tags or [])}
    for text, x, y, _d in directed_words or []:
        kind = ("level word" if MULTI_LEVEL_WORD.match(text) else
                "stair label" if STAIR_LABEL.match(text) else None)
        if kind is None:
            continue
        u = unit_at(x, y)
        if u in out:
            out[u].append(f"{kind} {text.upper()} at ({round(x)}, {round(y)})")
    return out



# ══════════════════════════════════════════════════════════════════════════
# A stair carries its unit to the level it reaches
# ══════════════════════════════════════════════════════════════════════════
#
# RULE (b) (operator, 2026-10-07; coded 2026-10-11): a private stair inside
# unit U carries U to the level it reaches. On 588 Boyland A-104.00 (the
# mezzanine) prints no unit tag and no occupancy table, so M-104.00's
# symbols were counted but never placed; A-103.00's four apartments each
# hold one stair labelled UP, and the same stairs sit at the same points
# on A-104.00 (A-103 -> A-104 registers at (-0.01, 0.00), 1413 anchors).
# Seeded from those four points, A-104.00's wall layer closes four regions,
# one quadrant each, and M-104.00 places 1 EF-1, 1 PTAC-1 and 1 PTAC-2 in
# each - what the sheet shows by eye.
#
# WHICH SHEET A STAIR REACHES (ruling 2026-10-11): the next plan in the
# series (UP: A-1nn -> A-1nn+1; DN: A-1nn-1), CONFIRMED against the printed
# title ordinals where both sheets print one. A title that contradicts the
# series is REFUSED, never picked between. A-104.00 is titled MEZZANINE PLAN
# - no ordinal - so on Boyland the series alone decides, unconfirmed.
#
# ONE STAIR LABEL OR NO SEEDING (ruling 2026-10-11): a unit holding two
# stair labels is not seeded; whatever it continues to stays unplaced, and
# its whole-apartment count keeps refusing.

_BELOW_GRADE = re.compile(r"\b(underground|cellar|basement|sub-?\s*cellar|below\s+grade)\b", re.I)


def title_ordinal(title: Optional[str]) -> Optional[int]:
    """The floor ordinal a sheet title prints ("FOURTH FLOOR PLAN" -> 4,
    "4TH FLOOR FRAMING PLAN" -> 4), or None ("MEZZANINE PLAN", "ROOF ...").
    A title naming two ordinals ("FIRST AND SECOND FLOOR PLANS") has none:
    it is not one level."""
    from lib.plan_title_floors import numbered_floors
    if _BELOW_GRADE.search(str(title or "")):
        return None
    found = numbered_floors(title) or []
    return found[0] if len(found) == 1 else None


def unit_stairs(directed_words: Iterable[Tuple[str, float, float, str]],
                unit_at, tags: Sequence[str]) -> Dict[str, List[Tuple[str, float, float]]]:
    """tag -> the stair labels (UP / DN / DOWN, x, y) printed inside it, by
    the same membership map multi_level_units reads."""
    out: Dict[str, List[Tuple[str, float, float]]] = {str(t): [] for t in (tags or [])}
    for text, x, y, _d in directed_words or []:
        if STAIR_LABEL.match(text):
            u = unit_at(x, y)
            if u in out:
                out[u].append((text.upper(), float(x), float(y)))
    return out


def stair_target(source: dict, label: str, plans: Sequence[dict]
                 ) -> Tuple[Optional[dict], Optional[str]]:
    """(the architectural plan a stair labelled `label` on `source` reaches,
    None) or (None, why not). `plans` are the paired architectural plans."""
    m = PLAN_SHEET.match(str(source.get("sheet_number") or "").upper())
    if not m:
        return None, f"{source.get('sheet_number')} is not in the plan series"
    step = 1 if label.upper() == "UP" else -1
    want = int(m.group(2)) + step
    hits = [p for p in plans
            if (PLAN_SHEET.match(str(p.get("sheet_number") or "").upper()) or [None] * 4)[2]
            == str(want)]
    if len(hits) != 1:
        return None, (f"no plan {m.group(1)}-{want} for the stair to reach" if not hits
                      else f"{len(hits)} plans numbered {m.group(1)}-{want}")
    target = hits[0]
    src_o, tgt_o = title_ordinal(source.get("sheet_title")), title_ordinal(target.get("sheet_title"))
    if src_o is not None and tgt_o is not None and tgt_o != src_o + step:
        return None, (f"the series puts {target.get('sheet_number')} "
                      f"{'above' if step > 0 else 'below'} {source.get('sheet_number')} "
                      f"({source.get('sheet_title')}), but it is titled "
                      f"{target.get('sheet_title')!r}: the title and the series "
                      f"disagree, so neither is picked")
    return target, None
