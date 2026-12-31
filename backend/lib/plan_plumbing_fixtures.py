"""THE PLUMBING TRADE OF THE TAKEOFF: fixtures per floor, water heaters, roof drains.

    run_plumbing(tracks, open_page) -> {"rows": [...], "summary": {...}}

Modelled on lib.plan_light_fixtures (a tag in the page's own text, counted per
drawing), but a plumbing tag sits beside a fixture on a leader, not on top of
it, so the drawn-symbol test that fits a light fixture does not fit a toilet.
What stands in its place is a SECOND, INDEPENDENT SOURCE for every count. A
count with no second source that agrees is refused, by name, with the numbers.

WHAT IS COUNTED AND HOW
  * FIXTURES: the tags the plumbing plans print in their text - WC, LAV, BT,
    KS (and SH, UR, DF, SS, MS, counted the same way when a set prints them).
    Only LAV is defined in a plumbing legend; WC, BT and KS are not, so the
    line says its basis: the count is of printed tags, and their meaning rests
    on the fixture drawn beside each. W/D is a washer-dryer hook-up and is
    never a fixture here.
  * WATER HEATERS: the tags of the set's own WATER HEATER SCHEDULE (DWH-1,
    DST-1 ...), counted on the plans. The schedule is read off the page's
    words by geometry (tag column, REQ'D / QTY column, same row) - never from
    the stored schedule table, which a rotated sheet stores garbled.
  * ROOF DRAINS: C.F.R.D / RD and O.D tags. A numbered RD-1, RD-2 is another
    lane's roof drain (lib.plan_takeoff_export, schedule rows) and is never
    counted here: two counts of one drain are one too many.

PER DRAWING, NEVER PER SHEET. A sheet may hold several drawings (Legion's
P-301: "1ST FLOOR PLAN" and "2ND&3RD FLOOR PLANS"). Each tag belongs to the
drawing whose printed title is below it in its column, and the floors are that
title's, by lib.plan_sheet_roles.title_levels - the code the door and window
counts use. One drawing titled for several floors (a typical plan) is counted
once per floor it names, labelled typical (operator ruling 2026-12-17). Never
by sheet number, and never by which drawings "belong" to the set: every page
the track holds is read, and a drawing is never dropped.

A FLOOR DRAWN TWICE UNDER ONE TITLE (every plumbing sheet of 588 Thomas Boyland's
owner set draws the floor twice) is not summed. When the copies print the same
tags the floor is counted once and the line says so; when they differ, neither
is stated.

THE SECOND SOURCES
  * bathrooms (WC, LAV, BT): the BATHROOM labels the architectural plans of the
    same set print, floor by floor (Baily: 2, 21, 21, 20, 20 against 2, 21,
    21, 20, 20 tags). KS: KITCHEN labels, where no riser says it.
  * the RISER DIAGRAMS of the same set, when they print the tags (Legion's
    P-501 and P-502 print WC 24, LAV 24, BT 23, KS 14 - the plans' totals):
    the building total. EACH DIAGRAM IS ITS OWN COUNT, by its printed title: one
    sheet that draws the water risers over the sanitary ones prints every
    fixture twice, and its tags are never added up as one number. Two diagrams
    that disagree with each other, or one that disagrees with the plans, state
    neither. A sheet of several diagrams whose titles cannot be read is not used.
  * NO RISER IS COMPARED WHILE A FLOOR'S SHEET IS MISSING: the riser is the
    whole building and the plans read are not. The missing floor is named.
  * water heaters: the schedule's quantity.
  * roof drains: the drawn drain symbol between the tags (one symbol, one
    C.F.R.D and one O.D).
A label count that differs from a tag count does not DISPROVE the tags (a
bathroom may have a shower, not a tub), it just does not confirm them; only a
riser sheet or a schedule that disagrees makes a conflict. Unconfirmed is
refused, with both numbers.

REFUSED, NEVER GUESSED: a set whose plumbing plans print no fixture tag in
their text (588's filed PL set: the marks are not text, or are not there); a
set whose marks are product marks (P1, P2, ...) rather than fixture names; a
tag on a drawing whose title cannot be read; a count no second source backs.

Pure: no database, no network. A pass writes the rows to COLLECTION
(server._write_plumbing_rows); the takeoff reads them back through the same
constant (server._plumbing_evidence) and lib.plan_takeoff_export builds its
"Plumbing" lines from them. Nothing here reads the chat gate: the basis is
not a COUNTING_BASES entry and plan_search never names this module.
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_light_fixtures import TWICE_PT, _h_rules, in_table_row
from lib.plan_sheet_roles import title_levels

#: Rows a pass stores (their own collection: no plan record, so search never returns them).
COLLECTION = "plan_plumbing_counts"
RECORD_TYPE = "plumbing_count"
ROW_VERSION = 1
#: How the count was made. NOT in plan_search.COUNTING_BASES.
COUNT_BASIS = "plumbing_tag"
#: The takeoff trade these rows are listed under.
TRADE = "Plumbing"

#: What a count of tags can be, and the independent source that may back it.
#: `bath` / `kitchen`: the room label the architectural plans print.
FIXTURES: "OrderedDict[str, Dict[str, str]]" = OrderedDict([
    ("WC", {"item": "Water closet (toilet)", "rooms": "BATHROOM"}),
    ("LAV", {"item": "Lavatory (bathroom sink)", "rooms": "BATHROOM"}),
    ("BT", {"item": "Bathtub", "rooms": "BATHROOM"}),
    ("KS", {"item": "Kitchen sink", "rooms": "KITCHEN"}),
    ("SH", {"item": "Shower", "rooms": ""}),
    ("UR", {"item": "Urinal", "rooms": ""}),
    ("DF", {"item": "Drinking fountain", "rooms": ""}),
    ("SS", {"item": "Service sink", "rooms": ""}),
    ("MS", {"item": "Mop sink", "rooms": ""}),
])
#: Printed on the plans beside fixtures and never a fixture count.
NOT_FIXTURES = {"W/D": "washer-dryer hook-up", "WD": "washer-dryer hook-up"}

#: other plumbing tags of a plan, by their letters (dots and slashes dropped): counted only when a riser diagram prints
#: the same number, else listed by name with both numbers. `riser`: the letters a riser diagram uses for the same thing
OTHERS: "OrderedDict[str, Dict[str, str]]" = OrderedDict([
    ("SK", {"item": "Sink"}),
    ("FD", {"item": "Floor drain"}),
    ("AD", {"item": "Area drain"}),
    ("HB", {"item": "Hose bibb"}),
    ("WD", {"item": "Washer-dryer hook-up"}),
    ("VTR", {"item": "Vent through the roof"}),
    ("SCUPPER", {"item": "Scupper"}),
])

#: roof drain tags by their letters (dots and slashes dropped). RD-1 is NOT here: it is another lane's.
DRAINS: "OrderedDict[str, str]" = OrderedDict([
    ("CFRD", "Roof drain, controlled-flow (C.F.R.D)"),
    ("RD", "Roof drain (RD)"),
    ("OD", "Roof overflow drain (O.D)"),
])
HEATER_ITEM = "Water heater or tank"
PUMP_ITEM = "Pump"

#: The words a basis line says, per mark: what is counted and what the letters rest on.
BASIS = {
    "WC": "counted from the printed WC tags; the plumbing legend does not define WC, so its meaning rests on the fixture drawn beside each tag",
    "LAV": "counted from the printed LAV tags (the plumbing legend defines LAV as lavatory)",
    "BT": "counted from the printed BT tags; the plumbing legend does not define BT, so its meaning rests on the drawn tub symbol beside each tag",
    "KS": "counted from the printed KS tags; the plumbing legend does not define KS, so its meaning rests on the fixture drawn beside each tag",
}
_DEFAULT_BASIS = "counted from the printed tags; the plumbing legend does not define this mark, so its meaning rests on the fixture drawn beside it"
PLACEMENT = "placement not proven"

#: a title row is at least this many times the page's median word height: a note that says
#: "SEE 2ND FLOOR PLAN" is small print, a drawing's title is not
TITLE_H_FACTOR = 1.2
#: a drawn drain symbol is this many tag text heights from the tag at most
DRAIN_REACH = 2.0
#: two drawn cells this close (pt) are one drain symbol: Legion's RD and OD circles sit 4.7 pt apart in one
#: two-cell body 6.4 pt across each, and no other drain symbol of the sets is near another
TOUCH_PT = 5.5
#: product marks (P1, P-2) a set prints instead of fixture names, at least this many
SPEC_MIN = 4
_SPEC = re.compile(r"^P-?\d$")

NO_TAGS = ("the plumbing plans ({sheets}) print no fixture tag (WC, LAV, BT, KS) in their text, "
           "so no fixture is counted from them")
#: the status of a row that says a sheet was read and nothing is counted from it, and why
NOTHING = "nothing"
NO_TAG = "it prints no fixture tag, so no fixture is counted from it"
NO_TITLE = "its fixture tags stand under no drawing title that says which one floor it is, so no fixture is counted from it"
_TITLE_NOT = re.compile(r"KEY\s+PLAN|\bSITE\b|\bRCP\b|REFLECTED|CEILING|RISER|ENLARGED|DEMOLITION|"
                        r"\bDETAIL|SECTION|ELEVATION|SCHEMATIC|\bDIAGRAM", re.I)


def norm_mark(s: Any) -> str:
    """A printed mark as letters and digits: C.F.R.D = CFRD, O.D = OD."""
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def level_name(lv: str) -> str:
    """"2" -> "2nd floor"; "roof" -> "roof". Read back by plan_takeoff_plain.floor_key."""
    if str(lv).isdigit():
        n = int(lv)
        suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
        return f"{n}{suf} floor"
    return str(lv)


def _lv_order(lv: str):
    return (0, int(lv), "") if str(lv).isdigit() else (1, 0, str(lv))


def _n(n: int, one: str, many: str = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def floors_words(levels: Iterable[str]) -> str:
    """"floors 5, 6 and 7", "floor 2", "the roof"."""
    ls = sorted(set(levels), key=_lv_order)
    nums = [l for l in ls if str(l).isdigit()]
    out = []
    if nums:
        out.append(("floor " if len(nums) == 1 else "floors ") + (nums[0] if len(nums) == 1 else
                   ", ".join(nums[:-1]) + " and " + nums[-1]))
    out += [("the " + l) for l in ls if not str(l).isdigit()]
    return " and ".join(out)


# ══════════════════════════════════════════════════════════════════════════
# Which pages, and the drawings on them
# ══════════════════════════════════════════════════════════════════════════

def _title_sources(p: Dict[str, Any]) -> List[List[str]]:
    """What each place of the sheet and its drawing list says its title is; a list of captions is one place."""
    src = (p.get("title_read") or {}).get("sources") if isinstance(p.get("title_read"), dict) else None
    out = []
    for v in (src or {}).values():
        ts = [str(t) for t in (v if isinstance(v, (list, tuple)) else [v]) if t and str(t) != "None"]
        if ts:
            out.append(ts)
    return out


def with_title_sources(by_track, tracks):
    """The pass's page rows, each with what its index row says its title was read from (`title_read`): without it a sheet whose
    titles are worded two ways has no title here at all, and its floor is missing from the building."""
    said = {str(q.get("_id") or q.get("page_id")): q.get("title_read") for _t, qs in tracks for q in qs}
    return [(t, [dict(p, title_read=p.get("title_read") or said.get(str(p.get("page_id")))) for p in ps]) for t, ps in by_track]


def agreed_title(p: Dict[str, Any]) -> str:
    """The title of a sheet whose title did not settle because its places WORD it differently ("4TH FLOOR AND ROOF PLAN",
    "4TH & ROOF PLANS"), when every one of them is a floor plan's and at least two name the same floors; "" otherwise. A
    place whose floors cannot be told says nothing, unless it prints a number that is none of them. Which floor a tag is
    on is still each drawing's own printed title."""
    srcs = _title_sources(p)
    if not srcs or any(_TITLE_NOT.search(t) or not re.search(r"\bPLANS?\b", t, re.I) for ts in srcs for t in ts):
        return ""
    floors = [frozenset(lv for t in ts for lv in title_levels(t)) for ts in srcs]
    told = [f for f in floors if f]
    if len(told) < 2 or len(set(told)) != 1:
        return ""
    if any(set(re.findall(r"\d+", " ".join(ts))) - told[0] for ts, f in zip(srcs, floors) if not f):
        return ""
    return next((ts[0] for ts, f in zip(srcs, floors) if f and len(ts) == 1), "")


