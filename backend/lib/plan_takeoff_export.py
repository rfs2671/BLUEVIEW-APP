"""THE TAKEOFF EXPORT (T5): a per-trade Excel of what the plans count, where
every figure is one the plan gate binds, and every figure it does not is
listed with its reason.

WHERE THE FIGURES COME FROM. Nothing here counts. The candidates are read
from the same books the chat's count answers rest on (plan_search.glyph_books
for the mechanical symbols, opening_books for door and window tags,
lib.plan_areas rows for areas), with the same helpers the evidence render
uses (_floor_count, _building_count, _qty_check). Then each candidate is put
to the gate as a plain sentence - "There are 3 PTAC-1." - with
plan_search.answer_is_grounded on the very records it came from. Only a
sentence the gate binds is exported as a figure. A line the books withhold,
or the gate refuses, goes to "Not verified / refused" with its reason; a
takeoff never shows a number the chat would refuse to say.

THE TRADES (Roy, 2026-10-28): doors and windows, equipment, roof drains,
areas; walls and fixtures join as their families land. A family is a roof
drain when its name says DRAIN or its tags are all RD-n; every other
mechanical or plan-only family is equipment.

EVERY LINE CARRIES ITS SOURCE: the sheets, the file and page of each, and
the drawing set it is per. Where the project has two drawing sets, every
line is per set (each set is counted on its own) - a door or window, and
since ruling 72 (2026-10-28) a mechanical or plan-only symbol too - and its
sentence names the set, as the gate requires of a figure where the sets may
differ. (The mechanical lines were read off the totals book, which counts
each sheet's symbols from one set, the filed where it has them: the owner's
set's 9 WH-1 appeared on no line.)

Pure: no database, no network. server.get_project_takeoff_xlsx loads the
evidence, calls build(), and writes() the workbook.
"""

from __future__ import annotations

import io
import re
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from lib import plan_areas as _areas
from lib import plan_count_blocks
from lib import plan_words as _W
from lib import plan_schedule_marks as _psm
from lib import plan_search as S
from lib import plan_size_questions as _psizeq
from lib import plan_sources as _PSRC

DOORS_WINDOWS = "Doors & windows"
EQUIPMENT = "Equipment"
ROOF_DRAINS = "Roof drains"
AREAS = "Areas"
#: The sheet order of the workbook; a trade with no lines still gets its sheet
#: (an empty sheet says "none found", not "not looked for").
TRADES = (DOORS_WINDOWS, EQUIPMENT, ROOF_DRAINS, AREAS)
REFUSED_SHEET = "Not verified - refused"
CHECK_SHEET = "Please check"
SETTLED_SHEET = "Left out, settled"
#: A sheet's legend symbol count (lib.plan_legend_symbols, ruling 77): listed,
#: never a figure, until the sub-bid benchmark has measured the matcher.
LEGEND_SYMBOLS = "Legend symbols"
LEGEND_NOT_VERIFIED = ("legend symbol count: not verified until the sub-bid benchmark "
                       "(drawn symbols, sheet scope)")

BUILDING, FLOOR = "Building", "Floor"


class Line(NamedTuple):
    trade: str
    item: str                   # the schedule (family) or the area's name
    tag: str                    # "PTAC-1", "type F", "2A"
    scope: str                  # Building | Floor | Apartment | Room
    level: str                  # the floor as printed ("FIRST FLOOR PLAN"), or ""
    qty: Optional[float]        # None on a refused line
    unit: str                   # "ea" | "sq ft"
    set_label: str              # the drawing set it is per
    sheets: str                 # "A-100.00, M-100.00"
    source: str                 # "A-100.00: ARCH.pdf p4; M-100.00: MH.pdf p5"
    check: str                  # the schedule's QTY cross-check, or the area check
    sentence: str               # what the gate was asked to bind
    reason: str = ""            # why it is not verified ("" on a verified line)
    #: the figure is a floor of the true count: some tag symbols on its sheet were
    #: not read (a layerless set read by OCR, count_basis "tag_symbol_ocr")
    minimum: bool = False
    #: a room area the drawing PRINTS that nothing measured (lib.plan_areas.stated_text):
    #: how it is stated ("twice" | "plan" | "table" | "refused") and the figure, if one
    #: is stated. Never in a total and never "checked".
    stated: str = ""
    stated_sf: Optional[float] = None
    #: a refused line about things that ARE in a number (a door counted by its tag, to be looked at): said under
    #: "Counted, but check", never among what the totals leave out
    counted: bool = False
    #: a schedule that numbers every door, one line per type (lib.plan_schedule_exact.by_type): the type's sizes, how many of
    #: each, and the doors' own numbers
    size: str = ""
    sizes: str = ""
    numbers: str = ""


class Takeoff(NamedTuple):
    lines: List[Line]           # verified
    refused: List[Line]
    #: lib.plan_takeoff_trades.Result: the wall, plumbing stack and structure
    #: sheets, their totals and the wall openings list (None: not built)
    trades: Any = None
    #: the confirmed floor-to-floor (lib.plan_project_settings.for_takeoff) or None
    height: Any = None
    #: lib.plan_set_health.unread_list: the sheets the last reading could not read
    not_read: Sequence[Dict[str, Any]] = ()
    #: lib.plan_title_block.single_source_floors: ((floor, sheet), ...)
    title_only: Sequence[tuple] = ()
    #: THE wall result of a layerless set (lib.plan_wall_confirm.takeoff) or None
    walls: Any = None
    #: what a person's or the structural plans' slab gives per floor (server._deck_height_for_takeoff) or None
    deck: Any = None
    #: lib.plan_design_sheets.sheets: the set's interior design sheets, () when it has none (None: nobody looked)
    design: Any = None
    #: lib.plan_takeoff_pipes.of_tracks: the plumber's risers of each set, plans beside riser diagrams; () when no reading holds them
    pipes: Sequence[Dict[str, Any]] = ()

    def by_trade(self) -> Dict[str, List[Line]]:
        out: Dict[str, List[Line]] = {t: [] for t in TRADES}
        for ln in self.lines:
            out.setdefault(ln.trade, []).append(ln)
        return out


# ── naming ─────────────────────────────────────────────────────────────────

_ORDINAL_WORD = {n: w for w, n in S._ORDINALS.items()}


def _ordinal(n: int) -> str:
    if n in _ORDINAL_WORD:
        return _ORDINAL_WORD[n]
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _floor_subject(book: S.GlyphBook, k: str) -> str:
    """How a sentence names floor k so the gate reads it as k and only k: its
    level ("the first floor", "the roof") where that level is this floor's
    alone, else its sheet."""
    for name in sorted(book.levels.get(k) or (), key=str):
        if {kk for kk, ns in book.levels.items() if name in ns} != {k}:
            continue
        if isinstance(name, int):
            return f"the {_ordinal(name)} floor"
        if S._NAMED_LEVEL.fullmatch(str(name)):
            return f"the {name}"
    sheets = book.sheets.get(k) or []
    return f"sheet {sheets[0]}" if sheets else ""


def _trade(fam: S.GlyphFamily) -> str:
    tags = [str(t) for t in fam.tags or []]
    if re.search(r"\bDRAINS?\b", fam.name or "", re.I) or (
            tags and all(re.fullmatch(r"R\.?D-?\d*[A-Z]?", t, re.I) for t in tags)):
        return ROOF_DRAINS
    return EQUIPMENT


def _opening_noun(fam: S.GlyphFamily, n: int) -> str:
    noun = "window" if re.search(r"WINDOW", fam.name or "", re.I) else "door"
    return noun if n == 1 else noun + "s"


def _thing(fam: S.GlyphFamily, tag: str, n: int, opening: bool) -> str:
    if opening and str(tag).isdigit():              # (a number before the noun would read as a figure)
        return f"{_opening_noun(fam, n)} marked {tag}"
    if opening:
        return f"{S._type_name(tag)} {_opening_noun(fam, n)}"
    return tag


def _set_phrase(label: str, sets: int) -> str:
    return f" per {label}" if sets > 1 and label else ""


MINIMUM_CHECK = "at least this many: some tags on this floor could not be read"


OPEN_CHECK = ("at least this many: places on the drawings that may be this tag are waiting for an answer")


UNASKED_CHECK = "at least this many: places on the drawings that may be this tag are not counted, look for them on the drawing"


#: nothing waits for an answer: the outline the tags are drawn in was not learned, so nothing looked for a tag the reading missed
UNLOOKED_CHECK = "at least this many: the app could not check for tags it missed on this sheet"
#: its tags were read from a picture of the plan (lib.plan_tag_ocr), and that is why
IN_PICTURE_CHECK = "at least this many: the plan is a picture, and not all of its door and window tags could be read"
UNLOOKED_SET_CHECK = "at least this many: the app could not check for tags it missed on the plans"
#: every tag outline on the plans holds a tag, and that is one drawing agreeing with itself (lib.plan_sheet_check._opened)
ONE_DRAWING_CHECK = "at least this many: only the plans say it, the app found no second drawing that gives the number"


def _untagged_check(rows: Sequence[Dict[str, Any]], whole: bool) -> str:
    """Why a count is "at least": what holds it open, and what the elevations say of it (lib.plan_elevation_marks): where they
    contradict the plan that is said first; where they only do not settle it, it is the reason in place of "only the plans say it"."""
    px = [r["payload"] for r in rows if isinstance(r.get("payload"), dict)]
    from lib import plan_counted_on_plans as _pcp
    from lib import plan_elevation_marks as _pem
    second = next((str(p[k]) for k in [_pem.SECOND_ANY if whole else _pem.SECOND] for p in px if p.get(k)), "")
    differs = second and any(p.get(_pem.DIFFERS_ANY if whole else _pem.DIFFERS) for p in px)
    other = any(p.get("open_any" if whole else "open") and not p.get("alone_any" if whole else "alone") for p in px)
    if not other and not differs and _pcp.why_not(px, whole):      # (only a second drawing is missing, and the plans do not prove it either)
        return "at least this many: " + _pcp.why_not(px, whole)
    why = _held_open_check(px, whole) if other or not second else ""
    if second and (differs or why in ("", ONE_DRAWING_CHECK)):
        return "; ".join(x for x in ("at least this many: " + second, why if why != ONE_DRAWING_CHECK else "") if x)
    return why


def _stands(rows: Sequence[Dict[str, Any]], whole: bool) -> str:
    """Why a count is not "at least": two drawings give it (lib.plan_schedule_exact), or it stands on the plans (lib.plan_counted_on_plans)."""
    from lib import plan_counted_on_plans as _pcp
    from lib import plan_schedule_exact as _pse
    return _pcp.said(rows, whole) or _pse.said(rows, whole)


def _held_open_check(px: Sequence[Dict[str, Any]], whole: bool) -> str:
    """what is drawn with no tag the app can read, when that is all that keeps the count open"""
    doubt = next((d for p in px for d in p.get("doubt_any" if whole else "doubt") or []), None)
    if doubt:
        return "at least this many" + doubt
    if not whole and any(p.get("count_basis") == "tag_symbol_ocr" and (p.get("unlooked") or not p.get("open")) for p in px):
        return IN_PICTURE_CHECK
    if any(p.get("unlooked_any" if whole else "unlooked") for p in px) and not any(
            p.get("open_any" if whole else "open") and not p.get("unlooked_any" if whole else "unlooked") for p in px):
        return UNLOOKED_SET_CHECK if whole else UNLOOKED_CHECK
    if any(p.get("waiting_any" if whole else "waiting") for p in px):
        return UNASKED_CHECK if any(p.get("unasked_any" if whole else "unasked") for p in px) else OPEN_CHECK
    n = max((int(p.get("untagged_any" if whole else "untagged") or 0) for p in px), default=0)
    if not n and any(p.get("alone_any" if whole else "alone") for p in px):
        return ONE_DRAWING_CHECK
    if not n:
        return OPEN_CHECK
    on = list(dict.fromkeys(s for p in px for s in p.get("untagged_on") or [])) if whole else []
    return (f"at least this many: {n} {'is' if n == 1 else 'are'} drawn {'in this set' if whole else 'on this floor'} with no tag "
            f"the app can read" + (f" (sheet{'s' if len(on) != 1 else ''} {', '.join(on)})" if on else ""))


def _unlisted_check(items: Sequence[Dict[str, Any]], whole: bool) -> str:
    """why the count of a mark no schedule lists is "at least", "" when nothing on its drawings is in doubt"""
    if any(h.get("outside") for h in items):
        return "at least this many: the plan prints this mark outside a tag too"
    items = [h for h in items if h.get("open_any" if whole else "open")]
    if not items:
        return ""
    texts = sorted({str(t) for h in items for t in h.get("also_in") or []})
    if texts:
        said = ", ".join('"%s"' % t for t in texts[:3])
        return f"at least this many: {'tags that read' if len(texts) > 1 else 'a tag that reads'} {said} {'are' if len(texts) > 1 else 'is'} not in it"
    return _untagged_check([{"payload": h} for h in items], whole)


def _is_open(rows: Sequence[Dict[str, Any]], key: str) -> bool:
    return any(isinstance(r.get("payload"), dict) and r["payload"].get(key) for r in rows)


def _is_minimum(rows: Sequence[Dict[str, Any]], building: bool = False) -> bool:
    """A count that rests on tag symbols read by OCR is a minimum: an unread
    symbol is never counted, so the true number may be higher."""
    return _is_open(rows, "open_any" if building else "open") or any(
        isinstance(r.get("payload"), dict) and r["payload"].get("count_basis") == "tag_symbol_ocr" for r in rows)


def _sentence(subject: str, n: int, thing: str, set_phrase: str, minimum: bool = False) -> str:
    if minimum:
        if not subject:
            return f"There {'is' if n == 1 else 'are'} at least {n} {thing}{set_phrase}."
        return f"{subject[0].upper()}{subject[1:]} has at least {n} {thing}{set_phrase}."
    if not subject:
        return f"There {'is' if n == 1 else 'are'} {n} {thing}{set_phrase}."
    return f"{subject[0].upper()}{subject[1:]} has {n} {thing}{set_phrase}."


# ── a typical-floor sheet ─────────────────────────────────────────────────
#
# OPERATOR RULING 2026-12-17 ("count once per floor"): ONE drawing whose own
# title names several floors (Baily A-105.00, "PROPOSED 5TH, 6TH, 7TH FLOOR
# PLAN") is read once and counted for EACH floor it names. Its rows carry
# payload.typical_levels (plan_glyph_pass.mark_typical); a floor line is written
# per named floor, every line says so, and a building total is the sum over
# floors (plan_search._building_count weights the sheet by its floors).

def typical_check(levels: Sequence[str]) -> str:
    from lib.plan_sheet_roles import typical_label
    return typical_label(levels)


def _typical_of(rows: Sequence[Dict[str, Any]]) -> List[str]:
    """The floors the rows are a typical sheet's for, when every row agrees,
    else []."""
    got = [tuple(S.typical_levels(r)) for r in rows]
    return list(got[0]) if got and got[0] and all(g == got[0] for g in got) else []


def _join_check(*parts: str) -> str:
    return "; ".join(p for p in parts if p)


def _floor_word(lv: str) -> str:
    """A level in words, whatever the title calls it: "5th floor", "Cellar", "Roof", "Elevator bulkhead"."""
    s = str(lv).strip()
    return f"{_ordinal(int(s))} floor" if s.isdigit() else s.replace("_", " ").capitalize()


def _each_floor(levels: Sequence[str]) -> List[str]:
    """The floors one drawing is counted on, once each (the typical floor ruling): two or more NUMBERED floors, else none. A
    sheet of the roof and its bulkhead, or of the cellar and the first floor, shows its levels side by side or together:
    what is on it is counted once, on a line of the sheet's own."""
    got = [str(lv) for lv in levels or ()]
    return got if len(got) > 1 and all(lv.isdigit() for lv in got) else []


def _counted_once(sheet: str, levels: Sequence[str]) -> str:
    """Why such a line is "at least": "" for the roof and what stands on it, which is one place."""
    from lib.plan_sheet_roles import roof_and_bulkhead
    got = [str(lv) for lv in levels or ()]
    return "" if len(got) < 2 or _each_floor(got) or roof_and_bulkhead(got) else \
        f"{SHORT}sheet {sheet} is drawn for {_level_words(got)} and each one on it is counted once"


def _typical_subject(book: S.GlyphBook, k: str, lv: str) -> str:
    """How a sentence names typical floor `lv` of sheet k so the gate reads
    it as k: the floor, where no other sheet also names it, else the sheet."""
    if str(lv).isdigit() and {kk for kk, ns in book.levels.items() if int(lv) in ns} == {k}:
        return f"the {_floor_word(lv)}"
    sheets = book.sheets.get(k) or []
    return f"sheet {sheets[0]}" if sheets else ""


# ── sources ────────────────────────────────────────────────────────────────

def _places(r: Dict[str, Any]) -> Iterable[Tuple[str, str, Any, Optional[str]]]:
    """(sheet, file_id, page, file_name) of a glyph row: the sheet the symbol
    is on and, for a mechanical symbol, the architectural sheet it is placed
    on."""
    yield (str(r.get("sheet_number") or ""), str(r.get("file_id") or ""),
           r.get("page_number"), r.get("file_name"))
    a = (r.get("payload") or {}).get("arch") if isinstance(r.get("payload"), dict) else None
    if isinstance(a, dict) and (a.get("sheet_number") or a.get("page_id")) \
            and a.get("page_id") != r.get("page_id"):
        yield (str(a.get("sheet_number") or ""), str(a.get("file_id") or ""),
               a.get("page_number"), a.get("file_name"))