def sheet_kind(p: Dict[str, Any]) -> Optional[str]:
    """"plan" | "riser" | "schedule" | None for one page row of the glyph pass.
    A plumbing sheet is one numbered P-xxx or titled PLUMBING; a plan has PLAN
    in its title; the level is the DRAWING's, read on the sheet."""
    from lib import plan_sheet_kind as K
    from lib.plan_sheet_roles import title_levels
    title = str(p.get("sheet_title") or "")
    if title in ("", "None") and K.is_discipline(p, "P"):
        title = agreed_title(p)
        p = dict(p, sheet_title=title)
    plumbing = K.is_discipline(p, "P") or bool(re.search(r"PLUMBING", title, re.I))
    if not plumbing or not title or title == "None":
        return None
    if re.search(r"\bRISER", title, re.I):
        return "riser"
    # "2ND FLOOR PLUMBING PLAN & DETAILS" is the floor's plan: what else is on it is told apart by the drawings' titles
    a_floor = K.is_plumbing_plan(p) and bool(title_levels(title))
    seen = re.sub(r"\b(DETAILS?|SECTIONS?|ELEVATIONS?)\b", " ", title, flags=re.I) if a_floor else title
    if (a_floor or re.search(r"\bPLANS?\b", title, re.I)) and not _TITLE_NOT.search(seen):
        from lib.plan_sheet_ledger import purpose_of
        return None if K.part_why(p) or purpose_of(title) else "plan"      # part of a floor, or a demolition plan, is never counted as the floor
    if re.search(r"SCHEDULE|DETAIL", title, re.I):
        return "schedule"
    return None


def why_nothing(p: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> Optional[str]:
    """Why the last reading counted nothing from this sheet, by the rows the pass itself wrote; None when a count cites the sheet."""
    if not rows:
        return "its fixtures are not read yet"
    def at(x):
        return str(x.get("file_id") or x.get("file_name")), int(x.get("page_number") or 0)
    here = [r for r in rows if any(at(x) == at(p) for x in r.get("places") or [] if isinstance(x, dict))]
    if any(r.get("status") == "counted" for r in here):
        return None
    said = next((str(r.get("refused")) for r in here if r.get("status") == NOTHING), None)
    if said:
        return said
    whys = " ".join(str(r.get("refused") or "") for r in here)
    if "product marks" in whys:
        return "it marks the fixtures P1, P2 and not by name (WC, LAV), so no fixture is counted from it"
    if "print no fixture tag" in whys:
        return NO_TAG
    if "could not be read" in whys:
        return "it could not be read for its fixtures, so none is counted from it"
    return "the last reading counted no fixture from it"


def is_arch_plan(p: Dict[str, Any]) -> bool:
    """An architectural floor plan: A-numbered and titled as a plan (the floors are each drawing's own title)."""
    num = str(p.get("sheet_number") or "").strip().upper()
    title = str(p.get("sheet_title") or "")
    return (num.startswith("A") and bool(re.search(r"\bPLANS?\b", title, re.I))
            and not _TITLE_NOT.search(title) and not re.search(r"\bADA\b|ACCESS", title, re.I)
            and not re.search(r"PLUMBING", title, re.I))


def _rows(words) -> List[List[Tuple]]:
    ws = [w for w in words if w[5] == "ltr"]
    lines: Dict[int, List] = defaultdict(list)
    for w in ws:
        lines[round(w[4])].append(w)
    rows = []
    for line in lines.values():
        line.sort(key=lambda w: w[1])
        cur = [line[0]]
        for w in line[1:]:
            if w[1] - cur[-1][3] > 3 * max(w[4] - w[2], 1.0):
                rows.append(cur)
                cur = [w]
            else:
                cur.append(w)
        rows.append(cur)
    return rows


def drawing_titles(words, title_edge: Optional[float] = None, plan_word: bool = True) -> List[Dict[str, Any]]:
    """[{title, levels, x0, y}] - each floor drawing's printed title: a short
    line ending in PLAN or PLANS that names a level ("1ST FLOOR PLAN",
    "2ND&3RD FLOOR PLANS", "PENTHOUSE PLAN", "PLUMBING - ROOF PLAN"), in print
    larger than the sheet's notes, left of the title block. `plan_word=False`
    (an architectural sheet, whose drawing is titled "2ND FLOOR" over its scale)
    takes any short line in that print that names a level."""
    ws = [w for w in words if w[5] == "ltr" and (title_edge is None or (w[1] + w[3]) / 2 <= title_edge)]
    if not ws:
        return []
    hs = sorted(w[4] - w[2] for w in ws)
    med = hs[len(hs) // 2]
    out = []
    for r in _rows(ws):
        txt = " ".join(w[0] for w in r).upper()
        if len(r) > (10 if plan_word else 7) or _TITLE_NOT.search(txt) or (
                plan_word and not re.search(r"\bPLANS?\s*$", txt)):
            continue
        h = max(w[4] - w[2] for w in r)
        if h < TITLE_H_FACTOR * med:
            continue
        lv = title_levels(txt)
        if not lv:
            continue
        out.append({"title": txt, "levels": lv, "x0": r[0][1], "cx": (r[0][1] + r[-1][3]) / 2,
                    "y": min(w[2] for w in r)})
    return out


#: a word between two long rules is a table's entry only when that pair of rules is one of at least this
#: many of the same extent stacked within TABLE_REACH_PT (a table's row lines): the two lines of a thin
#: wall are a pair, not a table, and a tag between them is still a tag
TABLE_RULES = 3
TABLE_REACH_PT = 90.0


def _in_table(w, rules) -> bool:
    if not in_table_row(w, rules):
        return False
    cy = (w[2] + w[4]) / 2
    # the rules that bound this word: the extents of the long rules just above and below it
    h = max(w[4] - w[2], 1.0)
    near = [r for r in rules if r[0] <= w[1] + 0.5 and r[1] >= w[3] - 0.5 and abs(r[2] - cy) <= TABLE_REACH_PT
            and r[1] - r[0] >= 3.0 * max(w[3] - w[1], h)]
    for a, b, _y in near:
        same = [r for r in near if abs(r[0] - a) <= 2.0 and abs(r[1] - b) <= 2.0]
        if len(same) >= TABLE_RULES:
            return True
    return False


#: the word a legend row prints right after a fixture's mark ("WC  WATER CLOSET", "LAV - LAVATORY"):
#: a mark followed at once by one of them is a legend entry and not a fixture on the plan. (A room label
#: or a pipe note in the same row, further along, is not.)
_LEGEND_NEXT = re.compile(r"^[-=:]?(WATER|LAVATORY|LAVATORIES|BATHTUB|SHOWER|URINAL|SERVICE|MOP|DRINKING|TOILET|KITCHEN|"
                          r"ROOF|OVERFLOW)$", re.I)
LEGEND_GAP_PT = 30.0


def _legend_row(w, words) -> bool:
    h = max(w[4] - w[2], 1.0)
    cy = (w[2] + w[4]) / 2
    right = [v for v in words if v is not w and v[5] == "ltr" and abs((v[2] + v[4]) / 2 - cy) <= 0.5 * h
             and 0 <= v[1] - w[3] <= LEGEND_GAP_PT]
    return bool(right) and bool(_LEGEND_NEXT.match(min(right, key=lambda v: v[1])[0]))


def _tag_words(words, rules, title_edge, wanted: Callable[[str], bool], legend: bool = False) -> List[Dict[str, Any]]:
    """Every word of the page that `wanted` takes, outside any table row and left of the title block, a
    tag printed twice at one place (an xref drawn twice) kept once."""
    out: List[Dict[str, Any]] = []
    for w in words:
        k = norm_mark(w[0])
        if not k or not wanted(w[0]) or w[0].strip() != w[0]:
            continue
        if title_edge is not None and (w[1] + w[3]) / 2 > title_edge:
            continue
        if any(o["mark"] == k and all(abs(a - b) <= TWICE_PT for a, b in zip(o["box"], w[1:5])) for o in out):
            continue
        if _legend_row(w, words) if legend else _in_table(w, rules):
            continue
        out.append({"mark": k, "printed": w[0], "box": (w[1], w[2], w[3], w[4]),
                    "h": max(w[4] - w[2], w[3] - w[1]) if w[5] in ("ttb", "btt") else w[4] - w[2]})
    return out


#: the title block's left edge sits this far (pt) left of the first "DRAWN" word of its right-hand column
TITLE_EDGE_MARGIN = 8.0


def _title_edge(page) -> Optional[float]:
    """The x the title block starts at. Read from the page's WORDS (the column of "DRAWN / SCALE / DATE"
    in the right quarter of the sheet) - the page's drawings, which the old read used, cost 3 s a sheet
    to parse and this step reads 25. Measured against the drawing read: Baily P 2303.8 vs 2304.0, Baily A
    2419.8 vs 2421.0, Legion P 2278.8 vs 2279.0. A sheet with no such word falls back to the drawing read."""
    try:
        xs = [w[1] for w in page.directed_word_boxes if w[5] == "ltr" and w[0].upper() == "DRAWN"
              and w[1] > 0.7 * page.width]
        if xs:
            return min(xs) - TITLE_EDGE_MARGIN
    except Exception:
        pass
    try:
        from lib import plan_cells as pc
        from lib.plan_sheet import display_segments
        return pc.title_block_edge(display_segments(page), page.width, page.height)
    except Exception:
        return None


#: a drawing's title is under its drawing; across, a title this far (pt) counts half as much as down
ACROSS_WEIGHT = 0.5


def title_below(box: Tuple[float, float, float, float], titles: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The drawing a point belongs to: the title BELOW it that is nearest, down first and across at half
    weight (a title sits under its drawing, not under the point). A tag with no title below it is under
    no drawing. (lib.plan_light_fixtures.title_for needs the tag at or right of the title's left edge;
    a plumbing plan's title sits mid-drawing, so tags to its left would be dropped.)"""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    below = [t for t in titles if t["y"] > cy]
    if not below:
        return None
    return min(below, key=lambda t: (t["y"] - cy) + ACROSS_WEIGHT * abs(t.get("cx", t["x0"]) - cx))


def _two_kinds_of_floor(levels: Sequence[str]) -> bool:
    """One drawing title naming a numbered floor AND another level ("CELLAR & 1ST FLOOR"): not a typical plan, so its tags
    are never counted once per floor, and which of the two a tag is on is not known."""
    return len({str(lv).isdigit() for lv in levels}) > 1


def _drawings_of(tags: List[Dict[str, Any]], titles: Sequence[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    """{title index: {"title", "levels", "marks": Counter, "tags": [...]}} - every tag put under the
    drawing whose title is below it in its column; a tag under none is {-1: ...}."""
    got: Dict[int, Dict[str, Any]] = {}
    index = {id(t): i for i, t in enumerate(titles)}
    for t in tags:
        tt = title_below(t["box"], titles)
        i = index[id(tt)] if tt is not None else -1
        d = got.setdefault(i, {"title": tt["title"] if tt else None, "levels": list(tt["levels"]) if tt else [],
                               "marks": Counter(), "tags": [], "at": (tt["cx"], tt["y"]) if tt else None})
        d["marks"][t["mark"]] += 1
        d["tags"].append(t)
    return got


# ══════════════════════════════════════════════════════════════════════════
# The water heater schedule, read by geometry
# ══════════════════════════════════════════════════════════════════════════

_QTY_HEAD = ("REQ'D", "REQD", "REQ.", "QTY", "QTY.", "QUANTITY", "NO.REQ'D")
_HEATER_TAG = re.compile(r"^[A-Z]{2,4}-?\d{1,2}[A-Z]?$")


def heater_schedule(words) -> Dict[str, Any]:
    """{"tags": {tag: qty or None}, "rows": {tag: what the row says}} from the page's words, or
    {"tags": {}} when no WATER HEATER SCHEDULE is on it. The title, then the quantity column
    (a REQ'D / QTY header under it), then the tag column (words shaped DWH-1 / DST-1 down the
    left), each tag's quantity the one integer in its row under the quantity header."""
    ws = [w for w in words if w[5] == "ltr"]
    cy = lambda w: (w[2] + w[4]) / 2
    cx = lambda w: (w[1] + w[3]) / 2
    for h in (w for w in ws if w[0].upper() == "HEATER"):
        sch = [w for w in ws if w[0].upper() == "SCHEDULE" and abs(cy(w) - cy(h)) <= 3 and 0 < w[1] - h[3] < 20]
        wat = [w for w in ws if w[0].upper() == "WATER" and abs(cy(w) - cy(h)) <= 3 and 0 < h[1] - w[3] < 20]
        if not sch or not wat:
            continue
        tcx = (wat[0][1] + sch[0][3]) / 2
        ty = h[4]
        heads = [w for w in ws if w[0].upper() in _QTY_HEAD and 0 < w[2] - ty < 160 and abs(cx(w) - tcx) < 700]
        if not heads:
            continue
        qh = min(heads, key=lambda w: w[2])
        qx = cx(qh)
        note = [w for w in ws if w[0].upper().startswith("NOTE") and w[2] > qh[4] and abs(cx(w) - tcx) < 700]
        floor_y = min([w[2] for w in note] + [qh[4] + 420])
        cands = [w for w in ws if _HEATER_TAG.match(w[0]) and qh[4] < w[2] < floor_y and cx(w) < qx - 40
                 and qx - cx(w) < 520]
        if not cands:
            continue
        # the tag column: the x most of them share
        col = Counter(round(w[1] / 12) for w in cands).most_common(1)[0][0]
        cands = [w for w in cands if abs(round(w[1] / 12) - col) <= 1]
        tags: Dict[str, Optional[int]] = {}
        rows: Dict[str, str] = {}
        said: Dict[str, List[Optional[int]]] = defaultdict(list)
        table: Dict[str, str] = {}
        # another schedule printed under this one ("PUMP SCHEDULE") is its own table: its rows are said to be its
        under = sorted(((w[2], _title_words(ws, w)) for w in ws if w[0].upper() == "SCHEDULE" and qh[4] < w[2] < floor_y
                        and abs(cx(w) - tcx) < 700))
        for w in sorted(cands, key=lambda w: w[2]):
            hh = max(w[4] - w[2], 6.0)
            cell = [v for v in ws if abs(cy(v) - cy(w)) <= 0.8 * hh and abs(cx(v) - qx) <= 18 and re.fullmatch(r"\d+", v[0])]
            tags[w[0]] = int(cell[0][0]) if len(cell) == 1 else None
            said[w[0]].append(tags[w[0]])
            table[w[0]] = next((t for y, t in reversed(under) if y < w[2]), "water heater schedule")
            line = [v[0] for v in sorted(ws, key=lambda v: v[1]) if abs(cy(v) - cy(w)) <= 0.8 * hh and v[1] > w[3]
                    and v[1] < qx - 30]
            rows[w[0]] = " ".join(line)
        return {"tags": tags, "rows": rows, "title": f"WATER HEATER SCHEDULE", "table": table,
                "twice": {t: q for t, q in said.items() if len(q) > 1}}
    return {"tags": {}, "rows": {}}


def _title_words(ws, w) -> str:
    """"pump schedule" - the words of a table's title that ends with the word SCHEDULE at `w`."""
    line, x = [w[0]], w[1]
    for v in sorted((v for v in ws if v is not w and abs((v[2] + v[4]) - (w[2] + w[4])) <= 6 and v[3] <= w[1] + 1),
                    key=lambda v: -v[3]):
        if x - v[3] > 20 or len(line) > 4:
            break
        line.append(v[0])
        x = v[1]
    return " ".join(reversed(line)).lower()


# ══════════════════════════════════════════════════════════════════════════
# One plan sheet, and the sheets that back it
# ══════════════════════════════════════════════════════════════════════════

def _is_drain(w: str) -> bool:
    return norm_mark(w) in DRAINS and not re.search(r"\d", norm_mark(w))


def _is_fixture(w: str) -> bool:
    return w.strip().upper() in FIXTURES


def _is_other(w: str) -> bool:
    return norm_mark(w) in OTHERS and w.strip().upper() == w.strip()


def _family(tags: Iterable[str]) -> set:
    """The letters a schedule's marks begin with (EWH of EWH-1): a plan's EWH-3 the schedule has no row for is still said."""
    return {re.match(r"[A-Z]+", norm_mark(t)).group(0) for t in tags if re.match(r"[A-Z]{3,}", norm_mark(t))}


def read_plan(page, heater_tags: Iterable[str] = ()) -> Dict[str, Any]:
    """One plumbing plan sheet: its drawings (title, floors, tag counts) and the tags that are under
    none. {"drawings": [{title, levels, marks, tags}], "orphans": Counter, "ignored": Counter,
    "spec": Counter, "words": n}."""
    words = list(page.directed_word_boxes)
    edge = _title_edge(page)
    rules: list = []        # the legend rule needs no drawing (_legend_row); the page's drawings are not parsed here
    heaters = {norm_mark(t) for t in heater_tags}
    kin = _family(heater_tags)
    want = lambda t: (_is_fixture(t) or _is_drain(t) or _is_other(t) or norm_mark(t) in heaters  # noqa: E731
                      or (bool(_HEATER_TAG.match(t)) and re.match(r"[A-Z]+", t).group(0) in kin))
    tags = _tag_words(words, rules, edge, want, legend=True)
    titles = drawing_titles(words, edge)
    got = _drawings_of(tags, titles)
    ignored = Counter(w[0].upper() for w in words if w[0].upper() in NOT_FIXTURES
                      and (edge is None or (w[1] + w[3]) / 2 <= edge))
    spec = Counter(w[0].upper().replace("-", "") for w in words if _SPEC.match(w[0].upper())
                   and (edge is None or (w[1] + w[3]) / 2 <= edge))
    orphans = got.pop(-1, None)
    for i in [i for i, d in got.items() if _two_kinds_of_floor(d["levels"])]:
        d = got.pop(i)
        orphans = orphans or {"marks": Counter()}
        orphans["marks"].update(d["marks"])
    return {"drawings": [dict(d, index=i) for i, d in sorted(got.items())],
            "orphans": orphans["marks"] if orphans else Counter(), "ignored": ignored, "spec": spec,
            "titles": titles, "edge": edge, "rules": rules, "words": words}


def room_labels(page, word: str) -> Dict[str, int]:
    """{level: how many times `word` (BATHROOM, KITCHEN) is printed in that drawing} on an
    architectural plan, by the drawing's own printed title."""
    words = list(page.directed_word_boxes)
    edge = _title_edge(page)
    rules: list = []        # the legend rule needs no drawing (_legend_row); the page's drawings are not parsed here
    tags = _tag_words(words, rules, edge, lambda t: t.strip().upper() == word, legend=True)
    titles = drawing_titles(words, edge, plan_word=False)
    out: Dict[str, int] = defaultdict(int)
    for d in _drawings_of(tags, titles).values():
        for lv in [] if _two_kinds_of_floor(d["levels"]) else d["levels"]:
            out[lv] += len(d["tags"])
    return dict(out)


#: a riser diagram's own title: "SANITARY RISER DIAGRAM", "DOMESTIC WATER RISER DIAGRAM PT. 1", "STORM RISER DIAGRAM (2 OF 6)"
_DIAGRAM = re.compile(r"^(?P<what>[A-Z][A-Z &,/\-]*?\s)?RISERS?(?:\s+DIAGRAMS?)?(?P<part>\s*(?:\(?(?:PT\.?|PART|SHEET)?\s*\d+(?:\s+OF\s+\d+)?\)?))?$")
#: the diagram a sheet's tags are under when its titles do not say
NO_DIAGRAM = ""


#: two floor labels stand in one column of a riser diagram when their left edges are this close (pt)
COLUMN_PT = 10.0
#: a tag this many text heights above its diagram's top floor label is still in it
ABOVE_TOP = 6.0


def _level_height(levels: Sequence[str]) -> Optional[float]:
    """Where a level stands in a building, to tell a column of floor labels going down from one that starts again."""
    if len(levels) != 1:
        return None
    lv = str(levels[0])
    return float(lv) if lv.isdigit() else {"subcellar": -2.0, "cellar": -1.0, "basement": -0.5, "mezzanine": None, "penthouse": 900.0,
                                           "roof": 1000.0, "bulkhead": 1001.0}.get(lv)


def _floor_columns(ws) -> List[Dict[str, float]]:
    """The columns of floor labels on a riser sheet ("ROOF", "4TH FLOOR", ... "CELLAR" down one left edge), one per diagram:
    a column that goes back UP is the next diagram's. [{x, top, bottom, h}], those of two labels or more."""
    labels = []
    for r in _rows(ws):
        txt = " ".join(w[0] for w in r).upper()
        if len(r) > 4 or re.search(r"\bPLANS?\b|RISER", txt):
            continue
        z = _level_height(title_levels(txt))
        if z is not None:
            labels.append((r[0][1], min(w[2] for w in r), z, max(w[4] - w[2] for w in r)))
    labels.sort()
    out: List[Dict[str, float]] = []
    left = list(labels)
    while left:
        x = left[0][0]
        col = sorted((q for q in left if q[0] - x <= COLUMN_PT), key=lambda q: q[1])
        left = [q for q in left if q[0] - x > COLUMN_PT]
        run = [col[0]]
        for q in col[1:] + [None]:
            if q is not None and q[2] < run[-1][2]:
                run.append(q)
                continue
            if len(run) > 1:
                out.append({"x": min(k[0] for k in run), "top": run[0][1], "bottom": run[-1][1], "h": run[0][3]})
            run = [q]
    return out


def riser_diagrams(page, marks: Iterable[str]) -> Dict[str, Any]:
    """{"diagrams": {title: {"marks": {mark: n}, "part": bool}}, "titled": n, "told": bool} of one riser sheet: how many times each
    tag is printed in each titled diagram, outside tables.

    WHICH DIAGRAM A TAG IS IN is told by the floor labels each diagram prints down its left side: the nearest column of them
    to the tag's left that spans its height, and the title under that column. A sheet of one title needs no telling. On a
    sheet of several, a tag no column holds, or columns that do not pair off with the titles, leave it untold: "told" is
    False and the sheet is not to be used - each fixture is on more than one of its diagrams."""
    words = list(page.directed_word_boxes)
    edge = _title_edge(page)
    want = {norm_mark(m) for m in marks}
    tags = _tag_words(words, [], edge, lambda t: norm_mark(t) in want and t.strip().upper() == t.strip(), legend=True)
    ws = [w for w in words if w[5] == "ltr" and (edge is None or (w[1] + w[3]) / 2 <= edge)]
    hs = sorted(w[4] - w[2] for w in ws)
    titles = []
    for r in _rows(ws):
        txt = " ".join(w[0] for w in r).upper()
        m = _DIAGRAM.match(txt) if len(r) <= 9 else None
        if m and max(w[4] - w[2] for w in r) >= TITLE_H_FACTOR * hs[len(hs) // 2]:
            titles.append({"what": re.sub(r"\s+", " ", f"{m.group('what') or ''}riser diagram").strip().lower(),
                           "part": bool(m.group("part")), "cx": (r[0][1] + r[-1][3]) / 2, "y": min(w[2] for w in r)})
    out: Dict[str, Any] = {}
    told = True
    whose: List[Tuple[Dict[str, float], Dict[str, Any]]] = []
    if len(titles) > 1:
        for c in _floor_columns(ws):
            under = [t for t in titles if t["y"] > c["bottom"] - c["h"] and t["cx"] > c["x"]
                     and not any(o is not c and c["x"] + COLUMN_PT < o["x"] <= t["cx"] and o["top"] < t["y"] and o["bottom"] > c["top"]
                                 for o in _floor_columns(ws))]
            if under:
                whose.append((c, min(under, key=lambda t: t["y"])))
        told = len({id(t) for _c, t in whose}) == len(whose)
    for t in tags:
        tt = titles[0] if len(titles) == 1 else None
        if len(titles) > 1:
            y = (t["box"][1] + t["box"][3]) / 2
            on = [(c, ti) for c, ti in whose if c["x"] < t["box"][0] and c["top"] - ABOVE_TOP * c["h"] <= y <= ti["y"]]
            tt = max(on, key=lambda q: q[0]["x"])[1] if on else None
            told = told and tt is not None
        d = out.setdefault(tt["what"] if tt else NO_DIAGRAM, {"marks": Counter(), "part": bool(tt and tt["part"])})
        d["marks"][t["mark"]] += 1
    return {"diagrams": out, "titled": len(titles), "told": told}


def drain_symbols(page, drawing: Dict[str, Any]) -> Dict[str, Any]:
    """The drawn drain symbols of one drawing: small closed drawings with a drain tag within
    DRAIN_REACH text heights. {"symbols": n, "orphan_tags": n} - a symbol that two tags (C.F.R.D
    and O.D) sit beside is one drain."""
    from lib.plan_light_fixtures import _gap, fixture_objects
    tags = [t for t in drawing["tags"] if t["mark"] in DRAINS]
    if not tags:
        return {"symbols": 0, "orphan_tags": 0}
    objs = getattr(page, "_plumbing_objs", None)       # a page's drawn objects are parsed once, however many drawings
    if objs is None:                                   # on it carry a drain tag
        objs = fixture_objects(page.drawings)
        try:
            page._plumbing_objs = objs
        except Exception:
            pass
    claimed, orphans = set(), 0
    for t in tags:
        reach = DRAIN_REACH * max(t["h"], 6.0)
        best = None
        for j, o in enumerate(objs):
            g = _gap(t["box"], o["box"])
            if g <= reach and (best is None or g < best[0]):
                best = (g, j)
        if best is None:
            orphans += 1
        else:
            claimed.add(best[1])
    # a drain drawn as two touching cells (Legion's RD + OD pair, Baily's two-hole body) is ONE symbol
    parent = {j: j for j in claimed}

    def find(j):
        while parent[j] != j:
            parent[j] = parent[parent[j]]
            j = parent[j]
        return j
    for a in claimed:
        for b in claimed:
            if a < b and _gap(objs[a]["box"], objs[b]["box"]) <= TOUCH_PT:
                parent[find(a)] = find(b)
    return {"symbols": len({find(j) for j in claimed}), "orphan_tags": orphans}


# ══════════════════════════════════════════════════════════════════════════
# One track
# ══════════════════════════════════════════════════════════════════════════

def _cite(p: Dict[str, Any]) -> Dict[str, Any]:
    return {k: p.get(k) for k in ("sheet_number", "file_id", "file_name", "page_number", "page_id")}


def _by_level(drawings: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for d in drawings:
        for lv in d["levels"]:
            out[lv].append(d)
    return out


def _same_drawing(ds: Sequence[Dict[str, Any]], m: str, told: bool = False) -> bool:
    """Several drawings of one floor print this mark at the same places. That they are one floor drawn again, and not two wings laid
    out alike, takes more: a number from elsewhere that is the one drawing's (the riser diagrams, the rooms), or (`told`) titles
    that say so (lib.plan_floor_once.same_ones)."""
    from lib.plan_floor_once import same_ones, same_places
    ps = [{"boxes": [t["box"] for t in d.get("tags") or [] if t["mark"] == m], "sheet_title": d.get("title"), "at": d.get("at")} for d in ds]
    return all((same_ones if told else same_places)(ps[0], p) for p in ps[1:])


def _level_counts(drawings: Sequence[Dict[str, Any]], marks: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{level: {mark: {"n", "copies", "conflict", "drawings"}}}: the drawings that cover a level. A
    mark every covering drawing prints the same number of times is counted once (a floor drawn twice
    under one title is not summed); a mark they print different numbers of is a conflict, and so is one they print as
    often at other places ("apart"): two halves of a floor may have as many each (lib.plan_floor_once)."""
    out: Dict[str, Dict[str, Any]] = {}
    for lv, ds in _by_level(drawings).items():
        per: Dict[str, Any] = {}
        for m in marks:
            ns = [d["marks"].get(m, 0) for d in ds]
            if not any(ns):
                continue
            apart = len(ds) > 1 and len(set(ns)) == 1 and not _same_drawing(ds, m)
            per[m] = {"n": ns[0] if len(set(ns)) == 1 and not apart else None, "copies": len(ds), "conflict": len(set(ns)) > 1 or apart, "apart": apart,
                      "ns": ns, "drawings": ds}
        out[lv] = per
    return out


def _drawn_twice(ds: Sequence[Dict[str, Any]]) -> bool:
    return len(ds) > 1


def run_track(track: str, pages: Sequence[Dict[str, Any]], open_page: Callable, label: Optional[str] = None,
              tick: Optional[Callable[[], Any]] = None) -> List[Dict[str, Any]]:
    """The plumbing rows of ONE drawing track (a set)."""
    from lib.plan_title_floors import without_set_count
    pages = without_set_count(pages)
    kinds = [(p, sheet_kind(p)) for p in pages]
    plans = [p for p, k in kinds if k == "plan"]
    untitled = [p for p, k in kinds if k is None and _no_title(p)]
    if not plans:
        return []
    base = {"record_type": RECORD_TYPE, "row_version": ROW_VERSION, "count_basis": COUNT_BASIS, "track": track,
            "track_label": label, "verified": False}
    # the heater schedule: the WATER HEATER SCHEDULE, on a schedule or details sheet of the set
    sched: Dict[str, Any] = {"tags": {}, "rows": {}}
    sched_page = None
    for p, k in kinds:
        if k != "schedule":
            continue
        try:
            got = heater_schedule(open_page(p).directed_word_boxes)
        except Exception:
            continue
        if got["tags"]:
            sched, sched_page = got, p
            break
    read: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    failed: List[Tuple[Dict[str, Any], str]] = []
    for p in plans:
        try:
            pg = open_page(p)
            read.append((p, dict(read_plan(pg, sched["tags"]), _page=pg)))
        except Exception as e:            # one sheet never sinks the pass
            failed.append((p, f"{type(e).__name__}: {str(e)[:120] or 'no detail'}"))
        if tick:
            tick()
    rows: List[Dict[str, Any]] = []
    sheets_txt = ", ".join(sorted({str(p.get("sheet_number")) for p in plans if p.get("sheet_number")}))
    for p, why in failed:
        rows.append(dict(base, scope="sheet", status="refused", mark=None, item=None, level=None,
                         refused=f"{p.get('sheet_number')} could not be read ({why}); nothing on it is counted",
                         places=[_cite(p)], check=""))
    all_d: List[Dict[str, Any]] = []
    for p, r in read:
        for d in r["drawings"]:
            all_d.append(dict(d, page=p, sheet=p.get("sheet_number")))
    every = all_d
    # a drawing that prints only the other tags (the drains of a sanitary plan beside a water plan of the same floor) is no
    # second drawing of the floor's fixtures
    all_d = [d for d in every if any(m not in OTHERS for m in d["marks"])]
    fixture_marks = [m for m in FIXTURES if any(d["marks"].get(m) for d in all_d)]
    drain_marks = [m for m in DRAINS if any(d["marks"].get(m) for d in all_d)]
    heater_marks = [norm_mark(t) for t in sched["tags"] if any(d["marks"].get(norm_mark(t)) for d in all_d)]
    orphans = Counter()
    for p, r in read:
        orphans.update({m: n for m, n in r["orphans"].items()})
    other_marks = [m for m in OTHERS if any(d["marks"].get(m) for d in every)]
    missing = _missing_floors(pages, read, failed, untitled, open_page)
    # ── no fixture tag in the text at all ────────────────────────────────
    if not fixture_marks and not drain_marks and not heater_marks:
        spec = Counter()
        for p, r in read:
            spec.update(r["spec"])
        specs = sorted((m for m, n in spec.items() if n >= SPEC_MIN))
        if specs:
            rows.append(dict(base, scope="set", status="refused", mark="(all)", item="Plumbing fixtures",
                             level=None, places=[_cite(p) for p, _r in read][:12], check="",
                             refused=_spec_reason(specs, read, kinds, track)))
        else:
            rows.append(dict(base, scope="set", status="refused", mark="(all)", item="Plumbing fixtures", level=None,
                             places=[_cite(p) for p, _r in read][:12], check="",
                             refused=NO_TAGS.format(sheets=_sheet_range(plans))))
        if other_marks:
            rows += _other_rows(base, other_marks, *_riser_sources(kinds, open_page, other_marks), every, read, missing)
        return rows
    # ── the second sources of this set ───────────────────────────────────
    labels = _label_sources(pages, open_page, fixture_marks)
    risers, untold = _riser_sources(kinds, open_page, fixture_marks + other_marks)
    # ── fixtures ─────────────────────────────────────────────────────────
    lc = _level_counts(all_d, fixture_marks)
    for m in fixture_marks:
        rows += _mark_rows(base, m, lc, labels, risers, untold, all_d, read, missing)
    rows += _other_rows(base, other_marks, risers, untold, every, read, missing)
    # ── roof drains ──────────────────────────────────────────────────────
    if drain_marks:
        rows += _drain_rows(base, drain_marks, all_d, read)
    # ── water heaters ────────────────────────────────────────────────────
    if sched["tags"]:
        rows += _heater_rows(base, sched, sched_page, all_d, read, missing)
    # ── the sheets nothing is counted from, beside others that are ────────
    silent = [(p, r) for p, r in read if not any(d["marks"].get(m) for d in r["drawings"] for m in (*FIXTURES, *DRAINS, *heater_marks))]
    specs = sorted({m for _p, r in silent for m, n in r["spec"].items() if n >= SPEC_MIN})
    marked = [(p, r) for p, r in silent if any(r["spec"].get(m, 0) >= SPEC_MIN for m in specs)]
    if marked:
        rows.append(dict(base, scope="sheet", status="refused", mark="(product marks)", item="Plumbing fixtures", level=None,
                         places=[_cite(p) for p, _r in marked], check="", refused=_spec_reason(specs, marked, kinds, track)))
    for p, r in silent:       # no line of the takeoff: the ledger of sheets says it where a sheet names no floor
        if not any(p is q for q, _r in marked):
            rows.append(dict(base, scope="sheet", status=NOTHING, mark=None, item=None, level=None, places=[_cite(p)], check="",
                             refused=NO_TITLE if any(m in FIXTURES or m in DRAINS for m in r["orphans"]) else NO_TAG))
    for m, n in sorted(orphans.items()):
        if m in FIXTURES or m in DRAINS or m in OTHERS:
            rows.append(dict(base, scope="tag", status="refused", mark=m, item=_item(m), level=None,
                             refused=(f"{m}: {_n(n, 'tag')} {'is' if n == 1 else 'are'} printed under no drawing title that says which one floor it is, so "
                                      f"{'its' if n == 1 else 'their'} floor is not known and "
                                      f"{'it is' if n == 1 else 'they are'} not counted"), places=[], check=""))
    return rows


def _item(m: str) -> str:
    return (FIXTURES.get(m) or OTHERS.get(m) or {}).get("item") or DRAINS.get(m) or HEATER_ITEM


def _no_title(p: Dict[str, Any]) -> bool:
    """A sheet of the plumbing set whose title was not read, or is in dispute."""
    from lib import plan_sheet_kind as K
    return str(p.get("sheet_title") or "None") == "None" and K.is_discipline(p, "P")


def _missing_floors(pages, read, failed, untitled, open_page) -> List[Dict[str, Any]]:
    """[{"level" (None when no place says one), "why", "page"}]: the floors of the building no plumbing plan was read for.

    Asked of three things: a plan that could not be opened; a plumbing sheet of no settled title that names a floor in one of
    its titles or prints fixture tags; and the numbered floors the architect's plans are titled for that no plumbing plan is.
    A building count of the plans read is short by these, so nothing is totalled or compared with a riser until they are read."""
    have = {str(lv) for p, r in read for lv in title_levels(str(p.get("sheet_title") or "")) or ()}
    have |= {str(lv) for _p, r in read for t in r["titles"] for lv in t["levels"]}
    out: List[Dict[str, Any]] = []

    def add(levels, why, page):
        new = [lv for lv in dict.fromkeys(map(str, levels)) if lv not in have and all(lv != m["level"] for m in out)]
        for lv in sorted(new, key=_lv_order):
            out.append({"level": lv, "why": why, "page": page})
        return bool(new)
    for p, why in failed:
        if not add(title_levels(str(p.get("sheet_title") or "")), f"{p.get('sheet_number')} could not be read", p):
            out.append({"level": None, "why": f"{p.get('sheet_number')} could not be read", "page": p})
    for p in untitled:
        sheet = p.get("sheet_number")
        named = [ts for ts in _title_sources(p) if not any(_TITLE_NOT.search(t) for t in ts)]
        lvs = {lv for ts in named for t in ts for lv in title_levels(t)}
        if lvs:
            add(sorted(lvs, key=_lv_order), f"the title of {sheet} is not settled", p)
            continue
        try:
            words = list(open_page(p).directed_word_boxes)
            n = len(_tag_words(words, [], None, _is_fixture, legend=True))
        except Exception:
            n = 1
        if n:
            out.append({"level": None, "why": f"{sheet} prints fixture tags but has no title that says its floor", "page": p})
    arch = {str(lv) for p in pages if is_arch_plan(p) for lv in title_levels(str(p.get("sheet_title") or "")) if str(lv).isdigit()}
    if any(lv.isdigit() for lv in have):
        add(sorted(arch, key=_lv_order), "no plumbing plan of the set is titled for it", None)
    return out


def _missing_words(missing: Sequence[Dict[str, Any]]) -> str:
    """"floor 5 (the title of P-105.00 is not settled)" for every floor not read."""
    by: "OrderedDict[str, List[str]]" = OrderedDict()
    for m in missing:
        by.setdefault(m["why"], []).append(m["level"])
    return "; ".join((f"{floors_words([lv for lv in lvs if lv])} ({why})" if any(lvs) else why) for why, lvs in by.items())


def _sheet_range(plans: Sequence[Dict[str, Any]]) -> str:
    ns = sorted({str(p.get("sheet_number")) for p in plans if p.get("sheet_number")})
    return ns[0] if len(ns) == 1 else f"{ns[0]} to {ns[-1]}" if ns else "no sheet"


def _spec_reason(specs: Sequence[str], read, kinds, track: str) -> str:
    """The reason a set that marks fixtures P1, P2 ... (product marks) is not counted: what the
    marks are, what each sheet prints, and why the printed total cannot be taken as a fixture count."""
    per_sheet, paired = [], []
    for p, r in read:
        sp = {m: n for m, n in r["spec"].items() if m in specs}
        if not sp:
            continue
        per_sheet.append(f"{p.get('sheet_number')} prints " + ", ".join(f"{m} {n} times" for m, n in sorted(sp.items())))
        if all(n % 2 == 0 for n in sp.values()):
            paired.append(str(p.get("sheet_number")))
    twice = (f" On {', '.join(sorted(paired))} every mark appears an even number of times, which is what a floor drawn twice "
             "on one sheet looks like: adding the marks up would count every fixture twice." if len(paired) >= 2 else "")
    return (f"the plumbing plans mark fixtures with product marks ({', '.join(specs)}), not fixture names "
            f"(WC, LAV, BT, KS) - what each mark is can only be read from the plumbing specification table "
            f"({'; '.join(per_sheet[:6])}).{twice} Nothing else in the set (no riser, no schedule quantity) gives "
            "the number of fixtures to check them against, so no number is given")


def _label_sources(pages, open_page, marks) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """{room word: {level: {"n", "sheets": [...]}}} from the set's architectural floor plans."""
    need = {FIXTURES[m]["rooms"] for m in marks if FIXTURES[m]["rooms"]}
    out: Dict[str, Dict[str, Dict[str, Any]]] = {w: {} for w in need}
    if not need:
        return out
    for p in pages:
        if not is_arch_plan(p):
            continue
        try:
            pg = open_page(p)
            for w in need:
                for lv, n in room_labels(pg, w).items():
                    e = out[w].setdefault(lv, {"n": 0, "sheets": []})
                    e["n"] += n
                    e["sheets"].append(p.get("sheet_number"))
        except Exception:
            continue
    return out


def _riser_sources(kinds, open_page, marks) -> Tuple[Dict[str, Dict[str, int]], Dict[str, List[str]]]:
    """{riser diagram: {mark: n}}: each titled diagram of the set's riser sheets that prints a tag, on its own. The parts of one
    diagram ("PT. 1", "2 OF 6") are one diagram. A sheet that draws one diagram and prints no title over the title block is
    that diagram; a sheet of several that cannot be told apart is not used (each fixture is on more than one).
    Second: {mark: the riser sheets that print it and are not used}, so that a refusal never says no riser prints it."""
    untold: Dict[str, List[str]] = defaultdict(list)
    parts: Dict[str, Dict[str, Any]] = {}
    out: Dict[str, Dict[str, int]] = {}
    for p, k in kinds:
        if k != "riser":
            continue
        try:
            got = riser_diagrams(open_page(p), marks)
        except Exception:
            continue
        sheet = str(p.get("sheet_number"))
        several = got["titled"] == 0 and bool(re.search(r"DIAGRAMS|RISERS|&|\bAND\b|,", str(p.get("sheet_title") or ""), re.I))
        if not got["told"] or several:
            for m in {m for d in got["diagrams"].values() for m in d["marks"]}:
                untold[m].append(sheet)
            continue
        for what, d in got["diagrams"].items():
            if d["part"]:
                e = parts.setdefault(what, {"marks": Counter(), "sheets": []})
                e["marks"].update(d["marks"])
                e["sheets"].append(sheet)
            else:
                out[f"{what} on {sheet}" if what else sheet] = dict(d["marks"])
    for what, e in parts.items():
        out[f"{what} on {', '.join(dict.fromkeys(e['sheets']))}"] = dict(e["marks"])
    return out, untold


def _places_of(ds: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen, out = set(), []
    for d in ds:
        c = _cite(d["page"])
        k = (c["file_id"], c["page_number"])
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def _other_rows(base, marks, risers, untold, every, read, missing) -> List[Dict[str, Any]]:
    """The rows of the tags that are no fixture of a bathroom or kitchen (OTHERS), by the same rules, each mark asked only of
    the drawings that print it: a floor's water plan says nothing of the drains on its sanitary plan."""
    out: List[Dict[str, Any]] = []
    for m in marks:
        ds = [d for d in every if d["marks"].get(m)]
        out += _mark_rows(base, m, _level_counts(ds, [m]), {}, risers, untold, ds, read, missing)
    return out


def _ask(lc, levels: Sequence[str], m: str) -> List[Dict[str, Any]]:
    """Where the tags of a count nothing confirms are, plan by plan, so that a person can be shown them
    (lib.plan_count_questions): [{the page, "levels", "boxes"}], or [] where one picture is not one floor's count: a floor
    drawn more than once, or a sheet with several drawings (a person asked about "this plan" would look at all of them)."""
    got: Dict[int, Dict[str, Any]] = {}
    where = lambda d: (d["page"].get("file_id"), d["page"].get("page_number"))  # noqa: E731
    on: Dict[tuple, set] = defaultdict(set)
    for per in lc.values():
        for c in per.values():
            for d in c["drawings"]:
                on[where(d)].add(id(d))
    for lv in levels:
        ds = lc[lv][m]["drawings"]
        if len(ds) != 1 or len(on[where(ds[0])]) != 1:
            return []
        d = ds[0]
        e = got.setdefault(id(d), {**_cite(d["page"]), "file_hash": d["page"].get("file_hash"), "sheet_title": d["page"].get("sheet_title"),
                                   "levels": [], "boxes": [[round(v, 1) for v in t["box"]] for t in d["tags"] if t["mark"] == m]})
        e["levels"].append(lv)
    return list(got.values())


def as_said_now(row: Dict[str, Any]) -> Dict[str, Any]:
    """A stored row in today's words: "the plans show N" was said of what the app had counted, which is not the same where it missed a tag."""
    old = str(row.get("refused") or "")
    new = re.sub(r"\bthe plans show (\d+ \S+ tags?) in all, but\b", r"\1 counted on the plans in all, but", re.sub(r"\band the plans show (\d+): which of them\b", r"and \1 are counted on the plans: which of them", old))
    return row if new == old else {**row, "refused": new}


def _mark_rows(base, m, lc, labels, risers, untold, all_d, read, missing=()) -> List[Dict[str, Any]]:
    """The rows of one fixture mark: one per level it is printed on, or one refusal for the mark."""
    room = (FIXTURES.get(m) or {}).get("rooms", "")
    basis = BASIS.get(m, _DEFAULT_BASIS)
    item = _item(m)
    levels = sorted((lv for lv, per in lc.items() if m in per), key=_lv_order)
    plan_total = sum((lc[lv][m]["n"] or 0) for lv in levels)
    sheets_txt = ", ".join(sorted({d["sheet"] for lv in levels for d in lc[lv][m]["drawings"] if d["marks"].get(m)}))
    typical_txt = (" (a typical plan counted once for each floor it names)"
                   if any(len(d["levels"]) > 1 for lv in levels for d in lc[lv][m]["drawings"] if d["marks"].get(m)) else "")
    # riser sheets: building total
    rs = {s: v[m] for s, v in risers.items() if m in v}
    whole = rs                          # what the risers print, said even when it is not compared
    if missing:
        rs = {}
    conflict_why = None
    if any(lc[lv][m]["conflict"] for lv in levels):
        bad = [lv for lv in levels if lc[lv][m]["conflict"] and not lc[lv][m].get("apart")] or [lv for lv in levels if lc[lv][m]["conflict"]]
        conflict_why = (f"{_mark_said(m)}: the plans draw floor{'s' if len(bad) > 1 else ''} "
                        f"{', '.join(bad)} more than once under one title, with different numbers of {m} tags "
                        f"({'; '.join(f'{lv}: ' + ' vs '.join(map(str, lc[lv][m]['ns'])) for lv in bad)}), so which "
                        "drawing is the floor is not said and no count is given") if not lc[bad[0]][m].get("apart") else (
            f"{_mark_said(m)}: the plans draw {floors_words(bad)} more than once and do not show the {m} tags at the same places, "
            "so whether they are the same ones is not said and no count is given")
    elif rs and (len(set(rs.values())) > 1 or set(rs.values()) != {plan_total}):
        conflict_why = (f"{_mark_said(m)}: {_n(plan_total, m + ' tag')} counted on the plans in all, but {_riser_words(rs)}: "
                        "they disagree, so no count is given")
    places_all = _places_of([d for lv in levels for d in lc[lv][m]["drawings"] if d["marks"].get(m)])
    if conflict_why:
        return [dict(base, scope="building", status="refused", mark=m, item=item, level=None, refused=conflict_why,
                     places=places_all, check="", evidence={"plan_total": plan_total, "risers": rs, **(
                         {"ask": _ask(lc, levels, m), "against": _riser_words(rs)} if rs and all(lc[lv][m]["n"] is not None for lv in levels) else {})})]
    rows: List[Dict[str, Any]] = []
    unconfirmed: List[Tuple[str, int, Optional[str]]] = []
    lab = (labels.get(room) or {}) if room else {}
    agree = [lv for lv in levels if room and lab.get(lv, {}).get("n") is not None and lab[lv]["n"] == lc[lv][m]["n"]]
    label_sentence = (f"checked against the architectural plans, floor by floor: they print as many {room} labels as "
                      f"there are {m} tags ({', '.join(str(lc[lv][m]['n']) + ' on ' + floors_words([lv]) for lv in agree)})")
    for lv in levels:
        e = lc[lv][m]
        n = e["n"]
        ds = [d for d in e["drawings"] if d["marks"].get(m)]
        typical = any(len(d["levels"]) > 1 for d in ds)
        check, confirmed, lab_n = "", False, lab.get(lv, {}).get("n")
        parts = [basis]
        if e["copies"] > 1:
            parts.append(f"the sheet draws this floor {e['copies']} times under one title with {n} {m} tags each; "
                         "counted once")
        if typical:
            tl = next(d["levels"] for d in ds if len(d["levels"]) > 1)
            parts.append(f"one typical plan drawn for floors {', '.join(tl)}, counted for each")
        if rs:
            confirmed = True
            parts.append(f"checked in total: {'each of the riser diagrams' if len(rs) > 1 else 'the riser diagram'} ({', '.join(sorted(rs))}) "
                         f"prints {next(iter(rs.values()))} {m} in all, the same as the {plan_total} on the plans")
        if room and lab_n is not None and lab_n == n:
            confirmed = True
            if not rs:          # with a riser total behind the count, a label agreeing on a floor or two is not worth saying
                parts.append(label_sentence)
        check = "; ".join(parts + [PLACEMENT])
        if not confirmed:
            why = None
            if room and lab_n is not None:
                why = (f"the architectural plans print {lab_n} {room} labels on this floor, not {n}")
            elif room:
                why = f"the architectural plans print no {room} label for this floor"
            else:
                why = "no riser diagram or room label of the set backs the count"
            unconfirmed.append((lv, n, lab_n))
            continue
        rows.append(dict(base, scope="floor", status="counted", mark=m, item=item, level=lv, level_name=level_name(lv),
                         levels_named=list(ds[0]["levels"]), typical=typical, count=n, check=check, basis=basis,
                         places=_places_of(ds), refused=None,
                         positions=[[round(v, 1) for v in t["box"]] for d in ds[:1] for t in d["tags"] if t["mark"] == m]))
    if unconfirmed:
        if not rows:
            # nothing on any floor is backed: ONE refusal for the mark, the floors grouped by what they say
            groups: Dict[Tuple[int, Optional[int]], List[str]] = defaultdict(list)
            for lv, n, lab_n in unconfirmed:
                groups[(n, lab_n)].append(lv)
            bits = []
            for (n, lab_n), lvs in sorted(groups.items(), key=lambda kv: _lv_order(kv[1][0])):
                vs = (f"{n} {m} tags vs {lab_n} {room} labels" if lab_n is not None
                      else f"{n} {m} tags, no {room} label counted" if room else _n(n, f"{m} tag"))
                bits.append(f"{floors_words(lvs)}: {vs}")
            if missing:
                rows.append(dict(base, scope="building", status="refused", mark=m, item=item, level=None, places=places_all, check="",
                                 evidence={"plan_total": plan_total, "risers": whole, "missing": [x["level"] for x in missing]},
                                 refused=(f"{_mark_said(m)}: not every floor was read - {_missing_words(missing)}. The plans that were read "
                                          f"({sheets_txt}) show {_n(plan_total, m + ' tag')} on {floors_words(levels)}"
                                          + (f" and {_riser_words(whole)}, which is the whole building, so the two are not compared" if whole else "")
                                          + ". No count is given")))
                return rows
            rows.append(dict(base, scope="building", status="refused", mark=m, item=item, level=None, places=places_all,
                             check="", evidence={"plan_total": plan_total, "labels": {k: v["n"] for k, v in lab.items()},
                                                 "ask": _ask(lc, levels, m), "against": _labels_differ(unconfirmed, room)},
                             refused=(f"{_mark_said(m)}: the plans ({sheets_txt}) show {_n(plan_total, m + ' tag')} in all"
                                      f"{typical_txt}, but nothing confirms it - {'; '.join(bits)}"
                                      + ("" if rs else f"; no riser diagram prints {m}" if not untold.get(m) else
                                         f"; {', '.join(untold[m])} prints {m} on several riser diagrams that cannot be told apart, so it is not used")
                                      + f". A tag count misses a fixture drawn with no tag, so no count is given")))
        else:
            for lv, n, lab_n in unconfirmed:
                why = (f"the architectural plans print {lab_n} {room} labels on this floor, not {n}" if lab_n is not None
                       else f"the architectural plans print no {room} label for this floor" if room
                       else "no riser diagram or room label of the set backs the count")
                rows.append(dict(base, scope="floor", status="refused", mark=m, item=item, level=lv,
                                 level_name=level_name(lv), count=None, places=places_all, check="",
                                 evidence={"ask": _ask(lc, [lv], m), "against": _labels_differ([(lv, n, lab_n)], room)},
                                 refused=f"{_mark_said(m)} on {floors_words([lv])}: "
                                         f"{n} tags, but {why}, so no count is given"))
    for x in missing if any(r["status"] == "counted" for r in rows) else ():
        on = f" on {floors_words([x['level']])}" if x["level"] else ""
        rows.append(dict(base, scope="floor" if x["level"] else "building", status="refused", mark=m, item=item, level=x["level"],
                         level_name=level_name(x["level"]) if x["level"] else None, count=None, places=[_cite(x["page"])] if x["page"] else places_all,
                         check="", refused=f"{_mark_said(m)}{on}: {x['why']}, so nothing is counted there and the building has no total"))
    return rows


def _labels_differ(unconfirmed: Sequence[Tuple[str, int, Optional[int]]], room: str) -> str:
    """"the architect's plans print 18 KITCHEN labels on floor 2 and 14 on floor 3", "" where they print none"""
    groups: Dict[int, List[str]] = defaultdict(list)
    for lv, _n_, lab_n in unconfirmed:
        if lab_n is not None:
            groups[lab_n].append(lv)
    said = [f"{k}{f' {room} labels' if i == 0 else ''} on {floors_words(lvs)}" for i, (k, lvs) in enumerate(groups.items())]
    return f"the architect's plans print {', '.join(said)}" if said else ""


def _mark_said(m: str) -> str:
    """"WC (water closet (toilet))", "FD (floor drain)", "scupper": a mark and what it is."""
    what = _item(m).lower()
    return what if norm_mark(what) == m else f"{m} ({what})"


def _riser_words(rs: Dict[str, int]) -> str:
    """"the domestic water riser diagram on P-501 prints 24 and the sanitary riser diagram on P-501 prints 25"."""
    said = [f"the {s if 'riser' in s else 'riser diagram on ' + s} prints {n}" for s, n in sorted(rs.items())]
    return said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]


def _drain_mismatch_reason(where_the: str, cfrd: int, od: int, sym: Dict[str, Any]) -> str:
    """Two plain facts and the consequence: what the plan prints, what it draws."""
    out = (f"Roof drains: {where_the} plan prints {_n(cfrd, 'roof drain tag')} and {_n(od, 'overflow drain tag')} "
           f"but draws {_n(sym['symbols'], 'drain')}")
    if sym["orphan_tags"]:
        out += (f", and {_n(sym['orphan_tags'], 'tag')} {'has' if sym['orphan_tags'] == 1 else 'have'} no drain "
                f"drawn beside {'it' if sym['orphan_tags'] == 1 else 'them'}")
    return out + ", so we cannot tell which drain each tag belongs to and no count is given"


def _drain_rows(base, marks, all_d, read) -> List[Dict[str, Any]]:
    pages = {id(d["page"]): r["_page"] for p, r in read for d in all_d if d["page"] is p}
    rows: List[Dict[str, Any]] = []
    by_lv = _by_level([d for d in all_d if any(d["marks"].get(m) for m in marks)])
    # pass 1: what each floor's drawing shows (its drawn drain symbols against its tags)
    shown: Dict[str, Dict[str, Any]] = {}
    for lv in sorted(by_lv, key=_lv_order):
        ds = by_lv[lv]
        d = ds[0]
        cfrd, od = d["marks"].get("CFRD", 0) + d["marks"].get("RD", 0), d["marks"].get("OD", 0)
        same = all([x["marks"].get(m, 0) for x in ds] == [ds[0]["marks"].get(m, 0)] * len(ds) and _same_drawing(ds, m, told=True)
                   for m in marks if any(x["marks"].get(m) for x in ds))
        sym = drain_symbols(pages[id(d["page"])], d)
        shown[lv] = {"sym": sym, "cfrd": cfrd, "od": od, "same": same,
                     "ok": same and sym["orphan_tags"] == 0 and sym["symbols"] == max(cfrd, od)}
    good = [lv for lv in shown if shown[lv]["ok"]]
    total_sym = sum(shown[lv]["sym"]["symbols"] for lv in good)
    split = ", ".join(f"{shown[lv]['sym']['symbols']} on {floors_words([lv])}" for lv in good)
    for lv in sorted(by_lv, key=_lv_order):
        ds = by_lv[lv]
        for m in marks:
            ns = [d["marks"].get(m, 0) for d in ds]
            if not any(ns):
                continue
            item = DRAINS[m]
            where = floors_words([lv])
            where_the = where if where.startswith("the ") else "the " + where
            if len(set(ns)) > 1:
                rows.append(dict(base, scope="floor", status="refused", mark=m, item=item, level=lv, level_name=level_name(lv),
                                 count=None, places=_places_of(ds), check="",
                                 refused=f"{item}: the plans draw {where} more than once with different numbers of tags "
                                         f"({' vs '.join(map(str, ns))}), so no count is given"))
                continue
            n = ns[0]
            d = ds[0]
            sh = shown[lv]
            if not sh["ok"]:
                sym = sh["sym"]
                rows.append(dict(base, scope="floor", status="refused", mark=m, item=item, level=lv, level_name=level_name(lv),
                                 count=None, places=_places_of(ds), check="",
                                 refused=_drain_mismatch_reason(where_the, sh["cfrd"], sh["od"], sym) if sh["same"] or len(ds) < 2 else
                                 f"Roof drains: the plans draw {where} more than once, and whether they show the same drains or two parts of it "
                                 "is not said, so no count is given"))
                continue
            typical = len(d["levels"]) > 1
            parts = ["counted from the printed drain tags (a roof drain and its overflow drain are tagged beside one "
                     "drawn drain)",
                     f"checked against the drawings: {_n(total_sym, 'drain symbol')} drawn in all ({split}), each with "
                     "its tag pair beside it"]
            if typical:
                parts.append(f"one typical plan drawn for floors {', '.join(d['levels'])}, counted for each")
            rows.append(dict(base, scope="floor", status="counted", mark=m, item=item, level=lv, level_name=level_name(lv),
                             levels_named=list(d["levels"]), typical=typical, count=n,
                             check="; ".join(parts + [PLACEMENT]), places=_places_of(ds), refused=None))
    return rows


def _heater_rows(base, sched, sched_page, all_d, read, missing=()) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for tag, qty in sched["tags"].items():
        m = norm_mark(tag)
        table = (sched.get("table") or {}).get(tag) or "water heater schedule"
        item = PUMP_ITEM if "pump" in table else HEATER_ITEM
        lc = _level_counts(all_d, [m])
        levels = sorted((lv for lv, per in lc.items() if m in per), key=_lv_order)
        places = _places_of([d for lv in levels for d in lc[lv][m]["drawings"] if d["marks"].get(m)]) + \
            ([_cite(sched_page)] if sched_page else [])
        total = sum((lc[lv][m]["n"] or 0) for lv in levels)
        if any(lc[lv][m]["conflict"] for lv in levels):
            apart = all(lc[lv][m].get("apart") for lv in levels if lc[lv][m]["conflict"])
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: the plans draw a floor more than once "
                                     + (f"and do not show the {tag} tags at the same places" if apart else f"with different numbers of {tag} tags")
                                     + ", so no count is given"))
            continue
        if any(lc[lv][m]["copies"] > 1 and not _same_drawing(lc[lv][m]["drawings"], m, told=True) for lv in levels):
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: the plans draw a floor more than once, and whether they show the same ones or two parts of it is not said, "
                                     f"so no count is given{f'. The {table} says {qty}' if qty is not None else ''}"))
            continue
        said = (sched.get("twice") or {}).get(tag)
        if said:
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: the {table} has {len(said)} lines marked {tag} "
                                     f"({' and '.join('no readable quantity' if q is None else str(q) for q in said)}), and {total} are counted on the plans: "
                                     "which of them the tag means is not said, so no count is given"))
            continue
        if qty is None and not levels:
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: it is in the {table}, but its quantity there could not be read and no {tag} tag is printed "
                                     "on a floor plan, so no count is given"))
            continue
        if qty is None:
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: {total} counted on the plans, but the {table} prints no readable "
                                     "quantity for it to check against, so no count is given"))
            continue
        if total != qty and levels:
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: {total} counted on the plans, but the {table} says {qty}, so no count is given"
                                     + (f". Not every floor was read: {_missing_words(missing)}" if missing and total < qty else "")))
            continue
        desc = (sched.get("rows") or {}).get(tag, "")
        for lv in levels:
            e = lc[lv][m]
            ds = [d for d in e["drawings"] if d["marks"].get(m)]
            typical = any(len(d["levels"]) > 1 for d in ds)
            parts = [f"counted from the printed {tag} tags" + (f" ({desc.lower()})" if desc else ""),
                     f"checked: the {table} says {qty}, the same as the {total} on the plans"]
            if typical:
                tl = next(d["levels"] for d in ds if len(d["levels"]) > 1)
                parts.append(f"one typical plan drawn for floors {', '.join(tl)}, counted for each")
            if e["copies"] > 1:
                parts.append(f"the sheet draws this floor {e['copies']} times under one title with {e['n']} tags each; counted once")
            rows.append(dict(base, scope="floor", status="counted", mark=tag, item=item, level=lv, level_name=level_name(lv),
                             levels_named=list(ds[0]["levels"]), typical=typical, count=e["n"],
                             check="; ".join(parts + [PLACEMENT]), places=_places_of(ds), refused=None))
        if not levels:
            rows.append(dict(base, scope="building", status="refused", mark=tag, item=item, level=None, places=places, check="",
                             refused=f"{tag}: the {table} says {qty}, but no {tag} tag is printed on a floor plan, "
                                     "so no count is given"))
    # a heater the plans tag and the schedule has no row for
    kin, known = _family(sched["tags"]), {norm_mark(t) for t in sched["tags"]}
    printed: Dict[str, str] = {}
    for d in all_d:
        for t in d["tags"]:
            if t["mark"] not in known and t["mark"] not in FIXTURES and t["mark"] not in OTHERS and t["mark"] not in DRAINS \
                    and re.match(r"[A-Z]+", t["mark"]) and re.match(r"[A-Z]+", t["mark"]).group(0) in kin:
                printed.setdefault(t["mark"], t["printed"])
    for m, tag in sorted(printed.items()):
        lc = _level_counts(all_d, [m])
        levels = sorted((lv for lv, per in lc.items() if m in per), key=_lv_order)
        ns = "; ".join(f"{floors_words([lv])}: {' vs '.join(map(str, sorted(set(lc[lv][m]['ns']))))}" for lv in levels)
        rows.append(dict(base, scope="building", status="refused", mark=tag, item=HEATER_ITEM, level=None, check="",
                         places=_places_of([d for lv in levels for d in lc[lv][m]["drawings"] if d["marks"].get(m)]),
                         refused=f"{tag}: the plans print this tag ({ns}), but the water heater schedule has no row for it to check "
                                 "against, so no count is given"))
    return rows