def _source(rows: Sequence[Dict[str, Any]], sources: Dict[str, dict]) -> Tuple[str, str]:
    """("A-100.00, M-100.00", "A-100.00: ARCH.pdf p4; M-100.00: MH.pdf p5")."""
    seen: Dict[Tuple[str, str], str] = {}
    for r in rows:
        for sheet, fid, page, fname in _places(r):
            name = ((sources.get(fid) or {}).get("file_name") or fname or "").strip()
            where = " ".join(x for x in (name, f"p{page}" if page is not None else "") if x)
            # A replacing page that prints no number is cited as the number it
            # was given, and says so (ruling 136): 'A-105.01 (gas-change set,
            # unnumbered) "Roof Plan"'.
            seen.setdefault((sheet, where), _PSRC.tag_sheet(sheet, sources.get(fid), page) if sheet else sheet)
    keys = sorted(seen, key=lambda k: (k[0] == "", k[0], k[1]))
    sheets = ", ".join(dict.fromkeys(seen[k] for k in keys if k[0]))
    src = "; ".join(f"{seen[k]}: {k[1]}" if k[0] and k[1] else (seen[k] or k[1]) for k in keys if k[0] or k[1])
    return sheets, src


def sheet_numbers(sheets: str) -> List[str]:
    """The bare sheet numbers of a `sheets` cell: "A-100.00, A-105.01
    (gas-change set, unnumbered) "Roof Plan"" -> ["A-100.00", "A-105.01"]. The
    tag holds a comma, so the cell is not split on ", " (the review queue's
    items name a sheet by its number)."""
    plain = _PSRC.without_tags(sheets)
    return [x.strip() for x in plain.split(",") if x.strip()]


def _row_set(r: Dict[str, Any], sources: Dict[str, dict]) -> str:
    """The drawing set a glyph row is per: its architectural sheet's."""
    p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
    a = p.get("arch") if isinstance(p.get("arch"), dict) else {}
    src = sources.get(str(a.get("file_id") or ""))
    if src and src.get("set_name"):
        return src["set_name"]
    t = a.get("drawing_track") or p.get("track")
    if a.get("drawing_track_label"):
        return a["drawing_track_label"]
    return S._FILED_LABEL if t in (None, S._FILED) else f"the {t} set"


# ── why a figure is not verified ───────────────────────────────────────────

def _refusal_text(rows: Sequence[Dict[str, Any]], opening: bool = False) -> str:
    parts = []
    for r in rows:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        why = p.get("reason") or p.get("how") or ""
        if not why and opening and p.get("refusal"):
            # a door and window sheet refusal says why, and names the sheet, in
            # `refusal` ("doors and windows not read: A-105.00 (...) names 3
            # levels (5, 6, 7) and its drawings are not separated with proof")
            parts.append(str(p["refusal"]))
            continue
        s = str(r.get("sheet_number") or (p.get("arch") or {}).get("sheet_number") or "a sheet")
        if not why and p.get("refusal"):
            # a mechanical sheet refused for showing several floors on one sheet says so in `refusal`
            # ("M-300.00 (TITLE) names 3 floors (1, 2, 3) and is not counted for each with proof: ...")
            m = re.match(r"\S+ \([^)]*\) (names \d+ floors[^:]*)", str(p["refusal"]))
            if m:
                why = m.group(1)
        parts.append(f"{s}" + (f" ({why})" if why else ""))
    return ", ".join(dict.fromkeys(parts))


def _own_why(book: S.GlyphBook, fam: S.GlyphFamily) -> Optional[str]:
    """The family's own reason, except "no located symbols" while sheets the family could be on were refused:
    then nothing was located BECAUSE those sheets were not read, and the sheets are the true reason."""
    if fam.why == S._NO_LOCATED and S._blocking_refusals(book):
        return None
    return fam.why


_NO_TAG = re.compile(r"a door symbol no tag names(?: \(at the ([^()]+?) of the sheet\))?"
                     r"(?:: its type is unknown; drawn about (.+?) wide)?")


def _no_tag_why(rows: Sequence[Dict[str, Any]], tag: str = "", tagged: int = 0) -> Optional[str]:
    """Why a mark is not counted when what is open is doors drawn with no tag, or tags with no door beside them: nothing
    failed to be read. `tagged`: the doors that do have the mark `tag`. None when something else is open too."""
    loose: Dict[str, int] = {}
    alone: Dict[str, int] = {}
    gone: Dict[str, int] = {}
    layer = ""
    for r in rows:
        why = str((r.get("payload") or {}).get("reason") or (r.get("payload") or {}).get("how") or "")
        by = loose if _NO_TAG.match(why) else alone if why.startswith("no door or window symbol beside the tag") else None
        if m := re.match(r"its door is drawn on a layer named (.+)$", why):
            by, layer = gone, m.group(1)
        if by is None or r.get("record_type") not in (None, "glyph"):
            return None
        by[str(r.get("sheet_number"))] = by.get(str(r.get("sheet_number")), 0) + 1

    def on(by):
        return ", ".join(f"{k} on {s}" for s, k in sorted(by.items())) if len(by) > 1 else f"on {next(iter(by))}"
    n, m, k, said = sum(loose.values()), sum(alone.values()), sum(gone.values()), []
    if n:
        said.append(f"{n} door{'s' if n > 1 else ''} drawn with no tag may be of this type ({on(loose)})")
    if m:
        said.append(f"{m} tag{'s' if m > 1 else ''} of this schedule {'stand' if m > 1 else 'stands'} at no door or "
                    f"window ({on(alone)})")
    if k:
        said.append(f"{k} door{'s' if k > 1 else ''} with this tag {'are' if k > 1 else 'is'} drawn on a layer named "
                    f"{layer} ({on(gone)})")
    return (f"{tag}: at least {tagged}. " if tag and tagged else "") + ", and ".join(said) if said else None


def _no_tag_sizes(wide: Dict[Tuple[str, str], Dict[Tuple[float, ...], str]]) -> List[Dict[str, Any]]:
    """The drawn sizes of the doors no tag names, a sheet at a time, in the form lib.plan_plan_tags gives its own."""
    out = []
    for (t, sheet), here in wide.items():
        got = [re.fullmatch(r'(a pair of )?(\d+)"', v) for v in here.values()]
        out.append({"track": t, "sheet": sheet, "sizes": [[2 if m.group(1) else 1, float(m.group(2)), 1] for m in got if m]})
    return out


NO_TAG_ITEM = "{noun} drawn with no tag"


def _no_tag_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> List[Dict[str, Any]]:
    """A DOOR OR WINDOW DRAWN WITH NO TAG is in no type's number: one line a sheet says how many, and, where the pass said it,
    where on the sheet, how wide they are drawn and on how many floors. So it is on the Not checked list and not only a reason
    beside every type. (Each is stored as an unread row of every schedule of its kind; one place is one door.) Returns the
    drawn sizes of the doors, in the form lib.plan_plan_tags gives its own."""
    from lib.plan_sheet_check import _names_nothing
    seen: Dict[Tuple[str, str, bool, str], Dict[Tuple[float, ...], str]] = {}
    wide: Dict[Tuple[str, str], Dict[Tuple[float, ...], str]] = {}
    floors: Dict[Tuple[str, str], int] = {}
    title: Dict[str, str] = {}
    # (a door whose tag could not be read has a line of its own: lib.plan_plan_tags._unread_tag_items)
    theirs = {(str(r.get("track") or S._FILED), str(r.get("sheet")), *at) for r in records
              if r.get("record_type") == "set_health" for at in r.get("symbols") or []}
    for r in records:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        m = _NO_TAG.match(str(p.get("reason") or "")) if r.get("record_type") == "glyph" else None
        if not m and (not _names_nothing(r) or p.get("label_at")):
            continue
        fam = str(p.get("family") or "").upper()
        noun = "window" if not m and "WINDOW" in fam and "DOOR" not in fam else "door"
        t, sheet = str(p.get("track") or S._FILED), str(r.get("sheet_number") or "")
        at = tuple(round(float(v), 1) for v in p.get("symbol_at") or p.get("symbol_bbox") or [r.get("ordinal") or 0])
        if m and (t, sheet, *at) in theirs:
            continue
        seen.setdefault((t, sheet, not m, noun), {})[at] = (m.group(1) or "") if m else ""
        floors[(t, sheet)] = len(S.typical_levels(r) or [])
        title[sheet] = str(r.get("sheet_title") or "")
        if m and m.group(2):
            wide.setdefault((t, sheet), {})[at] = m.group(2)
    for (t, sheet, unsaid, noun), here in sorted(seen.items()):
        n, by = len(here), {}
        k = floors.get((t, sheet), 0)
        each = f", on each of {k} floors ({k * n} in all)" if k > 1 else ""
        if unsaid:
            why = (f"{n} {noun}{'s are' if n != 1 else ' is'} drawn on sheet {sheet} with no tag the app can read{each}, so "
                   f"{'they are' if n != 1 else 'it is'} in no type's number. Look at {'them' if n != 1 else 'it'} on the drawing")
        else:
            for where in here.values():
                by[where] = by.get(where, 0) + 1
            said = "" if "" in by else " (" + (f"at the {next(iter(by))}" if n == 1 else
                                               ", ".join(f"{c} at the {w}" for w, c in sorted(by.items()))) + " of the sheet)"
            head = f"{n} doors have no tag and are" if n > 1 else "1 door has no tag and is"
            sizes: Dict[str, int] = {}
            for v in wide.get((t, sheet), {}).values():
                sizes[v] = sizes.get(v, 0) + 1
            drawn = "; drawn about " + (next(iter(sizes)) if n == 1 else
                                        ", ".join(f"{v} ({c})" for v, c in sorted(sizes.items()))) + " wide" if sizes else ""
            why = (f"{head} not in this count{each}: nothing at {'them' if n > 1 else 'it'} says the type"
                   f"{drawn}{said} (sheet {sheet})")
        ctx.refused.append(Line(DOORS_WINDOWS, NO_TAG_ITEM.format(noun=noun.capitalize() + "s"), "type not known", FLOOR,
                                title.get(sheet) or sheet, None, "ea", ob.labels.get(t) or S._FILED_LABEL, sheet, "", "", "", why))
    return _no_tag_sizes(wide)


def _floor_why(book: S.GlyphBook, fam: S.GlyphFamily, k: str, tag: str = "", tagged: int = 0) -> str:
    if _own_why(book, fam):
        return fam.why
    if k in (against := plan_count_blocks.against(book, fam.name)):
        return against[k]
    ref = [r for r in S._blocking_refusals(book) if S._row_floor(r) == k]
    if ref:
        return "a sheet on this floor could not be read: " + _refusal_text(ref, book.opening)
    unread = [r for r in fam.rows if S._unread(r) and S._row_floor(r) == k] if book.opening else []
    if unread:
        return _no_tag_why(unread, tag, tagged) or "a tag or symbol on this floor could not be read"
    return (S._not_once(fam, [tag])[0] if tag and tagged else "") or "nothing located"


def _building_why(book: S.GlyphBook, fam: S.GlyphFamily, tags: Sequence[str],
                  n: int) -> str:
    if _own_why(book, fam):
        return fam.why
    ref = S._blocking_refusals(book)
    if ref:
        return "sheets that could carry these symbols could not be read: " + _refusal_text(ref, book.opening)
    if not book.refusals_complete:
        return "the app could not load the list of the sheets it did not count"
    if against := plan_count_blocks.against(book, fam.name):
        return "; ".join(dict.fromkeys(against.values()))
    if book.questions and book.reading is None:
        return ("a drawing-set question is open (which plans belong to the set): "
                + ", ".join(sorted(book.questions.values())))
    unread = [r for r in fam.rows if S._unread(r)] if book.opening else []
    if unread:
        return _no_tag_why(unread, tags[0] if len(tags) == 1 else "", n) or "a tag or symbol of this schedule could not be read"
    if not n:
        q = fam.qty.get(tags[0]) if len(tags) == 1 else None
        return ("nothing located" + (f"; the schedule prints QTY {q}" if q else ""))
    twice = S._not_once(fam, tags)[0]
    st, q = S._qty_check(fam, tags, n)
    if twice:
        return twice + (f". The schedule says {q}" if q is not None else "")
    if st == "disagrees":
        return (f"{n} located against the schedule's QTY {q}: they disagree, "
                "so neither is stated")
    return "nothing located"


#: A door or window count read from tag symbols on a plan that draws no door or
#: window layers (lib.plan_openings.LAYERLESS_COUNT_CONFIRMED; operator ruling
#: 2026-12-14): the number is confirmed, where each opening is is not.
SYMBOL_COUNT_NOTE = ("count confirmed from tag symbols; placement not proven "
                     "(this PDF draws no door/window layers)")


#: A mechanical count on a plan of a set numbered outside M-1xx.yy, read by its
#: printed floor title (plan_sheet_roles.pair_generic): the tag symbols are
#: counted, where each one is has not been proven.
MECH_COUNT_NOTE = ("count confirmed from tag symbols; placement not proven "
                   "(no verified scale and registration for this sheet)")


#: A mechanical tag count the schedule's own QTY does not confirm: the plan's tag
#: labels are read by OCR, a label it misses is never counted, so the true number
#: may be higher (Baily: PTAC-7 reads 118 of the 135 printed).
MECH_MINIMUM_CHECK = "at least this many: the schedule gives no number to check this count against"
MECH_MINIMUM_SEE_PLAN = ("at least this many: the schedule only says to see the plans, so it gives no number "
                         "to check this count against")
MECH_MINIMUM_UNREADABLE = ("at least this many: the schedule prints no readable number for it, so this count "
                           "cannot be checked")


#: a mark of a schedule's letters that the schedule itself does not have
NOT_LISTED = "no schedule lists it"
MECH_MINIMUM_NOT_LISTED = f"at least this many: {NOT_LISTED}. Ask the engineer what it is"


def _mech_minimum_check(fam: S.GlyphFamily, tag: str) -> str:
    """WHY a symbol count the schedule does not confirm is still said to be a minimum: nothing was recorded
    unread on it, so the reason is the missing number to check against, never "a tag could not be read"."""
    also = left_out(fam, tag)
    if also and also != _again(fam, tag):       # a tag of it is printed and is not in the count (lib.plan_printed_count)
        return f"at least this many: {also}"
    cell = str((fam.qty or {}).get(tag) or "")
    why = (MECH_MINIMUM_NOT_LISTED if _unlisted(fam, tag) is True else MECH_MINIMUM_CHECK if S._qty_check(fam, [tag], 0)[0] != "unreadable" else
           MECH_MINIMUM_SEE_PLAN if re.search(r"\bSEE\b|\bPLANS?\b", cell, re.I) else MECH_MINIMUM_UNREADABLE)
    return _and_then(why, also)                 # (a riser diagram draws the same units again: no reason for "at least")


def _unlisted(fam: S.GlyphFamily, tag: str) -> Any:
    """True for a mark the plans print and the schedule does not list (lib.plan_printed_count); how the schedule has it, where it has it
    another way; None for any other"""
    how = {(r.get("payload") or {}).get("unlisted") for r in getattr(fam, "rows", None) or () if r.get("label") == tag}
    return how.pop() if len(how) == 1 else None


def left_out(fam: S.GlyphFamily, tag: str, of: str = "all") -> str:
    """Which printed tags of the mark are not in its number, "" for none. Where the number is the schedule's: those that nobody knows to be
    no units. Where the schedule has another, or none: every one, whatever the reason, those on plans first (lib.plan_printed_count).
    `of` "away_all": of those on sheets nothing is counted on."""
    short = (getattr(fam, "short", None) or {}).get(tag)
    return "" if not short else _and_then(short["why"], _blank(fam, tag)) if _agrees(fam, tag) else _and_then(_and_then(short[of], _blank(fam, tag)), _again(fam, tag))


def _and_then(said: str, more: str) -> str:
    return f"{said}. {_first_up(more)}" if said and more else said or more


#: on so many marks of one schedule a sentence stands once, for the schedule
ONCE_FROM = 5


def said_once(fam: S.GlyphFamily) -> List[Tuple[str, List[str]]]:
    """[(the sentence, its marks)]: what is said once for a schedule of the sheets that show the units of the plans once more, where it
    would stand on ONCE_FROM marks or more. A mark they print more often than it is counted, or that the schedule has a number for and the
    plans have none of, keeps its own line."""
    from lib.plan_printed_count import again_of
    short = getattr(fam, "short", None) or {}
    of: Dict[bool, List[str]] = {}
    for t in map(str, fam.tags):
        if t in short and short[t]["again"]:
            of.setdefault(short[t]["only"], []).append(t)
    of = {only: [t for t in ts if not _agrees(fam, t) and _own_again(fam, t) == short[t]["again"]] for only, ts in of.items()}
    parts = {only: [x for t in ts for x in short[t]["parts"] if x["again"]] for only, ts in of.items()}
    return [(again_of(ts, parts[only], only), ts) for only, ts in sorted(of.items()) if len(ts) >= ONCE_FROM]


def blank_once(fam: S.GlyphFamily) -> str:
    """the plans the app could read no tag on, where it is said once for the schedule"""
    said = [x["blank"] for t, x in (getattr(fam, "short", None) or {}).items() if x["blank"] and _has_a_line(fam, t)]
    return said[0] if len(said) >= ONCE_FROM else ""


def _has_a_line(fam: S.GlyphFamily, tag: str) -> bool:
    """whether the takeoff says anything of the mark: it is counted, printed, or the schedule has a number of it"""
    return bool(S._resolved_n(fam, [tag]) or (fam.qty or {}).get(tag) or any(not x.get("blank") for x in fam.short[tag]["parts"]))


def _blank(fam: S.GlyphFamily, tag: str) -> str:
    return "" if not _has_a_line(fam, tag) or blank_once(fam) else fam.short[tag]["blank"]


def _own_again(fam: S.GlyphFamily, tag: str) -> str:
    """what is said of one mark on the sheets that show the units of the plans once more: how often, where that is more than are counted,
    and the schedule's number, where the app found none on a plan"""
    from lib.plan_printed_count import again_more, again_times
    short = (getattr(fam, "short", None) or {}).get(tag) or {}
    if not short.get("again"):
        return ""
    if short["only"]:
        q = str((fam.qty or {}).get(tag) or "")
        return short["again"] + (f". The schedule says {int(q)}. Look for {'it' if int(q) == 1 else 'them'} on the plans" if re.fullmatch(r"\d+", q) and int(q) else "")
    have = S._resolved_n(fam, [tag])
    return again_more(tag, short["parts"], have) if again_times(short["parts"]) > have else short["again"]


def _again(fam: S.GlyphFamily, tag: str) -> str:
    """what is said of the mark itself on such sheets: nothing where it is said once for its schedule. Marks that are printed nowhere else
    have no number, and the one sentence is the reason of each (the page puts lines of one reason together)."""
    short = (getattr(fam, "short", None) or {}).get(tag) or {}
    said = _own_again(fam, tag)
    return next((s if short["only"] else "" for s, ts in said_once(fam) if tag in ts), said) if said else ""


def _agrees(fam: S.GlyphFamily, tag: str) -> bool:
    n = S._resolved_n(fam, [tag])
    return bool(n) and S._qty_check(fam, [tag], n)[0] == "agrees"


def _mech_minimum(rows: Sequence[Dict[str, Any]], fam: S.GlyphFamily, tag: str, n: int) -> bool:
    short = (getattr(fam, "short", None) or {}).get(tag)
    if n and short and short["floor"]:          # a floor's own sheet is not in the set: the schedule's number is no proof of this one
        return True
    return bool(n) and (bool(_mech_count_note(rows)) or bool(short)) and S._qty_check(fam, [tag], n)[0] != "agrees"


def short_on(fam: S.GlyphFamily, tag: str, rows: Sequence[Dict[str, Any]]) -> str:
    """which printed tags of the mark are not in the number of the floor these rows are on, "" for none: its own sheet's, those of
    another sheet of that floor, and those of a sheet whose floor nobody knows"""
    from lib import plan_floor_once as FO
    short = (getattr(fam, "short", None) or {}).get(tag)
    agrees = _agrees(fam, tag)
    if not short or agrees and not short["floor"]:
        return ""
    pages, levels = {str(r.get("page_id")) for r in rows}, {str(x) for r in rows for x in FO._row_levels(r) or ()}
    from lib.plan_printed_count import blank_of, said_of
    here = [x for x in short["parts"] if x["everywhere"] or x["page"] in pages or levels & set(x["levels"])]
    return _and_then(said_of([x for x in here if (x["open"] or not agrees) and not x["again"] and not x.get("blank")]), blank_of(here))


def _mech_count_note(rows: Sequence[Dict[str, Any]]) -> str:
    return MECH_COUNT_NOTE if rows and all(
        isinstance(r.get("payload"), dict) and r["payload"].get("generic_numbering") is True
        for r in rows) else ""


def _symbol_count_note(rows: Sequence[Dict[str, Any]]) -> str:
    return SYMBOL_COUNT_NOTE if rows and all(
        isinstance(r.get("payload"), dict) and r["payload"].get("count_confirmed") is True
        for r in rows) else ""


def _person_note(rows: Sequence[Dict[str, Any]]) -> str:
    """A count a person made from the drawing (lib.plan_spot_questions): floor
    by floor what the app read and what a person added, and who - on the line,
    never as the app's own reading."""
    from lib import plan_spot_questions as _Q
    return _Q.person_note(rows)


def _check_text(fam: S.GlyphFamily, tags: Sequence[str], n: int,
                readings: Optional[Dict[str, List[str]]] = None) -> str:
    st, q = S._qty_check(fam, tags, n)
    if st == "unreadable":
        # A QTY CELL TWO READINGS DISAGREE ON (ruling 73): the total stands,
        # unchecked - and the line says so, with what the two readings said
        # (the schedule record's contested_cells, carried by the census).
        said = [r for t in tags for r in (readings or {}).get(t) or []]
        return ("not checked: schedule QTY unreadable"
                + (f" ({' or '.join(dict.fromkeys(said))})" if said else ""))
    return {"agrees": f"schedule QTY {q} agrees",
            "no_column": "no schedule QTY"}.get(st, f"schedule QTY {q}")


def _qty_readings(records: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, List[str]]]:
    """family -> tag -> the readings of its contested QTY cell, from the
    censuses (plan_search.glyph_census qty_readings)."""
    out: Dict[str, Dict[str, List[str]]] = {}
    for c in records:
        if c.get("record_type") == S.GLYPH_CENSUS and isinstance(c.get("qty_readings"), dict):
            for t, rs in c["qty_readings"].items():
                out.setdefault(str(c.get("family")), {}).setdefault(t, [])
                out[str(c.get("family"))][t] += [str(r) for r in rs or []
                                                 if str(r) not in out[str(c.get("family"))][t]]
    return out


# ── where a mechanical symbol was placed ───────────────────────────────────

_NOT_PLACED = "refused"
_OUTSIDE = "placed-non-unit"
#: payload.units.method of a sheet counted at sheet scope
#: (plan_glyph_pass.SHEET_SCOPE_UNITS)
_SHEET_SCOPE = "sheet_scope"


def _unplaced_sheet(r: Dict[str, Any]) -> Optional[str]:
    """The architectural sheet of a row counted at sheet scope because that
    partner names no unit (plan_glyph_pass.sheet_scope, SHEET_SCOPE_UNITS:
    no unit tags read) - WH-1 on the owner's A-105.00 - else None.

    A WHOLE-SHEET COUNT BINDS AT SHEET SCOPE (operator ruling 2026-10-07,
    restated as rulings 101/102, 2026-10-28, withdrawing 72's refusal): in
    the export as in the chat, the floor line and the set's total stand, and
    the floor line says the symbols were not placed in apartments. A sheet
    with no architectural partner (SAF-1's M-106.00) and a plan-only family's
    plan are not this, and neither is one symbol a placed sheet could not
    place ("in a wall")."""
    p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
    a = p.get("arch") if isinstance(p.get("arch"), dict) else None
    u = p.get("units") if isinstance(p.get("units"), dict) else {}
    if (a and a.get("sheet_number") and u.get("method") == _SHEET_SCOPE
            and p.get("placement") == _NOT_PLACED and not u.get("tags")):
        return str(a["sheet_number"])
    return None


def _placement_note(rows: Sequence[Dict[str, Any]]) -> str:
    """Where a floor line's symbols were placed, when all of them were placed
    the same way: not in apartments (a sheet-scope count), or outside them."""
    sheets = [_unplaced_sheet(r) for r in rows]
    if rows and all(sheets):
        return (f"not placed in apartments: {', '.join(dict.fromkeys(sheets))} "
                f"has no unit tags")
    return "placed outside apartments" if _outside_apartments(rows) else ""


def _outside_apartments(rows: Sequence[Dict[str, Any]]) -> bool:
    return bool(rows) and all((r.get("payload") or {}).get("placement") == _OUTSIDE for r in rows)


# ── the books ──────────────────────────────────────────────────────────────

class _Ctx(NamedTuple):
    records: List[Dict[str, Any]]
    sources: Dict[str, dict]
    src_list: List[dict]
    out: List[Line]
    refused: List[Line]
    readings: Dict[str, Dict[str, List[str]]] = {}
    held: Optional[Dict[str, Any]] = None       # what the gate read of `records`, which no line changes (plan_search.held_records)


def _put(ctx: _Ctx, *, trade, item, tag, scope, level, n, unit, set_label, rows,
         check, sentence, why, intent="count", minimum=None, minimum_check="") -> None:
    sheets, src = _source(rows, ctx.sources)
    if minimum is None:
        minimum = bool(n) and _is_minimum(rows)
    if n and not minimum:
        check = _join_check(check, _stands(rows, scope == BUILDING))
    if minimum:
        whole = scope == BUILDING
        mc = (_untagged_check(rows, whole) if _is_open(rows, "open_any" if whole else "open")
              else MINIMUM_CHECK if _is_minimum(rows) else (minimum_check or MECH_MINIMUM_CHECK))
        from lib import plan_door_ledger as _pdl
        mc = _pdl.held_words(rows, "held_any" if whole else "held") or mc      # (the sheet's own ledger says why)
        check = f"{check}; {mc}" if check else mc
    if why is None:
        with S.held_records(ctx.records, {} if ctx.held is None else ctx.held):
            ok, bad = S.answer_is_grounded(sentence, ctx.records, intent=intent,
                                           sources=ctx.src_list)
        if ok:
            ctx.out.append(Line(trade, item, tag, scope, level, n, unit, set_label,
                                sheets, src, check, sentence, "", minimum))
            return
        why = f"the plan check did not bind {', '.join(bad) or 'this figure'}"
    ctx.refused.append(Line(trade, item, tag, scope, level, None, unit, set_label,
                            sheets, src, check, sentence if n else "", why))


def _book_lines(ctx: _Ctx, book: S.GlyphBook, *, set_label: str, sets: int,
                trade_of, per_set: bool = False, skip=None) -> None:
    """`per_set`: `book` is one drawing set's (glyph_books().tracks), and
    every line is per that set and says so, as a door or window line is.
    `skip(fam)`: a family this set gives no line for."""
    opening = book.opening
    for name, fam in sorted(book.families.items()):
        if skip is not None and skip(fam):
            continue
        refused_k = S._refused_floors(book, fam)
        trade = trade_of(fam)
        phrase = _set_phrase(set_label, sets) if (opening or per_set) else ""
        # WHERE A MECHANICAL SYMBOL WAS PLACED is said on its floor line
        # (rulings 72, 101/102): outside the apartments, or not in them.
        mech = not opening and fam.plan_only is None

        def label_of(rows):
            # A MECHANICAL SYMBOL IS PER THE SET OF THE PLAN IT IS PLACED ON:
            # rows written before EMIT_VERSION 7 carry no track, and are placed
            # against the filed set on one floor and the owner's on another.
            if opening or per_set:
                return set_label
            return "; ".join(sorted({_row_set(r, ctx.sources) for r in rows})) or set_label
        # A FLOOR NO COUNT IS READ ON: one line for the family, not one per tag.
        fam_floors = {S._row_floor(r) for r in fam.rows if S._row_floor(r)}
        for k in sorted(refused_k & (fam_floors | set(book.titles))):
            why = _floor_why(book, fam, k)
            ref_k = [r for r in book.refused if S._row_floor(r) == k]
            typ_k = _typical_of(ref_k)
            _put(ctx, trade=trade, item=name, tag="(all)", scope=FLOOR,
                 level=book.titles.get(k) or k, n=None, unit="ea", set_label=set_label,
                 rows=ref_k, check=typical_check(typ_k) if typ_k else "",
                 sentence="", why=why)
        if not fam.tags:
            # A SCHEDULE WITH NO IDENTIFIER COLUMN counts nothing - and is
            # never left out silently (plan_set_health.unreconciled).
            _put(ctx, trade=trade, item=name, tag="(all)", scope=BUILDING, level="", n=None,
                 unit="ea", set_label=set_label, rows=fam.rows, check="", sentence="",
                 why=_UNRECONCILED)
            continue
        for tag in fam.tags:
            rows_t = [r for r in fam.rows if r.get("label") == tag]
            for k in sorted({S._row_floor(r) for r in rows_t if S._row_floor(r)} - refused_k):
                on_k = [r for r in rows_t if S._row_floor(r) == k]
                n = S._floor_count(book, fam, [tag], k)
                typ = _typical_of(on_k)
                # A FLOOR WHOSE OWN TAG WAS LEFT OUT says so on its own line, and no other floor does (lib.plan_printed_count)
                not_in = short_on(fam, tag, on_k) if n and mech else ""
                least = dict(minimum=True, minimum_check=f"at least this many: {not_in}") if not_in else {}
                if typ:
                    # ONE SHEET, EACH OF ITS FLOORS: the same figure on a line per
                    # floor, each sentence about its own floor and bound by the gate
                    for lv in typ:
                        subject = _typical_subject(book, k, lv)
                        why = None if n and subject else (
                            _floor_why(book, fam, k, tag, len(on_k)) if not n else "the floor has no name a check can read")
                        _put(ctx, trade=trade, item=name, tag=S._type_name(tag) if opening else tag,
                             scope=FLOOR, level=_floor_word(lv), n=n, unit="ea",
                             set_label=label_of(on_k), rows=on_k,
                             check=_join_check(typical_check(typ), _symbol_count_note(on_k) if opening else "",
                                               _person_note(on_k)),
                             sentence=_sentence(subject, n, _thing(fam, tag, n, opening), phrase,
                                                bool(least) or _is_minimum(on_k)) if n else "", why=why, **least)
                    continue
                subject = _floor_subject(book, k)
                why = None if n and subject else (
                    _floor_why(book, fam, k, tag, len(on_k)) if not n else "the floor has no name a check can read")
                _put(ctx, trade=trade, item=name, tag=S._type_name(tag) if opening else tag,
                     scope=FLOOR, level=book.titles.get(k) or k, n=n, unit="ea",
                     set_label=label_of(on_k), rows=on_k,
                     check=_placement_note(on_k) if mech else _join_check(
                         _symbol_count_note(on_k) if opening else "", _person_note(on_k)),
                     sentence=_sentence(subject, n, _thing(fam, tag, n, opening), phrase,
                                        bool(least) or _is_minimum(on_k)) if n else "", why=why, **least)
            # A PAGE WHOSE SHEET NUMBER GIVES NO FLOOR (a page a person said to count): its tags are in the building's
            # number, so they are on a floor line too, under the floor its own title names
            nowhere: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
            for r in S._resolved(fam, [tag]) if opening else ():
                if not S._row_floor(r) and not S._question_of(r):
                    nowhere.setdefault((str(r.get("page_id")), str(r.get("sheet_number") or "")), []).append(r)
            for (_page, sheet), on in sorted(nowhere.items()):
                typ = _typical_of(on)
                from lib import plan_door_ledger as _pdl
                least = (_pdl.held_words(on, "held") or (_untagged_check(on, False) if _is_open(on, "open") else MINIMUM_CHECK)) if _is_minimum(on) else ""
                for level in [_floor_word(lv) for lv in typ] if typ else [str(on[0].get("sheet_title") or sheet)]:
                    said = _join_check(typical_check(typ) if typ else "", _symbol_count_note(on), _person_note(on), least or _stands(on, False))
                    ctx.out.append(Line(trade, name, S._type_name(tag), FLOOR, level, len(on), "ea", label_of(on), sheet,
                                        "", said, f"{len(on)} on {level}", minimum=_is_minimum(on)))
            n = S._building_count(book, fam, [tag])
            located = S._resolved_n(fam, [tag])
            also = left_out(fam, tag) if mech else ""
            if not n and not located and not fam.qty.get(tag) and not fam.why \
                    and not S._building_refused(book, fam):
                if also:
                    ctx.refused.append(_printed_too(fam, name, tag, trade, set_label, also))
                continue                # a schedule type nothing names: no line at all
            why = None if n else _building_why(book, fam, [tag], located)
            if why and also:            # (that it is printed on a riser diagram and nowhere else is the whole reason)
                why = also if fam.short[tag]["only"] and re.match("nothing located|no located symbols", why) else _and_then(why, also)
            # a mark the plans print and the schedule does not list (lib.plan_printed_count): its own row, and it says so
            unlisted = _unlisted(fam, tag)
            _put(ctx, trade=trade, item=name, tag=S._type_name(tag) if opening else tag,
                 scope=BUILDING, level="", n=n, unit="ea", set_label=label_of(rows_t),
                 rows=rows_t,
                 check="; ".join(x for x in (
                     (NOT_LISTED if unlisted is True else f"the schedule has it only as {unlisted}" if unlisted else _check_text(fam, [tag], located, ctx.readings.get(name))) if located else "",
                     _symbol_count_note(rows_t) if opening and n else "",
                     _mech_count_note(rows_t) if n else "",
                     _building_typical_note(rows_t), _person_note(rows_t)) if x),
                 sentence=_sentence("", n, _thing(fam, tag, n, opening), phrase,
                                    _is_minimum(rows_t, True) or _mech_minimum(rows_t, fam, tag, n)) if n else "",
                 why=why, minimum=(bool(n) and (_is_minimum(rows_t, True) or _mech_minimum(rows_t, fam, tag, n))),
                 minimum_check=_mech_minimum_check(fam, tag))
            if n and also and not _mech_minimum(rows_t, fam, tag, n):
                # the schedule says the same number, which stands, and more tags are printed than are in it
                ctx.refused.append(_printed_too(fam, name, tag, trade, label_of(rows_t), also))
            if n and unlisted is True:
                ctx.refused.append(Line(trade, name, tag, BUILDING, "", None, "ea", label_of(rows_t), "", "", "", "", (
                    f"{tag}: {n} counted, but no schedule lists it. Ask the engineer what it is"), counted=True))
        for said, ts in said_once(fam) if mech else ():
            if not fam.short[ts[0]]["only"]:
                ctx.refused.append(Line(trade, name, "(all)", BUILDING, "", None, "ea", set_label, "", "", "", "", _first_up(said), counted=True))
        if mech and blank_once(fam):
            ctx.refused.append(Line(trade, name, "(all)", BUILDING, "", None, "ea", set_label, "", "", "", "", _first_up(blank_once(fam)), counted=True))
        for tag in sorted(getattr(fam, "short", None) or {}) if mech else ():
            if tag not in fam.tags:             # printed, listed in no schedule, and nowhere counted
                ctx.refused.append(_printed_too(fam, name, tag, trade, set_label, left_out(fam, tag)))