# ══════════════════════════════════════════════════════════════════════════
# The pass
# ══════════════════════════════════════════════════════════════════════════

def run_plumbing(tracks: Sequence[Tuple[str, List[dict]]], open_page: Callable,
                 tick: Optional[Callable[[], Any]] = None) -> Dict[str, Any]:
    """Every plumbing row of the project, one track at a time. `tracks`: [(track, page dicts)] as the
    glyph pass builds them; `open_page(page dict)` -> a PlanPage. Never raises for one track: a track
    that fails writes one refused row."""
    rows: List[Dict[str, Any]] = []
    for track, pages in tracks:
        try:
            label = next((p.get("drawing_track_label") for p in pages if p.get("drawing_track_label")), None)
            rows += run_track(track, pages, open_page, label, tick)
        except Exception as e:
            rows.append({"record_type": RECORD_TYPE, "row_version": ROW_VERSION, "track": track, "scope": "set",
                         "status": "refused", "mark": "(all)", "item": "Plumbing fixtures", "level": None, "places": [],
                         "check": "", "verified": False,
                         "refused": f"the plumbing read failed for this set ({type(e).__name__}: {str(e)[:120] or 'no detail'}): "
                                    "nothing is counted"})
    counted = sum(1 for r in rows if r.get("status") == "counted")
    return {"rows": rows, "summary": {"counted_rows": counted, "refused_rows": sum(1 for r in rows if r.get("status") == "refused")}}


def unavailable(exc: BaseException, now: Any, project_id: Any = None) -> Dict[str, Any]:
    """The one marker row a failed step writes: never silent, never a count."""
    return {"record_type": RECORD_TYPE, "row_version": ROW_VERSION, "track": None, "scope": "set", "status": "refused",
            "mark": "(all)", "item": "Plumbing fixtures", "level": None, "places": [], "check": "", "verified": False,
            "refused": f"the plumbing read failed ({type(exc).__name__}: {str(exc)[:120] or 'no detail'}): nothing is counted"}


__all__ = ["COLLECTION", "RECORD_TYPE", "COUNT_BASIS", "TRADE", "FIXTURES", "DRAINS", "NOT_FIXTURES", "PLACEMENT",
           "norm_mark", "level_name", "sheet_kind", "is_arch_plan", "drawing_titles", "heater_schedule",
           "read_plan", "room_labels", "riser_diagrams", "agreed_title", "with_title_sources", "OTHERS", "drain_symbols", "run_track", "run_plumbing", "unavailable"]