def _first_up(s: str) -> str:
    return s[:1].upper() + s[1:]


def _printed_too(fam: S.GlyphFamily, item: str, tag: str, trade: str, set_label: str, also: str) -> Line:
    """one short line that names the printed tags of a mark that are not counted, where no number of it says so; `counted`: whether the
    others of it are in a number"""
    here = bool(S._resolved_n(fam, [tag]))
    return Line(trade, item, tag, BUILDING, "", None, "ea", set_label, "", "", "", "",
                f"{f'{tag}: ' if here else ''}{also}{'' if tag in fam.tags else '. ' + _first_up(NOT_LISTED)}", counted=here)


def _building_typical_note(rows: Sequence[Dict[str, Any]]) -> str:
    """What a building line says when part of it is a typical-floor sheet:
    which sheet, and the floors it stands for."""
    seen: Dict[str, List[str]] = {}
    for r in rows:
        lv = S.typical_levels(r)
        if lv:
            seen.setdefault(str(r.get("sheet_number") or ""), lv)
    return "; ".join(f"{s}: {typical_check(lv)}" if s else typical_check(lv) for s, lv in seen.items())


def _not_read_by(records: Sequence[Dict[str, Any]], fam: S.GlyphFamily, t: Any,
                 books: S.GlyphBooks) -> bool:
    """A family this set's pass located nothing of because it does not read
    the sheets the other sets located it on (SAF-1 on M-106.00, the bulkhead,
    read by the filed set alone): no line for it in this set - the same test
    as plan_search._unread_by_other_tracks. A set that reads the sheet and
    locates none still gets its line, refused."""
    if fam.rows:
        return False
    cs = [c for c in records if c.get("record_type") == S.GLYPH_CENSUS
          and c.get("kind") == "family" and c.get("family") == fam.name and c.get("track") == t]
    if len(cs) != 1 or cs[0].get("count") != 0 or not isinstance(cs[0].get("reads"), dict):
        return False
    reads = cs[0]["reads"]
    pages, sheets = set(reads.get("pages") or ()), set(reads.get("sheets") or ())
    elsewhere = [r for o, b in books.tracks.items() if o != t
                 for r in (b.families[fam.name].rows if fam.name in b.families else [])]
    return bool(elsewhere) and not any(
        str(r.get("page_id")) in pages or not r.get("sheet_number")
        or str(r.get("sheet_number")) in sheets for r in elsewhere)


_UNRECONCILED = "the schedule has no identifier column: its items cannot be counted"


_TAG_COUNT_REFUSED = "tag_count_refused"
_TAG_NOT_PROVEN = "schedule_tag_not_proven"


def _unread_schedule_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]]) -> None:
    """The pass's own reading of a door and window schedule could not be read
    (server._glyph_evidence): one refused Doors & windows line, never silence."""
    for h in records:
        if h.get("record_type") == "set_health" and h.get("kind") == "opening_schedules_unread":
            ctx.refused.append(Line(DOORS_WINDOWS, "Door and window schedules", "(all)", BUILDING,
                                    "", None, "ea", S._FILED_LABEL, "", "", "", "",
                                    str(h.get("detail") or "")))
            return


def _ambiguous_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """A tag two door or window schedules both list is counted in neither
    (plan_openings.families, set health tag_in_two_schedules): one refused line
    per schedule that lists it, with the pass's reason, never an absence."""
    said = {(k, str(h.get("subject"))): str(h.get("detail") or "") for h in records
            if h.get("record_type") == "set_health" and h.get("kind") == "tag_in_two_schedules"
            for k in (str(h.get("family") or ""), "")}
    # (the marks of such a schedule are said one by one: it is no schedule without item numbers)
    each = {k for k, _t in said if k} | {str(c.get("family")) for c in records if c.get("ambiguous")}
    ctx.refused[:] = [ln for ln in ctx.refused if not (ln.trade == DOORS_WINDOWS and ln.item in each and ln.tag == "(all)"
                                                       and str(ln.reason) == _UNRECONCILED)]
    # its doors told by the drawing are counted: those that were not are their own line there
    told = {(str(h.get("family")), S._type_name(str(h.get("subject")))) for h in records
            if h.get("kind") == "tags_counted_from_plans" and h.get("class") == "number" and h.get("count")}
    for c in records:
        if c.get("record_type") != S.GLYPH_CENSUS or c.get("scope") != S.OPENING \
                or c.get("kind") != "family":
            continue
        label = ob.labels.get(c.get("track")) or S._FILED_LABEL
        for tag in c.get("ambiguous") or []:
            shown = S._type_name(str(tag))
            if (str(c.get("family")), shown) in told or any(
                    ln.item == c.get("family") and ln.tag == shown and ln.scope == BUILDING
                    and ln.set_label == label for ln in ctx.refused + ctx.out):
                continue
            ctx.refused.append(Line(
                DOORS_WINDOWS, str(c.get("family")), shown, BUILDING, "", None, "ea", label, "", "", "",
                "", said.get((str(c.get("family")), str(tag))) or said.get(("", str(tag)))
                or f"{tag} is listed by more than one door/window schedule; "
                                          "it is counted in none"))


#: the line a schedule's grilles and louvers are counted on: they are not windows
GRILLES = "Grilles and louvers"


def _set_label_of(h: Dict[str, Any], labels: Optional[Dict[Optional[str], str]]) -> Optional[str]:
    """The drawing set a finding is about, as the lines name it; None where nobody says which sets there are (`labels`), or the
    finding does not say its own."""
    t = h.get("track")
    return None if labels is None or not t else labels.get(t) or S._track_label(t, [])


def _of_its_set(ln: Line, h: Dict[str, Any], labels: Optional[Dict[Optional[str], str]]) -> bool:
    """A line of one drawing set never carries another set's facts."""
    label = _set_label_of(h, labels)
    return label is None or ln.set_label == label


def _said_for(h: Dict[str, Any], labels: Optional[Dict[Optional[str], str]]) -> str:
    """The finding's words; where there are several sets and it does not say which one it is from, that is said."""
    unknown = labels is not None and len(set(labels.values())) > 1 and not h.get("track")
    return str(h.get("detail")) + (". The drawing set this was read on is not known" if unknown else "")


def _size_notes(ctx: _Ctx, records: Sequence[Dict[str, Any]], labels: Optional[Dict[Optional[str], str]] = None) -> None:
    """EVERY LINE OF A MARK SAYS ITS UNIT: the scheduled size, or that it is not read and where to look; a type that
    is not understood; and a mark the schedule types as a grille or louver goes on its own line. `labels`: {track: how
    the lines name its set}, so each line has its own set's notes."""
    health = [h for h in records if h.get("record_type") == "set_health"]
    said: Dict[tuple, List[Dict[str, Any]]] = {}
    grilles: Dict[tuple, List[Dict[str, Any]]] = {}
    pictured: Dict[str, List[Dict[str, Any]]] = {}
    for h in health:
        if h.get("kind") in ("schedule_read_from_picture", "schedule_picture_lists_more"):
            pictured.setdefault(str(h.get("family")), []).append(h)
    for h in health:
        if h.get("kind") in (
                "schedule_unit_size", "schedule_size_not_read", "schedule_unit_type", "schedule_plan_width_disagrees",
                "schedule_picture_reads", "schedule_two_rows"):
            key = (str(h.get("family")), S._type_name(str(h.get("subject"))))
            if h["kind"] == "schedule_unit_type" and str(h.get("detail")).startswith("grille"):
                grilles.setdefault(key, []).append(h)
            else:
                said.setdefault(key, []).append(h)
    twice = [h for h in health if h.get("kind") == "schedule_two_widths"]
    for h in twice:
        said.setdefault((str(h.get("family")), S._type_name(str(h.get("subject")))), []).append(h)
    for lines in (ctx.out, ctx.refused):
        for i, ln in enumerate(lines):
            def mine(got: Sequence[Dict[str, Any]]) -> List[str]:
                return [_said_for(h, labels) for h in got if _of_its_set(ln, h, labels)]
            key = (ln.item, ln.tag)
            picture, own = mine(pictured.get(ln.item) or []), mine(said.get(key) or [])
            check = ln.check
            if picture:             # the picture's QTY is shown below: "there is none" would be untrue
                check = "; ".join(x for x in check.split("; ") if x != "no schedule QTY")
            if ln.item == "Door tags by width":       # a tag of the SIZE row's width may be that type's door
                picture = picture + mine([h for h in twice if ln.tag.startswith(f'{float(h.get("width_in") or 0):g}" doors')])
            if own or picture:
                ln = ln._replace(check="; ".join(([check] if check else []) + own + picture))
            if mine(grilles.get(key) or []):
                ln = ln._replace(item=GRILLES)
            lines[i] = ln


def _opening_health_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """THE TAGS A LAYERLESS COUNT REFUSES, NAMED (operator ruling 2026-12-14:
    "any tag not proven is refused by name with the reason").

    The pass drops a tag's rows where its count is short (a tag printed more
    often than a symbol was read for: set health `tag_count_refused`) and never
    writes rows for a schedule mark no plan prints in a tag symbol
    (`schedule_tag_not_proven`), so neither can show as a located figure. Each
    is a refused line here with the pass's own words; a tag refused on a floor
    is never stated for the whole building."""
    health = [h for h in records if h.get("record_type") == "set_health"
              and h.get("kind") in (_TAG_COUNT_REFUSED, _TAG_NOT_PROVEN)]
    if not health:
        return
    for t, book in ob.tracks.items():
        label = ob.labels.get(t) or S._FILED_LABEL
        mine = [h for h in health if str(h.get("track") or S._FILED) == str(t or S._FILED)]
        by_sheet: Dict[str, List[Dict[str, Any]]] = {}
        for r in book_rows(book):
            by_sheet.setdefault(str(r.get("sheet_number") or ""), []).append(r)

        def family_of(h):
            if h.get("family") and h["family"] in book.families:
                return h["family"]
            return next((n for n, f in sorted(book.families.items())
                         if str(h.get("subject")) in f.tags), None)
        for h in mine:
            name, tag = family_of(h), str(h.get("subject") or "")
            if not name or not tag:
                continue
            shown = S._type_name(tag)
            detail = str(h.get("detail") or "")
            if h["kind"] == _TAG_COUNT_REFUSED:
                sheet = str(h.get("sheet") or "")
                rows = by_sheet.get(sheet) or []
                level = next((str(r.get("sheet_title")) for r in rows if r.get("sheet_title")), sheet)
                sheets, src = _source(rows[:1], ctx.sources) if rows else (sheet, "")
                if not any(str(r.get("label")) == tag for r in rows) and not any(ln.item == name and ln.tag == shown and ln.level == level
                             and ln.set_label == label for ln in ctx.refused):
                    typ = _typical_of(rows)
                    ctx.refused.append(Line(DOORS_WINDOWS, name, shown, FLOOR, level, None, "ea",
                                            label, sheets, src, typical_check(typ) if typ else "",
                                            "", detail))
            else:
                hit = next((i for i, ln in enumerate(ctx.refused)
                            if ln.trade == DOORS_WINDOWS and ln.item == name and ln.tag == shown
                            and ln.scope == BUILDING and ln.set_label == label), None)
                if hit is None:
                    ctx.refused.append(Line(DOORS_WINDOWS, name, shown, BUILDING, "", None, "ea",
                                            label, str(h.get("sheet") or ""), "", "", "", detail))
                else:
                    old = ctx.refused[hit]
                    ctx.refused[hit] = old._replace(
                        reason=detail + (f"; also: {old.reason}" if old.reason else ""))


def _plain_floor(lv: str) -> str:
    m = re.search(r"(\d+)(?:ST|ND|RD|TH)", str(lv).upper())
    return str(lv) if str(lv)[:1].islower() or not m else f"{_ordinal(int(m.group(1)))} floor"


UNLISTED_NOTE = "Not in the {kind} schedule: ask the architect for the type."
#: a tag a schedule lists together with others in one row ("D08/D05E", "D05A-D05F"), or may list where the app could not read
WRITTEN_NOTE = 'Listed in the {name} only together with others ("{cell}"): see that row for the type.'
UNREAD_NOTE = "The app could not read the marks of the {name}: look there for the type."


def _unlisted_note(items: Sequence[Dict[str, Any]], kind: str) -> str:
    """what is true of the schedules and a tag none of them lists by itself (lib.plan_openings._not_listed)"""
    w = next((h for h in items if h.get("written_in")), None)
    if w:
        return WRITTEN_NOTE.format(name=w["written_in"], cell=w.get("written_as"))
    u = next((h["unread_schedule"] for h in items if h.get("unread_schedule")), None)
    return UNREAD_NOTE.format(name=u) if u else UNLISTED_NOTE.format(kind=kind)


def _unlisted_counted(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks, t: str, tag: str,
                      items: Sequence[Dict[str, Any]], kind: str, label: str, waits: str = "", beside: str = "") -> bool:
    """A tag the plans print that no schedule lists, COUNTED FROM THE PLANS when every sheet that prints it carries the
    proof (lib.plan_unlisted_tags: each tag's outline, ONE drawn door, the size printed beside it) and the sheets agree on
    ONE size: its own lines (never merged with a scheduled tag), a line per floor and the building. True when it was
    written; False leaves the caller's refusal exactly as it has always been. The figure carries no schedule basis: it is
    a count of tags proven on the drawings, and says so. A mark found by its outline alone (lib.plan_mark_questions) is here only by
    a person's yes, and each line says what they said. Of the same mark in another outline `waits` says that nobody has answered yet
    (the building's number is "at least"), `beside` why it is not in the number."""
    if not items or any(not (h.get("proven") and h["proven"].get("count")) for h in items) or (
            _unread_tables(records, kind) and not all(h["proven"].get("said") for h in items)):       # (said: a person said it is a door's tag)
        return False
    from lib import plan_unlisted_tags as _pun
    ok, printed_size = _pun.one_size([h["proven"] for h in items])
    if not ok:
        return False
    book = ob.tracks.get(t)
    if book is None:
        return False
    per_sheet: Dict[str, int] = {}
    said_on: Dict[str, str] = {}                           # per sheet: why its number is "at least", "" when it is exact
    # (and what says that an exact one is)
    exact_on = {str(h.get("sheet")): _stands([{"payload": h}], False) for h in items if not h.get("open")}
    exact_any = _stands([{"payload": h} for h in items], True)
    for h in items:
        per_sheet[str(h.get("sheet"))] = int(h["proven"]["count"])
        said_on[str(h.get("sheet"))] = _unlisted_check([h], False)
    named = sorted({str(w) for h in items for w in h["proven"].get("named_by") or []})
    open_any = _unlisted_check(items, True)
    open_any = waits if waits and open_any == ONE_DRAWING_CHECK else open_any or waits       # (what a person can still answer is the reason)
    asked_of = {str(h.get("sheet")): str(h["proven"]["said"]) for h in items if h["proven"].get("said")}      # what a person said, for each sheet
    floors: List[Tuple[str, int, List[Dict[str, Any]], str]] = []     # (level words, count, rows to cite, why "at least")
    for sheet, n in sorted(per_sheet.items()):
        rows = [r for r in records if r.get("record_type") == "glyph" and r.get("sheet_number") == sheet
                and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"
                and str(r["payload"].get("track") or S._FILED) == t]
        if not rows:
            return False                                   # no floor this sheet is for is known: today's wording stands
        typ = _typical_of(rows)
        if typ:
            for lv in typ:
                floors.append((_floor_word(lv), n, rows, said_on[sheet]))
        else:
            k = S._row_floor(rows[0])
            if not k:
                return False
            floors.append((book.titles.get(k) or k, n, rows, said_on[sheet]))
    size = f"{_num(printed_size[0])} x {_num(printed_size[1])}" if printed_size else "size not shown"
    from lib import plan_unlisted_tags as _pun
    rows_of = {sh: [r for r in records if r.get("record_type") == "glyph" and r.get("sheet_number") == sh
                    and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"
                    and str(r["payload"].get("track") or S._FILED) == t] for sh in per_sheet}
    total = _pun.building_total(per_sheet, {sh: _pun.sheet_levels(rs, book.titles.get(S._row_floor(rs[0])) or "" if rs else "") for sh, rs in rows_of.items()})   # the item's number too
    if total != sum(n for _l, n, _r, _w in floors):
        return False
    note = _unlisted_note(items, kind)
    item = f"{kind.capitalize()}s " + ("left out of the list" if note == UNLISTED_NOTE.format(kind=kind) else "counted from the plans")
    who = "; ".join(dict.fromkeys(w for _s, w in sorted(asked_of.items(), key=lambda e: (e[1].startswith(("also ", "on sheet ")), e[0])))) if asked_of else (
        f"{sum(int(h['proven'].get('named') or 0) for h in items)} of them named by {', '.join(named)}" if named else "")
    shown = f"{S._type_name(tag)} ({size} in)" if printed_size else f"{S._type_name(tag)} ({size})"
    for lvl, n, rows, why in floors:
        sheets, src = _source(rows, ctx.sources)
        ctx.out.append(Line(DOORS_WINDOWS, item, shown, FLOOR, lvl, n, "ea", label, sheets, src,
                            _join_check("counted from the plans", asked_of.get(str(rows[0].get("sheet_number")), ""), note, why or exact_on.get(str(rows[0].get("sheet_number")), "")),
                            f"{S._type_name(tag)}, {size}, {'at least ' if why else ''}{n}, counted from the plans. {note}", "", bool(why)))
    allrows = [r for _l, _n, rs, _w in floors for r in rs]
    sheets, src = _source(allrows, ctx.sources)
    ctx.out.append(Line(DOORS_WINDOWS, item, shown, BUILDING, "", total, "ea", label, sheets, src,
                        _join_check(f"counted from the plans: {', '.join(f'{_plain_floor(lv)} {n}' for lv, n, _r, _w in floors)}", who, beside, note, open_any or exact_any),
                        f"{S._type_name(tag)}, {size}, {'at least ' if open_any else ''}{total}, counted from the plans. {note}", "", bool(open_any)))
    return True


def _on_a_known_floor(records: Sequence[Dict[str, Any]], t: str, sheet: str) -> bool:
    """can a count on this sheet be given to a floor (as _unlisted_counted needs)"""
    rows = [r for r in records if r.get("record_type") == "glyph" and r.get("sheet_number") == sheet and isinstance(r.get("payload"), dict)
            and r["payload"].get("kind") == "opening" and str(r["payload"].get("track") or S._FILED) == t]
    return bool(rows) and bool(_typical_of(rows) or S._row_floor(rows[0]))


def _level_words(levels) -> str:
    """"floors 2 to 4", "the cellar, floor 1 and the roof", ... : every floor named, in the order of the building from the
    ground up. The levels come out of sets, so the order they arrive in says nothing and differs from run to run."""
    from lib import plan_floor_order as _fo
    rank = lambda x: 950.0 if "penthouse" in x.lower() else _fo.rank(x)      # noqa: E731  (under the roof)
    nums = sorted({int(x) for x in levels if str(x).isdigit()})
    named = sorted({str(x) for x in levels if not str(x).isdigit()}, key=lambda x: (rank(x), x))
    say = lambda x: x if len(x) > 20 else f"the {x.lower()}"                 # noqa: E731
    parts = [say(x) for x in named if rank(x) < 1]
    if nums:
        run = len(nums) > 2 and nums == list(range(nums[0], nums[-1] + 1))
        parts.append(f"floors {nums[0]} to {nums[-1]}" if run else
                     ("floor " if len(nums) == 1 else "floors ") + ", ".join(str(n) for n in nums))
    parts += [say(x) for x in named if rank(x) >= 1]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _not_found_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """A SCHEDULED DOOR OR WINDOW MARK WITH NO TAG ON A FLOOR is said once per mark for the whole set, never as a confirmed 0
    and never as a question: "D1 is in the door schedule, but no D1 door tag was found on floors 2 to 4." A floor whose count
    is still refused is not "not found" (it has its own line). A person who answered every place "not a tag" is said too."""
    from lib import plan_spot_questions as _Q
    from lib import plan_schedule_exact as _pse
    from lib import plan_door_ledger as _pdl
    from lib import plan_picture_tags as _ppic
    for t, book in ob.tracks.items():
        label = ob.labels.get(t) or S._FILED_LABEL
        mine = [h for h in records if h.get("record_type") == "set_health"
                and str(h.get("track") or S._FILED) == str(t or S._FILED)]
        rows_all = book_rows(book)
        # A TAG THAT WAS SEEN AND TAKEN OUT OF THE NUMBER (its sheet's ledger) is never said to be missing: {mark: [(its sheet, its floors)]}
        taken: Dict[str, List[Tuple[str, List[str]]]] = {}
        for led in _pdl.ledgers_of(records):
            for x in led.get("rows") or [] if str(led.get("track") or S._FILED) == str(t or S._FILED) else ():
                if x["row"][0] == "mark" and x.get("drop"):
                    taken.setdefault(str(x["row"][1]), []).append((str(led.get("sheet") or ""), [str(v) for v in led.get("levels") or []]))
        refused_k = S._refused_floors(book)
        floors = {}
        for k in {S._row_floor(r) for r in rows_all if S._row_floor(r)} - refused_k:
            on_k = [r for r in rows_all if S._row_floor(r) == k]
            lv = S._title_level(book.titles.get(k)) if book.titles.get(k) else None
            floors[k] = (_typical_of(on_k) or [str(lv if lv is not None else k)],
                         {str(r.get("sheet_number") or "") for r in on_k})
        # (a set whose sheet numbers give no floor, "A-101": a mark no plan prints is still said, on the floors the titles name)
        titled = [] if floors else list(dict.fromkeys(str(lv) for r in rows_all for lv in (S.typical_levels(r) or [S._title_level(r.get("sheet_title"))]) if lv is not None))
        for name, fam in sorted(book.families.items()):
            from lib import plan_openings as _popen
            noun = _popen.schedule_kind(name) or ("door" if "DOOR" in name.upper() else "window" if "WINDOW" in name.upper() else "")
            if not noun:
                continue
            for tag in fam.tags:
                rows_t = [r for r in fam.rows if r.get("label") == tag]
                still = {str(h.get("sheet") or "") for h in mine
                         if h.get("kind") == _TAG_COUNT_REFUSED and str(h.get("subject")) == tag}
                looked = [h for h in mine if h.get("kind") == _Q.NONE_FOUND and str(h.get("subject")) == tag]
                # A CONFIRMED 0 (a person looked, the sheet reconciles, nothing read): a floor line of 0, with who looked
                zeros = [h for h in mine if h.get("kind") == _Q.NONE_CONFIRMED and str(h.get("subject")) == tag]
                zero_levels = set()
                for h in zeros:
                    for lv in h.get("levels") or []:
                        if str(lv) in zero_levels:
                            continue
                        zero_levels.add(str(lv))
                        level = _floor_word(lv) if len(h.get("levels") or []) > 1 else str(h.get("sheet_title") or h.get("sheet"))
                        said = f"0 on {_level_words([str(lv)])}, checked by {h.get('by') or 'a person'}"
                        ctx.out.append(Line(DOORS_WINDOWS, name, S._type_name(tag), FLOOR, level, 0, "ea", label,
                                            str(h.get("sheet") or ""), "", said, said, ""))
                missing = [lv for k, (lvs, sheets) in floors.items()
                           if not any(S._row_floor(r) == k for r in rows_t) and not (sheets & still) for lv in lvs]
                if not rows_t and not zeros and not still:
                    missing = missing or titled
                seen = [str(lv) for h in looked for lv in h.get("levels") or []]
                out_ = taken.get(str(tag), []) if noun == "door" else []
                held_on = {lv for _sh, lvs in out_ for lv in lvs}
                missing = [lv for lv in dict.fromkeys(missing + seen) if lv not in zero_levels and lv not in held_on]
                if out_ and not rows_t and (_each_has_its_number(fam) or not missing):
                    missing = []
                    where = ", ".join(dict.fromkeys(sh for sh, _lv in out_))
                    ctx.refused.append(Line(DOORS_WINDOWS, name, S._type_name(tag), BUILDING, "", None, "ea", label, where, "", "", "",
                                            f"{S._type_name(tag)} is printed on {where}, and no door could be read at it, so it is not counted. Check it on the plan."))
                # a whole schedule with nothing located already says so ("no located symbols"): the statement is for a mark
                # whose schedule's tags WERE read somewhere, or that somebody or the pass looked for by name
                if not missing or not (fam.rows or seen or zeros or still):
                    continue
                if rows_t and not seen and (_each_has_its_number(fam) or _pse.said(rows_t, True)):
                    continue                            # door 102 stands in one place: found there, it is missing nowhere
                shown = S._type_name(tag)
                pictured = any(h.get("kind") == "schedule_read_from_picture" and str(h.get("family")) == name
                               for h in records)
                words = _not_found_words(shown, noun, _level_words(missing) + _ppic.floors_note(
                    missing, {lv: sh for lvs, sh in floors.values() for lv in lvs}, mine, _level_words), pictured)
                if seen:
                    words += f" A person checked the places where it is printed on {_level_words(seen)}: none is a tag."
                counted = [i for i, ln in enumerate(ctx.out) if ln.trade == DOORS_WINDOWS and ln.item == name
                           and ln.tag == shown and ln.set_label == label]
                if counted:
                    # said on the counted line: a refused line here would take the floors that WERE counted out of the total
                    for i in [j for j in counted if ctx.out[j].scope == BUILDING] or counted:
                        ctx.out[i] = ctx.out[i]._replace(check=_join_check(ctx.out[i].check, words))
                    continue
                hit = next((i for i, ln in enumerate(ctx.refused) if ln.trade == DOORS_WINDOWS and ln.item == name
                            and ln.tag == shown and ln.scope == BUILDING and ln.set_label == label), None)
                if hit is None:
                    ctx.refused.append(Line(DOORS_WINDOWS, name, shown, BUILDING, "", None, "ea", label, "", "", "", "", words))
                else:
                    old = ctx.refused[hit]
                    ctx.refused[hit] = old._replace(reason=_join_check(old.reason, words))


def _each_has_its_number(fam: S.GlyphFamily) -> bool:
    """A schedule that lists every door under a number of its own (101, 102, 201), not by type: most of its marks are numbers and
    no plan prints one twice. A mark read nowhere is still said, whatever the schedule."""
    numbers = [t for t in fam.tags if str(t).isdigit()]
    read: Dict[str, int] = {}
    for r in fam.rows:
        read[str(r.get("label"))] = read.get(str(r.get("label")), 0) + 1
    return len(numbers) >= 3 and 2 * len(numbers) > len(fam.tags) and all(n == 1 for t, n in read.items() if t in fam.tags)


def _not_found_words(shown: str, noun: str, levels: str, pictured: bool) -> str:
    if pictured:            # a list read off a picture: nothing is said to be in it and missing
        return f"{shown}: check the {noun} schedule, no {shown} {noun} tag was read on {levels}."
    return f"{shown} is in the {noun} schedule, but no {shown} {noun} tag was found on {levels}."


def _unread_tables(records: Sequence[Dict[str, Any]], kind: str) -> List[Dict[str, Any]]:
    """The tables of that kind that were not read whole: while there is one, no tag is said to be in no schedule."""
    return [h for h in records if h.get("record_type") == "set_health" and h.get("kind") == "schedule_table_not_read"
            and str(h.get("kind_of")) in kind]


def _table_not_read_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]]) -> None:
    """A schedule table that was not read is a refused line of its own, never silence."""
    said: set = set()
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") != "schedule_table_not_read":
            continue
        detail = str(h.get("detail") or "")
        if detail not in said:
            said.add(detail)
            ctx.refused.append(Line(DOORS_WINDOWS, str(h.get("family") or "Schedules"), "(table)", BUILDING, "", None,
                                    "ea", S._FILED_LABEL, str(h.get("sheet") or ""), "", "", "", detail))


def _unlisted_words(shown: str, sheets: str, kind: str, records: Sequence[Dict[str, Any]]) -> str:
    unread = _unread_tables(records, kind)
    if unread:
        where = ", ".join(dict.fromkeys(str(h.get("sheet")) for h in unread if h.get("sheet"))) or "of the schedule"
        return (f"{shown} is drawn on the plans (sheets {sheets}); a table on sheet {where} may list it and was not "
                f"read, so it is not counted")
    if any(h.get("kind") == "schedule_read_from_picture" and str(h.get("kind_of")) in kind for h in records):
        return (f"{shown} is drawn on the plans (sheets {sheets}) and was not read from the picture of the {kind} "
                f"schedule, so it is not counted: check it against the drawing")
    return f"{shown} is drawn on the plans (sheets {sheets}) but is not in the {kind} schedule, so it is not counted"


def _unscheduled_tag_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """A door or window tag the plans print that no schedule lists (set health `plan_tag_not_in_schedule`,
    Baily S18, the closet doors): one refused Doors & windows line per tag, never silence. It carries no count
    of its own: nothing proves what it is."""
    told = {(str(h.get("track") or S._FILED), str(h.get("sheet") or ""), str(h.get("subject") or "")) for h in records
            if h.get("record_type") == "set_health" and h.get("kind") == "tags_counted_from_plans" and h.get("unlisted")}
    by_tag: Dict[Tuple[str, str], List[str]] = {}
    items_of: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") != "plan_tag_not_in_schedule":
            continue
        sheet, tag = str(h.get("sheet") or ""), str(h.get("subject") or "")
        if not tag or not sheet.upper().startswith("A"):
            continue                   # a mechanical plan's unlisted tag is not a door or a window
        if (str(h.get("track") or S._FILED), sheet, tag) in told:
            continue                   # said with its places: the door at it is drawn (lib.plan_plan_tags)
        by_tag.setdefault((str(h.get("track") or S._FILED), tag), []).append(sheet)
        items_of.setdefault((str(h.get("track") or S._FILED), tag), []).append(h)
    from lib import plan_mark_questions as _pmq
    for (t, tag), sheets in sorted(by_tag.items()):
        book = ob.tracks.get(t)
        label = ob.labels.get(t) or S._FILED_LABEL
        letters = tag.rstrip("0123456789")
        sib = [n for n, f in sorted(book.families.items())
               if any(x.rstrip("0123456789") == letters for x in f.tags)] if book else []
        from lib import plan_openings as _popen
        sib = sib or sorted({str(h["family"]) for h in items_of[(t, tag)] if h.get(_popen.FOUND_BY_SHAPE) and h.get("family")})
        kinds = {_popen.schedule_kind(n) or "" for n in sib}
        kind = kinds.pop() if len(kinds) == 1 and "" not in kinds else "door or window"
        item = sib[0] if len(sib) == 1 else "DOOR SCHEDULE" if kind == "door" else "Door and window tags"
        shown = S._type_name(tag)
        if any(ln.item == item and ln.tag == shown and ln.set_label == label for ln in ctx.refused):
            continue
        mine = items_of.get((t, tag), [])
        # A PERSON'S YES IS FOR THE OUTLINE THEY WERE SHOWN: the same mark in another one is said beside the number
        yes = [h for h in mine if (h.get("proven") or {}).get("said")]
        rest = [h for h in mine if not (h.get("proven") or {}).get("said")]
        # ... and what they said yes to on a sheet whose floor is not known is said too: it takes nothing from the floors that are
        beside: Tuple[str, str] = ("", "")
        lost = [h for h in yes if not _on_a_known_floor(records, t, str(h.get("sheet")))]
        if yes and (rest or lost):
            waits, out = beside = _pmq.beside(shown, rest)
            if lost:
                waits = (waits + " and " if waits else "at least this many: ") + _pmq.no_floor(shown, lost)
            if _unlisted_counted(ctx, records, ob, t, tag, [h for h in yes if h not in lost], kind, label, waits, out):
                continue
        if _unlisted_counted(ctx, records, ob, t, tag, mine, kind, label):
            continue
        sh = ", ".join(dict.fromkeys(sorted(sheets)))
        if yes:
            why = _pmq.no_floor(shown, lost) if lost else "its number could not be added up from these sheets"
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}) like a {kind} tag and {_pmq.listed_words(yes[0])}: "
                + "; ".join(dict.fromkeys(str(h["proven"]["said"]) for h in yes)) + f"; it is not counted: {why}"
                + "".join(f"; {w.replace('at least this many: ', '', 1)}" for w in beside if w)))
            continue
        written = next((h for h in items_of.get((t, tag), []) if h.get("written_in")), None)
        if written:
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}), and the {written['written_in']} lists it only together with others "
                f"(\"{written.get('written_as')}\"), so it is not counted"))
            continue
        # A MARK IN A DOOR TAG'S OUTLINE THAT MAY BE ANOTHER THING'S (lib.plan_mark_questions): waiting for a person, or settled by one
        maybe = [h for h in items_of.get((t, tag), []) if h.get(_pmq.ASK) or h.get(_pmq.SAID_NO) or h.get(_pmq.ANOTHER)]
        if maybe:
            said = _pmq.said_once([h["said_no"] for h in maybe if h.get("said_no")])
            ask, thing = [h for h in maybe if h.get(_pmq.ASK)], next((h for h in maybe if h.get(_pmq.ANOTHER)), None)
            if ask:
                first = next((h for h in ask if h.get(_pmq.BEFORE)), ask[0])
                said.append(_pmq.in_words(dict(first, **{_pmq.HELD: {"count": sum(int(h[_pmq.HELD]["count"]) for h in ask)}})))
            elif thing:
                said.append(_pmq.in_words(thing))
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}) like a {kind} tag and {_pmq.listed_words(maybe[0])}, so it is not counted: "
                + "; ".join(said)))
            continue
        both = next((h["no_schedule_read"] for h in items_of.get((t, tag), []) if h.get("no_schedule_read")), None)
        if both:
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}) in a tag that this set's doors and windows share, and no {both} schedule was "
                f"read, so what it is is not known and it is not counted"))
            continue
        row = next((h for h in items_of.get((t, tag), []) if h.get("row_not_read")), None)
        if row:
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}), and a row of the {row['row_not_read']} on sheet {row['row_on']} that was "
                f"not read may list it, so it is not counted"))
            continue
        # A SCHEDULE WHOSE MARKS COULD NOT BE READ may well list it: the app does not know, and says so
        unread = next((h["unread_schedule"] for h in items_of.get((t, tag), []) if h.get("unread_schedule")), None) or next((
            str(h.get("subject")) for h in records if not sib and h.get("record_type") == "set_health"
            and h.get("kind") == "family_not_reconciled" and re.search(r"DOOR|WINDOW", str(h.get("subject") or ""), re.I)), None)
        if unread:
            ctx.refused.append(Line(
                DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
                f"{shown} is drawn on the plans (sheets {sh}), and the app could not read the marks of the {unread}, so it is not counted"))
            continue
        ctx.refused.append(Line(
            DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sh, "", "", "",
            _unlisted_words(shown, sh, kind, records)))
    # AN ANSWER WHOSE PLACES ARE NOT ON THE DRAWINGS ANY MORE is named with what the drawings say now, never dropped in silence
    listed = {(str(r["payload"].get("track") or S._FILED), str(r.get("label"))) for r in records if r.get("record_type") == "glyph"
              and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"}
    for h in [h for h in records if h.get("record_type") == "set_health" and h.get("kind") == _pmq.SET_ASIDE]:
        at = (str(h.get("track") or S._FILED), str(h.get("subject")))
        if said := _pmq.set_aside(h, items_of.get(at, []), at in listed):
            ctx.refused.append(Line(DOORS_WINDOWS, "Door and window tags", S._type_name(at[1]), BUILDING, "", None, "ea", ob.labels.get(at[0]) or S._FILED_LABEL,
                                    "", "", "", "", said, counted=at in listed or any(i.get("proven") for i in items_of.get(at, []))))


def _unread_page_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """A page too dense to read (set health `page_too_dense`, lib.plan_page): named, one line a page, never silent."""
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") != "page_too_dense":
            continue
        sheet = str(h.get("sheet") or "")
        ctx.refused.append(Line(DOORS_WINDOWS, "Pages not read", sheet, BUILDING, "", None, "ea",
                                ob.labels.get(str(h.get("track") or S._FILED)) or S._FILED_LABEL, sheet, "", "", "",
                                f"{h.get('detail')} (sheet {sheet})"))


#: the lines lib.plan_plan_tags writes in its own words, by class: the item each is listed under
_DOOR_WORDS = {"tag_no_door": "Door tags with no door drawn", "tag_unread_door": "Door tags whose door could not be read",
               "width_differs": "Door tags that differ from the drawing", "two_widths": "Marks on doors of two widths", "unread_door": "Doors that could not be read",
               "sliding": "Sliding doors", "not_seen": "Openings with no door drawn",
               "removal": "Doors on a layer to be removed", "legend": "Samples in a legend",
               "two_entries": "Doors with two marks", "other_kind": "Door tags at another kind of door"}

#: why a counted door line is a minimum: these words, then the reason (lib.plan_takeoff_plain._at_least_why)
SHORT = "at least this many: "


def _doubt_the_counts(ctx: _Ctx, items: Sequence[Dict[str, Any]], label_of) -> None:
    """A NUMBER IS SURE ONLY WHEN NO DOOR LEFT OUT MAY BELONG TO IT. A counted width is a minimum while a door drawn
    about as wide is named and not counted on the same sheet ("sizes"); a number that may hold one door twice, or doors
    to be removed, is a minimum of what is left without them ("less"). Lib.plan_plan_tags says which."""
    from lib import plan_door_ledger as pdl
    from lib import plan_plan_tags as ppt
    wide: Dict[Tuple[int, str, bool], int] = {}             # the doors left out that may be as wide, a line and a sheet
    # (a door marked with a schedule's number is as wide as the schedule says)
    numbered = {(label_of(h), str(h.get("sheet") or ""), str(h.get("family")), S._type_name(str(h.get("subject")))): h["width_in"]
                for h in items if h.get("class") == "number" and h.get("counted") and h.get("width_in")}
    for h in items:
        if h.get("counted"):
            continue
        sheet, label, floors = str(h.get("sheet") or ""), label_of(h), max(1, len(h.get("levels") or []))
        for i, ln in enumerate(ctx.out):
            if ln is None or ln.trade != DOORS_WINDOWS or ln.set_label != label or sheet not in pdl.sheets_of(ln):
                continue
            size, take, why = _size_of(ln), 0, ""
            of_mark = numbered.get((label, sheet, ln.item, ln.tag))
            if size and (k := ppt.as_wide(h.get("sizes") or [], *size)) or of_mark and (
                    k := max(ppt.as_wide(h.get("sizes") or [], 1, of_mark), ppt.as_wide(h.get("sizes") or [], 2, of_mark / 2))):
                key = (i, sheet, bool(h.get("in_the_count")))       # (or counted by the tag of another width)
                wide[key] = wide.get(key, 0) + k * (floors if ln.scope == BUILDING else 1)
            for one in h.get("less") or []:
                if (size == (one.get("leaves"), one.get("width")) if "width" in one
                        else ln.tag == S._type_name(str(one["mark"])) and not size):
                    take += int(one["count"]) * (floors if ln.scope == BUILDING else 1)
                    why = f"{one['why']} on {sheet}"
            if not why:
                continue
            left = (ln.qty or 0) - take
            ctx.out[i] = None if left <= 0 else pdl.as_minimum(ln, left, _join_check(ln.check, SHORT + why.replace(";", ",")))
    for (i, sheet, by_tag), k in wide.items():
        if ctx.out[i] is not None:
            why = f"{k} more door{'s' if k > 1 else ''} on {sheet} may be this wide and {'are' if k > 1 else 'is'} not counted"
            if by_tag:
                why = f"{k} more door{'s' if k > 1 else ''} on {sheet} may be this wide and carr{'y' if k > 1 else 'ies'} another width"
            ctx.out[i] = pdl.as_minimum(ctx.out[i], ctx.out[i].qty, _join_check(ctx.out[i].check, SHORT + why))
    ctx.out[:] = [ln for ln in ctx.out if ln is not None]


def _floors_left_out(ctx: _Ctx, records: Sequence[Dict[str, Any]], left_out: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """A WIDTH IS SURE FOR THE BUILDING ONLY WHEN NO FLOOR LEFT A DOOR OUT THAT MAY BE AS WIDE. The floors that count the
    width say it on their own lines (`_doubt_the_counts`); a floor that counts none of it, and leaves such a door out or
    could not be read for doors with no tag, gets a line of its own: none counted there, at least, and why."""
    from lib import plan_door_ledger as pdl
    from lib import plan_plan_tags as ppt
    lines: Dict[Tuple[str, str, str], List[Line]] = {}
    for ln in ctx.out:
        if ln.trade == DOORS_WINDOWS and ln.scope == FLOOR and _size_of(ln):
            lines.setdefault((ln.set_label, ln.item, ln.tag), []).append(ln)
    mine = [h for h in records if h.get("record_type") == "set_health" and h.get("kind") == "tags_counted_from_plans"]
    for (label, item, tag), its in lines.items():
        have = set().union(*(pdl.sheets_of(ln) for ln in its))
        more: Dict[Tuple[str, str], List[Any]] = {}         # (sheet, floor) -> how many, or that the sheet was not read
        for h in [*mine, *left_out]:
            sheet = str(h.get("sheet") or "")
            if h.get("counted") or not sheet or sheet in have \
                    or (ob.labels.get(str(h.get("track") or S._FILED)) or S._FILED_LABEL) != label:
                continue
            blind = h.get("class") == "untagged" and not h.get("count") and item == "Doors with no tag, by width" \
                and str(h.get("detail")).startswith("doors with no tag were not counted here")
            k = ppt.as_wide(h.get("sizes") or [], *_size_of(its[0]))
            if not k and not blind:
                continue
            for lv in _each_floor(h.get("levels")) or [""]:
                got = more.setdefault((sheet, _floor_word(lv) if lv else str(h.get("floor") or "") or sheet), [0, False])
                got[0], got[1] = got[0] + k, got[1] or blind
        for (sheet, level), (k, blind) in sorted(more.items()):
            why = [f"{k} more door{'s' if k > 1 else ''} on {sheet} may be this wide and {'are' if k > 1 else 'is'} not counted"] if k else []
            why += [f"the doors on {sheet} with no tag could not be counted"] if blind else []
            ctx.out.append(Line(DOORS_WINDOWS, item, tag, FLOOR, level, 0, "ea", label, sheet, "",
                                "; ".join(SHORT + w for w in why), "", minimum=True))


def _size_of(ln: Line) -> Optional[Tuple[int, float]]:
    """(leaves, one leaf's inches) of a line that counts doors by width, else None."""
    if ln.item not in ("Door tags by width", "Doors with no tag, by width"):
        return None
    m = re.fullmatch(r'(pair of )?(\d+(?:\.\d+)?)" doors', ln.tag)
    return (2 if m.group(1) else 1, float(m.group(2))) if m else None


def _plan_tag_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks,
                    left_out: Sequence[Dict[str, Any]] = ()) -> None:
    """Door and window tags counted off the plans that no schedule mark answers (set health
    `tags_counted_from_plans`, lib.plan_plan_tags): tags holding a WIDTH, and marks on a set with no readable
    schedule of their kind. A line per tag per plan sheet. No building figure: a sheet may serve several floors.
    A count that is not settled is a refused line saying how many tags and why."""
    from lib import plan_drawn_widths as pdw
    mine = [dict(h, detail=pdw.told(h)) if h.get("class") in pdw.CLASSES else h
            for h in records if h.get("record_type") == "set_health" and h.get("kind") == "tags_counted_from_plans"]
    # a bare number the schedule lists is told door by door there: the pass's own word that it cannot be told is dropped
    told = {(ob.labels.get(str(h.get("track") or S._FILED)) or S._FILED_LABEL, str(h.get("family")), S._type_name(str(h.get("subject"))))
            for h in mine if h.get("class") == "number"}
    # (and so is the word that a schedule of such numbers has no identifiers)
    numbered = {(a, b) for a, b, _c in told}
    ctx.refused[:] = [ln for ln in ctx.refused if ln.trade != DOORS_WINDOWS or not (
        (ln.set_label, ln.item, ln.tag) in told and "a bare number is also" in str(ln.reason)
        or ln.tag == "(all)" and str(ln.reason) == _UNRECONCILED and (ln.set_label, ln.item) in numbered)]
    for h in mine:
        tag, sheet, n = str(h.get("subject") or ""), str(h.get("sheet") or ""), int(h.get("count") or 0)
        label = ob.labels.get(str(h.get("track") or S._FILED)) or S._FILED_LABEL
        noun = "window" if h.get("kind_of") == "window" else "door"
        if h.get("class") == "width":
            item, shown = "Door tags by width", tag if tag.endswith("doors") else f"{tag} doors"
            said = f"counted from the width tags on the plan, not from a schedule mark: {h.get('detail')}"
            shown += f" (type {h['type_mark']})" if h.get("type_mark") else ""
        elif h.get("class") == "number":
            item, shown = str(h.get("family")) if h.get("counted") or not n else "Door tags with a number", S._type_name(tag)
            said = f"counted from the plans; {h.get('detail')}"
        elif h.get("class") in _DOOR_WORDS:
            item, shown = _DOOR_WORDS[h["class"]], tag
            said = str(h.get("detail"))
        elif h.get("class") == "may_hold":
            item, shown = "Door symbols to check", tag
            said = str(h.get("detail"))
        elif h.get("class") == "elevator":
            item, shown = "Elevator doors", "elevator doors"
            said = str(h.get("detail"))
        elif h.get("class") == "untagged":
            item, shown = "Doors with no tag, by width", tag
            said = f"counted from the drawing: {h.get('detail')}"
        else:
            item, shown = f"{noun.capitalize()} tags with no readable schedule", tag
            said = f"counted from the plans; {h.get('detail')}"
        levels = list(h.get("levels") or [])
        level = str(h.get("floor") or "") or sheet
        if h.get("counted") and levels:
            floors = _each_floor(levels)
            # (a count of the plans alone is "at least", unless the elevations show the same ones or a person looked at them)
            once = _counted_once(sheet, levels) or (_untagged_check([{"payload": h}], False) if h.get("open") else _stands([{"payload": h}], False))
            least = bool(_counted_once(sheet, levels)) or bool(h.get("open"))
            for lv in floors or levels[:1]:
                ctx.out.append(Line(DOORS_WINDOWS, item, shown, FLOOR, _floor_word(lv) if floors else level,
                                    n, "ea", label, sheet, sheet, _join_check(once, said),
                                    f'{n} drawn on {sheet}' if h.get("kind_of") == "elevator door"
                                    else f'{n} drawn with no tag on {sheet}' if h.get("class") == "untagged"
                                    else f'{n} drawn on {sheet}' if h.get("class") == "sliding"
                                    else f'{n} tag{"" if n == 1 else "s"} reading {tag} on {sheet}', minimum=least))
        elif h.get("counted"):
            ctx.refused.append(Line(DOORS_WINDOWS, item, shown, FLOOR, level, None, "ea", label, sheet, "", "",
                                    "", f"{n} tag(s) reading {tag} on {sheet}, not added up: which floor the sheet "
                                        f"is for is not read"))
        elif h.get("class") == "untagged" and str(h.get("detail")).startswith("Doors with no tag were not looked"):
            ctx.refused.append(Line(DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, "", "", "",
                                    "", str(h.get("detail"))))
        elif h.get("class") == "not_seen" or h.get("class") == "number" and not n:
            ctx.refused.append(Line(DOORS_WINDOWS, item, shown, BUILDING, "", None, "ea", label, sheet, "", "",
                                    "", str(h.get("detail"))))
        elif h.get("class") in ("untagged", "elevator", "may_hold", "number") or h.get("class") in _DOOR_WORDS:
            ctx.refused.append(Line(DOORS_WINDOWS, item, shown, FLOOR, level, None, "ea", label, sheet, "", "",
                                    "", f"{h.get('detail')} (sheet {sheet})", counted=bool(h.get("in_the_count"))))
        else:
            ctx.refused.append(Line(DOORS_WINDOWS, item, shown, FLOOR, level, None, "ea", label, sheet, "", "",
                                    "", f"{n} tag(s) reading {tag} on {sheet}, not counted as {noun}s: "
                                        f"{h.get('detail')}"))
    _doubt_the_counts(ctx, [*mine, *left_out], lambda h: ob.labels.get(str(h.get("track") or S._FILED)) or S._FILED_LABEL)


def _door_gate(ctx: _Ctx, records: Sequence[Dict[str, Any]], ob: S.GlyphBooks) -> None:
    """Hold the door lines to what each sheet's drawn doors prove (the ledgers lib.plan_plan_tags.census writes), then
    the lines to each other. A set stored before there were ledgers has its lines held to each other only."""
    from lib import plan_door_ledger as pdl
    from lib import plan_openings as popen
    # (a schedule whose marks are each said on a line of their own is not "without item numbers")
    each = {(ln.set_label, ln.item) for ln in ctx.refused + ctx.out if ln.trade == DOORS_WINDOWS and ln.tag != "(all)"}
    ctx.refused[:] = [ln for ln in ctx.refused if not (
        ln.trade == DOORS_WINDOWS and ln.tag == "(all)" and str(ln.reason) == _UNRECONCILED
        and any(item == ln.item and ln.set_label in ("", label) for label, item in each))]
    pdl.gate(ctx.out, ctx.refused, pdl.ledgers_of(records), trade=DOORS_WINDOWS, floor=FLOOR, building=BUILDING, type_name=S._type_name,
             label_of=lambda t: ob.labels.get(str(t or S._FILED)) or S._FILED_LABEL,
             kind_of=lambda item: popen.schedule_kind(item) or (
                 "door" if re.match(r"Doors? ", item) and not re.match(r"Door and window ", item) else
                 "window" if re.match(r"Windows? ", item) else ""))


def book_rows(book: S.GlyphBook) -> List[Dict[str, Any]]:
    return [r for f in book.families.values() for r in f.rows] + list(book.refused)


def _unreconciled_lines(ctx: _Ctx, records: Sequence[Dict[str, Any]]) -> None:
    """Every schedule set health says has no identifier column, that no book
    already listed: one refused line each, with the recorded reason."""
    from lib import plan_set_health as _health
    done = {ln.item for ln in ctx.refused}
    # (a schedule of bare numbers has its marks counted or named one by one: lib.plan_plan_tags)
    done |= {str(h.get("family")) for h in records if h.get("record_type") == "set_health" and h.get("class") == "number"}
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") != _health.FAMILY_NOT_RECONCILED:
            continue
        name = str(h.get("subject") or "").strip()
        if not name or name in done:
            continue
        if _psm.is_title_block_table(name):
            continue                    # the sheet's own title block or revision table, never equipment
        done.add(name)
        trade = (DOORS_WINDOWS if re.search(r"DOOR|WINDOW", name, re.I)
                 else _trade(S.GlyphFamily(name, [], [], None)))
        sheet = str(h.get("sheet") or "")
        ctx.refused.append(Line(trade, name, "(all)", BUILDING, "", None, "ea", "", sheet,
                                sheet, "", "", str(h.get("detail") or _UNRECONCILED)))


def _area_lines(ctx: _Ctx, rows: Sequence[Dict[str, Any]]) -> None:
    rows = [r for r in rows if _areas.is_area_record(r)]
    tracks = {_areas._row_track(r) for r in rows}
    for r in sorted(rows, key=lambda r: (str(r.get("unit") or "~"),
                                         (r.get("payload") or {}).get("scope") != _areas.APARTMENT,
                                         str((r.get("payload") or {}).get("name") or ""),
                                         str(r.get("sheet_number") or ""))):
        p = _areas._payload(r)
        apt = p.get("scope") == _areas.APARTMENT
        unit, name = r.get("unit"), p.get("name") or ""
        label = p.get("drawing_track_label") or (
            S._FILED_LABEL if p.get("track") in (None, S._FILED) else f"the {p.get('track')} set")
        printed = _areas._figure(p.get("printed_sf"))
        who = (f"Apartment {unit}" if apt and unit else
               f"The {name.lower()} in {unit}" if unit else f"The {name.lower()}")
        st = r.get("status")
        phrase = _set_phrase(label, len(tracks))
        sentence, why, check = "", None, ""
        if st == _areas.AGREES:
            sentence = f"{who} is {printed} sq ft{phrase}."
            check = (f"measured {p.get('computed_sf')} sq ft at "
                     f"{(p.get('viewport') or {}).get('note') or 'its verified scale'} "
                     f"({p.get('diff_pct'):+.1f}%)")
        elif st == _areas.DISAGREES:
            why = (f"printed {printed} sq ft, but the drawn region measures "
                   f"{p.get('computed_sf')} sq ft ({p.get('diff_pct'):+.1f}%): neither is stated")
        elif st == _areas.NO_PRINTED:
            why = "no area is printed for it on this sheet"
        else:
            why = f"not checked: {p.get('why') or 'no area can be measured'}"
        stated = _areas.stated_text(r)
        if stated is not None:
            # the contractor's sentence leads; the engineer's reason is the detail
            why = stated["sentence"] + (f" Detail: {stated['detail']}" if stated["detail"] else "")
        typ = S.typical_levels(r)
        if typ:
            check = _join_check(typical_check(typ), check)
        n_before = (len(ctx.out), len(ctx.refused))
        _put(ctx, trade=AREAS, item=name if not apt else "Apartment NET",
             tag=str(unit or name), scope="Apartment" if apt else "Room", level="",
             n=float(printed) if st == _areas.AGREES and printed else None, unit="sq ft",
             set_label=label, rows=[r], check=check, sentence=sentence, why=why,
             intent="attribute")
        if stated is not None:
            ctx.refused[-1] = ctx.refused[-1]._replace(
                stated=stated["kind"], stated_sf=stated["figure"] if stated["kind"] not in ("refused", "unread", "not_room", "no_area") else None)
        if typ and not unit:
            # A ROOM OF A TYPICAL FLOOR belongs to no apartment, so its one printed figure
            # is each named floor's: the line is written once per floor (an apartment of
            # a typical floor is named per floor already: "5A,6A,7A")
            made = ctx.out if len(ctx.out) > n_before[0] else ctx.refused
            one = made.pop()
            for lv in typ:
                made.append(one._replace(level=_floor_word(lv)))


def _legend_lines(ctx: _Ctx, rows: Sequence[Dict[str, Any]]) -> None:
    """A STORED LEGEND SYMBOL COUNT IS NEVER A FIGURE (ruling 77). Each counted
    row (lib.plan_legend_symbols.legend_count_rows, a count above zero) is one
    "Not verified - refused" line - its sheet, file and page, and its set when
    the row says one - with LEGEND_NOT_VERIFIED as the reason, and so one
    review item. No quantity is shown and nothing is put to the gate: its
    basis, legend_symbol, is not a counting basis. A refused row or a zero is
    the pass's own record and makes no line."""
    from lib import plan_legend_symbols as _pls
    for r in sorted(rows, key=lambda r: (str(r.get("sheet_number") or ""), r.get("ordinal") or 0)):
        if (r.get("record_type") != _pls.RECORD_TYPE or r.get("status") != "counted"
                or not r.get("count")):
            continue
        sheets, src = _source([r], ctx.sources)
        fsrc = ctx.sources.get(str(r.get("file_id") or "")) or {}
        t = r.get("track")
        set_label = fsrc.get("set_name") or (f"the {t} set" if t else "")
        ctx.refused.append(Line(LEGEND_SYMBOLS, str(r.get("label") or ""),
                                str(r.get("mark") or ""), "Sheet", sheets, None, "ea",
                                set_label, sheets, src, "", "", LEGEND_NOT_VERIFIED))


def _light_fixture_lines(ctx: _Ctx, rows: Sequence[Dict[str, Any]]) -> None:
    """A STORED LIGHT FIXTURE TAG COUNT IS NEVER A FIGURE (T6, ruling 77 as
    applied to T2's legend counts). Each counted row of
    lib.plan_light_fixtures.fixture_rows (a count above zero) is one "Not
    verified - refused" line - its drawing's level, its sheet, file and page,
    its set - with plan_light_fixtures.NOT_VERIFIED as the reason, and so one
    review item; a conflict row (the count disagrees with a printed total) is
    a refused line with its own reason. No quantity is shown and nothing is
    put to the gate: its basis, fixture_tag, is not a counting basis. A
    refused tag, an untagged drawing or a zero is the pass's own record and
    makes no line."""
    from lib import plan_light_fixtures as _plf
    for r in sorted(rows, key=lambda r: (str(r.get("sheet_number") or ""), str(r.get("title") or ""),
                                         str(r.get("tag") or ""))):
        if r.get("record_type") != _plf.RECORD_TYPE or r.get("status") not in ("counted", "conflict"):
            continue
        if r.get("status") == "counted" and not r.get("count"):
            continue
        sheets, src = _source([r], ctx.sources)
        fsrc = ctx.sources.get(str(r.get("file_id") or "")) or {}
        t = r.get("track")
        set_label = fsrc.get("set_name") or (f"the {t} set" if t else "")
        level = " / ".join(r.get("level_names") or []) or str(r.get("title") or "")
        why = _plf.NOT_VERIFIED if r.get("status") == "counted" else str(r.get("refused") or "")
        ctx.refused.append(Line(_plf.TRADE, "Light fixture", str(r.get("tag") or ""),
                                FLOOR if r.get("levels") else "Sheet", level, None, "ea",
                                set_label, sheets, src, "", "", why))


def _plumbing_lines(ctx: _Ctx, rows: Sequence[Dict[str, Any]]) -> None:
    """THE PLUMBING TRADE (lib.plan_plumbing_fixtures): fixtures, water heaters and roof drains counted
    per floor from the plumbing plans' printed tags, each checked against a second source. A counted
    row is one verified FLOOR line - its floor, its sheet, file and page, its set, and in `check` the
    basis and the cross-check in plain words (which carries "placement not proven": a count of tags, not
    a location). A refused row - a count no second source backs, a conflict, a set that prints no tag -
    is a refused line whose reason names the mark and the numbers. Nothing is put to the chat gate:
    the basis, plumbing_tag, is not a counting basis."""
    from lib import plan_plumbing_fixtures as _ppf
    for r in sorted(rows, key=lambda r: (str(r.get("track") or ""), str(r.get("mark") or ""),
                                         str(r.get("level") or ""))):
        if r.get("record_type") != _ppf.RECORD_TYPE or r.get("status") not in ("counted", "refused"):
            continue
        places = [p for p in (r.get("places") or []) if isinstance(p, dict)] or [r]
        sheets, src = _source(places, ctx.sources)
        fsrc = ctx.sources.get(str((places[0] or {}).get("file_id") or "")) or {}
        t = r.get("track")
        set_label = fsrc.get("set_name") or r.get("track_label") or (
            S._FILED_LABEL if t in (None, S._FILED) else f"the {t} set")
        item, mark = str(r.get("item") or "Plumbing"), str(r.get("mark") or "")
        if r["status"] == "counted":
            if not r.get("count"):
                continue
            ctx.out.append(Line(_ppf.TRADE, item, mark, FLOOR, str(r.get("level_name") or ""), float(r["count"]),
                                "ea", set_label, sheets, src, str(r.get("check") or ""), ""))
        else:
            scope = FLOOR if r.get("scope") == "floor" else BUILDING
            ctx.refused.append(Line(_ppf.TRADE, item, mark, scope, str(r.get("level_name") or ""), None, "ea",
                                    set_label, sheets, src, "", "", str(r.get("refused") or "")))


def build(records: Sequence[Dict[str, Any]], area_rows: Sequence[Dict[str, Any]] = (),
          sources: Optional[Dict[str, dict]] = None,
          legend_rows: Sequence[Dict[str, Any]] = (),
          light_rows: Sequence[Dict[str, Any]] = (),
          plumbing_rows: Sequence[Dict[str, Any]] = (),
          wall_rows: Sequence[Dict[str, Any]] = (),
          stack_rows: Sequence[Dict[str, Any]] = (),
          structure_rows: Sequence[Dict[str, Any]] = (),
          plan_settings: Optional[Dict[str, Any]] = None,
          level_table_in: Sequence[float] = (),
          schedules: Sequence[Dict[str, Any]] = (),
          deck_height: Optional[Dict[str, Any]] = None,
          not_read: Sequence[Dict[str, Any]] = (), title_only: Sequence[tuple] = (),
          column_answers: Optional[Dict[str, Dict[str, Any]]] = None,
          project_id: Any = "", layer_answers: Optional[Dict[str, Dict[str, Any]]] = None,
          wall_result: Optional[Dict[str, Any]] = None, design: Any = None,
          risers: Optional[Dict[str, Any]] = None) -> Takeoff:
    """Every candidate line, put to the gate. `records`: the located-symbol
    evidence (rows, censuses, set health) of every family; `area_rows`: the
    project's area rows; `sources`: {file_id: plan_sources.source_of};
    `legend_rows`: stored legend symbol counts, each listed as not verified
    (_legend_lines); `light_rows`: stored light fixture tag counts, likewise
    (_light_fixture_lines) - none stored, nothing changes. `wall_rows`,
    `stack_rows`, `structure_rows`: the stored rows of the wall, plumbing
    stack and structure passes, put to lib.plan_takeoff_trades' written
    standard (no sentence the chat gate reads exists for them); the door and
    window symbols in `records` place the openings on the walls. `risers`:
    {"by_track": {track: lib.plan_takeoff_pipes.read}, "heights"}: a set that has
    them says its pipes by riser, and no longer tag by tag.
    """
    records = list(records or [])
    sources = dict(sources or {})
    ctx = _Ctx(records, sources, list(sources.values()), [], [], _qty_readings(records), {})
    gb = S.glyph_books(records)
    if gb.totals is not None and len(gb.tracks) > 1:
        # ONE LINE PER SET (ruling 72), as the door and window lines are.
        for t, book in gb.tracks.items():
            _book_lines(ctx, book, set_label=gb.labels.get(t) or S._FILED_LABEL,
                        sets=len(gb.tracks), trade_of=_trade, per_set=True,
                        skip=lambda f, t=t: _not_read_by(records, f, t, gb))
    elif gb.totals is not None:
        labels = gb.labels
        one = "; ".join(labels.values()) or S._FILED_LABEL
        _book_lines(ctx, gb.totals, set_label=one, sets=len(labels), trade_of=_trade)
    ob = S.opening_books(records)
    for h in records:                               # a set of which nothing was counted has its own name too
        if h.get("record_type") == "set_health" and h.get("track") and h["track"] not in ob.labels:
            ob.labels[h["track"]] = S._track_label(h["track"], records)
    for t, book in ob.tracks.items():
        _book_lines(ctx, book, set_label=ob.labels.get(t) or S._FILED_LABEL,
                    sets=len(ob.tracks), trade_of=lambda f: DOORS_WINDOWS)
    _opening_health_lines(ctx, records, ob)
    _not_found_lines(ctx, records, ob)
    _unscheduled_tag_lines(ctx, records, ob)
    left_out = _no_tag_lines(ctx, records, ob)
    _plan_tag_lines(ctx, records, ob, left_out)
    _unread_page_lines(ctx, records, ob)
    _size_notes(ctx, records, ob.labels)
    _ambiguous_lines(ctx, records, ob)
    _table_not_read_lines(ctx, records)
    _unread_schedule_lines(ctx, records)
    _unreconciled_lines(ctx, records)
    # EVERY DOOR NUMBER PASSES HERE LAST, whatever path made it (lib.plan_door_ledger)
    _door_gate(ctx, records, ob)
    # ... and the sizes are shared out over the number the ledger lets stand (lib.plan_size_gate goes after it)
    _psizeq.order_lines(ctx, records, ob.labels)
    _floors_left_out(ctx, records, left_out, ob)
    if area_rows:
        actx = _Ctx(list(area_rows), sources, ctx.src_list, ctx.out, ctx.refused)
        _area_lines(actx, area_rows)
    if legend_rows:
        _legend_lines(ctx, legend_rows)
    if light_rows:
        _light_fixture_lines(ctx, light_rows)
    if plumbing_rows:
        _plumbing_lines(ctx, plumbing_rows)
    trades, pipes = None, []
    if risers and stack_rows:
        from lib import plan_takeoff_pipes as _pipes
        pipes = _pipes.of_tracks(risers.get("by_track"), risers["heights"], stack_rows, sources)
    if wall_rows or stack_rows or structure_rows:
        from lib import plan_takeoff_trades as _tt
        from lib import plan_project_settings as _pps
        openings = [r for r in records if r.get("record_type") == "glyph"
                    and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"]
        by_riser = {p["track"] for p in pipes}
        trades = _tt.build(wall_rows=wall_rows, opening_rows=openings,
                           stack_rows=[r for r in stack_rows if str(r.get("track") or "filed") not in by_riser] if pipes else stack_rows,
                           structure_rows=structure_rows, sources=sources,
                           height=_pps.for_takeoff(plan_settings), level_table_in=level_table_in,
                           schedules=schedules, deck_height=deck_height, column_answers=column_answers,
                           project_id=project_id, layer_answers=layer_answers, wall_result=wall_result)
        for p in pipes:
            for held, more in zip((trades.lines, trades.refused, trades.totals), _pipes.lines(p["got"], p["heights"], p["label"])):
                held.extend(more)
    from lib import plan_schedule_exact as _pse
    ctx.out[:] = _pse.by_type(ctx.out, records, {t: ob.labels.get(t) or S._FILED_LABEL for t in [*ob.tracks, *ob.labels]}, DOORS_WINDOWS)
    from lib import plan_project_settings as _pps2
    return Takeoff(ctx.out, ctx.refused, trades, _pps2.for_takeoff(plan_settings), tuple(not_read or ()), tuple(title_only or ()), wall_result,
                   deck_height, design, tuple(pipes))


# ── the workbook ───────────────────────────────────────────────────────────

_COLUMNS = ("Item", "Tag / type", "Scope", "Level", "Qty", "Unit", "Set", "Sheets",
            "Source (file, page)", "Cross-check", "What it says")
NOT_COUNTED_SHEET = "Not counted, and why"
_NOT_COUNTED_COLUMNS = ("Floor", "Sheet", "Where on the sheet", "Mark", "Why it was not counted", "Now", "Drawing set")
_REFUSED_COLUMNS = ("Trade", "Item", "Tag / type", "Scope", "Level", "Set", "Sheets",
                    "Source (file, page)", "Reason")


TOTALS_SHEET = "Totals by drawing set"
OPENINGS_SHEET = "Wall openings"
_TRADE_COLUMNS = ("Item", "Type / size / detail", "Basis", "Level", "Sheet", "Drawing set", "Qty", "Unit",
                  "Status", "How it was found", "Source (file, page)", "What the drawings say", "Note")
_TOTAL_COLUMNS = ("Trade", "Item", "Basis", "Drawing set", "Total", "Unit", "Lines added",
                  "What is missing from it")
_OPENING_COLUMNS = ("Sheet", "Drawing set", "Tag", "Kind", "Match by position", "Wall type", "Width (ft)", "Note")


def _num(q):
    return int(q) if q is not None and float(q).is_integer() else q


DETAILS = "Details – "


def details(name: str) -> str:
    """The title of a detailed sheet: nothing is dropped, it moves behind the plain one."""
    if name == REFUSED_SHEET:
        name = "Not checked"
    return (DETAILS + name)[:31]


PLAIN_SHEET = "Takeoff"
FLOOR_SHEET = "By floor"
NOT_CHECKED_SHEET = "Not checked"


def _write_plain(wb, takeoff: "Takeoff", project_name: str, generated: str, only: Optional[str], picked=None) -> None:
    """The three plain sheets, in this order: Takeoff, By floor, Not checked."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from lib import plan_takeoff_plain as _pl
    p = picked.plain if picked else _pl.plain(takeoff, takeoff.height)
    sets = _pl._sets(p, only)
    floors = [f for f in p.floors_used() if not picked or not picked.floors or f in picked.floors]
    fill = PatternFill("solid", fgColor="E8EEF5")

    def banner(ws, text):
        ws.append([text])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=13)
        for col in range(1, 9):
            ws.cell(row=ws.max_row, column=col).fill = fill

    def head(ws, cols):
        ws.append(cols)
        for col in range(1, len(cols) + 1):
            ws.cell(row=ws.max_row, column=col).font = Font(bold=True)

    ws = wb.active
    ws.title = PLAIN_SHEET
    ws.append([_W.LABELS["takeoffTitle"]])
    ws["A1"].font = Font(bold=True, size=16)
    if _W.BETA_LINE:
        ws.append([_W.BETA_LINE])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=12, color="5C3900")
    first = ws.max_row + 1
    ws.append(["Project", project_name or "-"])
    ws.append(["Drawings", " and ".join(_pl.SET_NAME[k] for k in sets) or "-"])
    ws.append(["Date", generated or "-"])
    if picked:
        ws.append(["Only", picked.title])
        ws.append(["Where", picked.where])
    for r in range(first, ws.max_row + 1):
        ws.cell(row=r, column=1).font = Font(bold=True)
    ws.append([_pl.INTRO])
    ws.cell(row=ws.max_row, column=1).font = Font(size=11)
    for t in picked.notes if picked else (p.finishes,) if p.finishes else ():
        ws.append([t])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    red_fill = PatternFill("solid", fgColor="FBECEC")
    amber_fill = PatternFill("solid", fgColor="FDF3DC")
    tl = [] if picked else [t for t in _pl.tallies(p) if only in (None, t["set"])]
    if tl:
        ws.append([])
        banner(ws, "What was counted, trade by trade")
        for t in tl:
            ws.append([t["text"]])
            ws.cell(row=ws.max_row, column=1).alignment = Alignment(wrap_text=False)
    for k in sets:
        ws.append([])
        banner(ws, _pl.SET_NAME[k])
        for tname in _pl.trades_for(p, k):
            ws.append([_pl.trade_heading(tname)])
            ws.cell(row=ws.max_row, column=1).font = Font(bold=True, italic=True)
            trs = [r for r in p.rows if r.set_key == k and r.trade == tname]
            if trs:
                numbered = any(r.numbers for r in trs)
                head(ws, ["Item", "How many", "Unit", _W.LABELS["howWeKnow"]] + (["How many of each size", "Door numbers"] if numbered else []))
            for r in trs:
                ws.append([r.what, r.qty, _pl.shown_unit(r.unit), f"{r.how_exact.rstrip('.')}, see the yellow line below" if (r.caveat and r.checked) else r.checked_text]
                          + ([r.sizes, r.numbers] if numbered else []))
                if not r.checked:
                    ws.cell(row=ws.max_row, column=4).font = Font(bold=True, color="8A1C1C")
                    ws.cell(row=ws.max_row, column=4).alignment = Alignment(wrap_text=True, vertical="top")
                elif r.caveat:
                    ws.cell(row=ws.max_row, column=4).font = Font(bold=True, color="7A4A00")
                if r.caveat:
                    ws.append([f"{_pl.CAVEAT_TITLE}: {r.what} - {_pl.caveat_said(r.caveat)}"])
                    for col in range(1, 5):
                        ws.cell(row=ws.max_row, column=col).fill = amber_fill
                    ws.cell(row=ws.max_row, column=1).font = Font(bold=True, color="5C3900")
            for line in _pl.not_in_totals_lines(p, k, tname):
                ws.append([line])
                ws.cell(row=ws.max_row, column=1).font = Font(bold=True, color="7A1818")
                for col in range(1, 5):
                    ws.cell(row=ws.max_row, column=col).fill = red_fill
            for n in _pl.to_check(p, k, tname):
                ws.append([f"{_pl.CHECK_TITLE}: {n.what}"])
                for col in range(1, 5):
                    ws.cell(row=ws.max_row, column=col).fill = amber_fill
            for line in _pl.more_lines(p, k, tname):
                ws.append([line])
                ws.cell(row=ws.max_row, column=1).font = Font(bold=True, color="5C3900")
                for col in range(1, 5):
                    ws.cell(row=ws.max_row, column=col).fill = amber_fill
    ws.append([])
    ws.append([_pl.footnote(p)])
    ws.cell(row=ws.max_row, column=1).font = Font(size=9, color="444444")
    for k in [k for k in sets if any(r.set_key == k for r in p.areas)]:
        cols, arows, atot, notes = _pl.area_table(p, k)
        ws.append([])
        banner(ws, _pl.AREA_TITLE + (f" - {_pl.SET_NAME[k]}" if len(sets) > 1 else ""))
        ws.append([_pl.AREA_INTRO])
        ws.append(["Each box is: rooms / square feet."])
        head(ws, cols)
        for r in arows + [atot]:
            ws.append(r)
            if r is atot:
                for col in range(1, len(cols) + 1):
                    ws.cell(row=ws.max_row, column=col).font = Font(bold=True)
        for n in notes:
            ws.append([n])
            for col in range(1, 5):
                ws.cell(row=ws.max_row, column=col).fill = amber_fill
    for k in [k for k in _pl.SET_ORDER if any(q.set_key == k for q in p.printed) and only in (None, k)]:
        ws.append([])
        banner(ws, _pl.PRINTED_TITLE + (f" - {_pl.SET_NAME[k]}" if len(sets) > 1 else ""))
        ws.append([_pl.PRINTED_INTRO])
        head(ws, ["Room, and what the drawing prints", "Sheet"])
        for q in p.printed:
            if q.set_key == k:
                ws.append([f"{_pl.printed_who(q)}, {q.name.title()}: {q.sentence}", q.sheets])
                if q.kind in ("refused", "unread", "not_room"):
                    ws.cell(row=ws.max_row, column=1).font = Font(bold=True, color="8A1C1C")
    for col, w in zip("ABCD", (58, 14, 8, 40)):
        ws.column_dimensions[col].width = w
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    wf = wb.create_sheet(FLOOR_SHEET)
    wf.append(["By floor"])
    wf["A1"].font = Font(bold=True, size=16)
    wf.append([_pl.by_floor_intro(p.rows)])
    if not floors:
        wf.append([_pl.no_floors(p)])
    for k in [k for k in sets if floors and any(r.set_key == k for r in p.rows)]:
        wf.append([])
        banner(wf, _pl.SET_NAME[k])
        head(wf, ["Item"] + [p.floor_heading(f) for f in floors] + ["Whole building"])
        for r in p.rows:
            if r.set_key == k and (r.floors or r.not_counted):
                wf.append([_pl.floor_name_cell(r)] + _pl.floor_cells(r, floors))
                for col in range(2, len(floors) + 3):
                    if wf.cell(row=wf.max_row, column=col).value == _pl.NOT_COUNTED_CELL:
                        wf.cell(row=wf.max_row, column=col).font = Font(bold=True, color="8A1C1C")
        for note in _pl.floor_notes(p, k):
            wf.append([note])
            for col in range(1, len(floors) + 3):
                wf.cell(row=wf.max_row, column=col).fill = amber_fill
            wf.cell(row=wf.max_row, column=1).font = Font(bold=True, color="5C3900")
    wf.column_dimensions["A"].width = 58
    for i in range(len(floors) + 1):
        wf.column_dimensions[chr(66 + i)].width = 16

    if not picked or picked.walls:
        _write_walls(wb, takeoff, only, banner, head, picked.floors if picked else ())

    wn = wb.create_sheet(NOT_CHECKED_SHEET)
    nc = [n for n in p.not_checked if n.in_set(only)]
    wn.append([f"Not checked ({_pl.left_out_count(nc)})"])
    wn["A1"].font = Font(bold=True, size=16)
    wn.append(["These are NOT in the numbers on the first sheet. Please check them by hand on the drawings." if _pl.left_out_count(nc) or not nc
               else "Nothing here is missing from the numbers on the first sheet."])
    wn.cell(row=wn.max_row, column=1).font = Font(bold=True, color="7A1818")
    head(wn, ["Drawings", "Trade", "How many", "Why"])
    named = [n for n in nc if n.kind == "named"]
    for n in [n for n in nc if n.kind != "named"] + [None] * bool(named) + named:
        if n is None:
            wn.append([])
            wn.append([_pl.NAMED_TITLE])
            wn.cell(row=wn.max_row, column=1).font = Font(bold=True)
            continue
        wn.append([n.sets_said(), n.trade, n.count if n.kind == "gap" else None, n.what])
    more = [n for n in p.may_be_more() if n.in_set(only)]
    if more:
        wn.append([])
        wn.append([f"{_pl.MORE_TITLE} ({len(more)})"])
        wn.cell(row=wn.max_row, column=1).font = Font(bold=True, size=16)
        wn.append([_pl.MORE_INTRO])
        head(wn, ["Drawings", "Trade", "", "What"])
        for n in more:
            wn.append([n.sets_said(), n.trade, None, n.what])
    for col, w in zip("ABCD", (24, 26, 10, 80)):
        wn.column_dimensions[col].width = w


WALLS_SHEET = "Walls by floor"
_WALL_PIECE_COLUMNS = ("Floor", "Sheet", "What", "Length (feet)", "Why / who", "Wall type", "Where on the sheet (x, y)")


def _write_walls(wb, takeoff: "Takeoff", only: Optional[str], banner, head, on: Sequence[str] = ()) -> None:
    """The wall result (lib.plan_wall_confirm.takeoff), as the screen says it: one line per floor, then every piece
    counted, still open and left out, with its length."""
    from openpyxl.styles import Alignment, Font
    from lib import plan_takeoff_plain as _pl
    floors = _pl.wall_floors(takeoff, only, on)
    if not floors:
        return
    ws = wb.create_sheet(WALLS_SHEET)
    ws.append(["Walls, floor by floor"])
    ws["A1"].font = Font(bold=True, size=16)
    ws.append([_pl.WALLS_INTRO])
    head(ws, ["Floor", "Sheet", "Wall length (feet)", "Counted", "Still open", "Left out", "What this is",
              "Furring (in Counted, not in wall length)"])
    for label, f in floors:
        ws.append([label, f["sheet"], f["lf_total"], round(f["counted_lf"], 2), round(f["open_lf"], 2),
                   round(f["excluded_lf"], 2), _pl.wall_words(f),
                   # furring is counted and is not wall length: its own column, so Counted = wall length + furring
                   round(sum(e["lf"] for e in f["counted"] if e.get("type") == "furring" and e.get("material") == "framed"), 2)])
        ws.cell(row=ws.max_row, column=7).alignment = Alignment(wrap_text=True, vertical="top")
    ws.append([])
    head(ws, list(_WALL_PIECE_COLUMNS))
    for label, f in floors:
        for what, entries in (("left out", f["excluded"]), ("still open", f["open"]), ("counted", f["counted"])):
            for e in entries:
                why = e.get("why") or (f"confirmed by {e['by']}" if e.get("by") else "read from the drawings")
                why += "".join("; " + e[k] for k in ("check", "marked") if e.get(k))
                made = {"concrete": "concrete wall", "block": "block wall (CMU)",
                        "conflict": "the drawing and the legend disagree"}.get(e.get("material"))
                if made:
                    why = "; ".join(x for x in (made, e.get("note"), why) if x)
                ws.append([label, f["sheet"], what, round(e["lf"], 2), why, e["type"], f"{e['at'][0]}, {e['at'][1]}"])
    for col, w in zip("ABCDEFGH", (30, 14, 18, 16, 60, 14, 80, 36)):
        ws.column_dimensions[col].width = w


def write(takeoff: Takeoff, *, project_name: str = "", generated: str = "",
          code_sha: str = "", only: Optional[str] = None, not_counted: Sequence[Dict[str, Any]] = (), picked=None) -> bytes:
    """The .xlsx: "Takeoff" first (plain words), then every detailed
    sheet, "Details - <trade>", with the refused sheet last. `only` cuts the
    file to one drawing set ("filed" or "latest"). `picked` (lib.plan_takeoff_pick) cuts it to some trades and floors: then the
    plain sheets only, for whoever orders that trade."""
    from lib import plan_takeoff_plain as _pl
    takeoff = _pl.only_set(takeoff, only)
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    bold = Font(bold=True)
    head = (f"Takeoff - {project_name}" if project_name else "Takeoff")
    note = ("Every number here was read from the drawings or checked by a person. What could not be finished is on "
            f"the '{details(REFUSED_SHEET)}' sheet with its reason. Drawing sets are never added together.")
    meta = f"Made on {generated}" if generated else ""

    def sheet(ws, columns, rows):
        ws.append([head])
        ws["A1"].font = Font(bold=True, size=13)
        ws.append([note])
        ws.append([meta])
        ws.append(list(columns))
        for c in range(1, len(columns) + 1):
            ws.cell(row=4, column=c).font = bold
        for r in rows:
            ws.append(list(r))
        if not rows:
            ws.append(["None found."])
        ws.freeze_panes = "A5"
        for i, col in enumerate(columns, 1):
            width = max([len(str(col))] + [len(str(r[i - 1] or "")) for r in rows] or [10])
            ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), 60)

    _write_plain(wb, takeoff, project_name, generated, only, picked)
    trades = takeoff.by_trade()
    for trade in [] if picked else list(TRADES) + [t for t in trades if t not in TRADES]:
        ws = wb.create_sheet()
        ws.title = details(trade)
        sheet(ws, _COLUMNS + (("How many of each size", "Door numbers") if any(ln.numbers for ln in trades.get(trade, [])) else ()), [
            (ln.item, f"{ln.tag}, {ln.size}" if ln.size else ln.tag, ln.scope, ln.level,
             int(ln.qty) if ln.qty is not None and float(ln.qty).is_integer() else ln.qty,
             ln.unit, ln.set_label, ln.sheets, ln.source, ln.check, ln.sentence,
             *((ln.sizes, ln.numbers) if any(x.numbers for x in trades.get(trade, [])) else ()))
            for ln in trades.get(trade, [])])
    tr = None if picked else takeoff.trades
    extra_refused: List[tuple] = []
    if tr is not None:
        from lib import plan_takeoff_trades as _tt
        for t in _tt.TRADE_SHEETS:
            ws = wb.create_sheet(details(t))
            sheet(ws, _TRADE_COLUMNS, [
                (l.item, l.detail, l.basis, l.level, l.sheet, l.track, _num(l.qty), l.unit, l.status,
                 l.method, l.source, l.evidence, l.note) for l in tr.lines if l.trade == t])
        ws = wb.create_sheet(details(TOTALS_SHEET))
        sheet(ws, _TOTAL_COLUMNS, [
            (t.trade, t.item, t.basis, t.track, _num(t.qty), t.unit, t.parts, t.missing or "nothing withheld")
            for t in tr.totals])
        ws = wb.create_sheet(details(OPENINGS_SHEET))
        sheet(ws, _OPENING_COLUMNS, [
            (o.sheet, o.track, o.tag, o.kind, "matched" if o.matched else "not matched", o.wall,
             o.width_ft, o.note) for o in tr.openings])
        extra_refused = [(l.trade, l.item, l.detail, l.basis, l.level, l.track, l.sheet, l.source,
                          l.reason + (f" [{l.evidence}]" if l.evidence else "")) for l in tr.refused
                         if l.status not in (_tt.CHECK, _tt.SETTLED)]
        look = [(l.item, l.detail, l.level, l.sheet, l.track, l.reason) for l in tr.refused if l.status == _tt.CHECK]
        if look:
            sheet(wb.create_sheet(details(CHECK_SHEET)), ("Item", "Mark", "Level", "Sheets", "Set", "What to check (it is counted)"), look)
        done = [(l.item, l.level, l.sheet, l.track, l.reason) for l in tr.refused if l.status == _tt.SETTLED]
        if done:
            sheet(wb.create_sheet(details(SETTLED_SHEET)), ("Item", "Level", "Sheets", "Set", "What it is, and where"), done)
    # NOT SILENT: the places left out without asking, the same list the questions screen reads (plan_sheet_check.not_counted)
    left_out = [r for r in not_counted if only is None or ("filed" if r.get("track", "filed") == "filed" else "latest") == only]
    if left_out and (not picked or not picked.jobs or "doors" in picked.jobs):
        ws = wb.create_sheet(NOT_COUNTED_SHEET)
        sheet(ws, _NOT_COUNTED_COLUMNS, [
            (r.get("floor"), r.get("sheet"), r.get("place"), r.get("mark"), r.get("why"),
             "A person said it is a door or window: counted" if r.get("counted") else "Not counted",
             "Filed set" if r.get("track", "filed") == "filed" else "Latest set") for r in left_out])
    if not picked:
        ws = wb.create_sheet(details(REFUSED_SHEET))
        sheet(ws, _REFUSED_COLUMNS, [
            (ln.trade, ln.item, ln.tag, ln.scope, ln.level, ln.set_label, ln.sheets,
             ln.source, ln.reason) for ln in takeoff.refused if not ln.counted] + extra_refused)
    _W.clean_workbook(wb, code_sha, keep=[project_name])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
