"""The plain "What to order" list, from the takeoff's own lines (pure: no database, no PDF).

The reader is a contractor with no BIM or CAD background, possibly reading
English as a second language. This module changes WORDS, ORDER and LAYOUT only:
every quantity here is a quantity (or a per-set total) the detailed sheets of
the same file already carry; nothing is added, re-measured or re-rounded.

    plain(takeoff, height=...)   -> Plain(rows, not_checked, sets)
    which_set(label)             -> "filed" | "latest"
    SET_NAME                     {"filed": "City-filed drawings", "latest": "Latest drawings"}
    html(plain, project_name=..., generated=...)   the page the PDF is made from

Two drawing sets are never added together: every row names its set, and a file
can be cut to one set (`only_set`).
"""
from __future__ import annotations

import html as _html
import re
from collections import OrderedDict, defaultdict
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

SET_NAME = {"filed": "City-filed drawings", "latest": "Latest drawings"}
SET_ORDER = ("latest", "filed")

#: the old trade names -> the words on the plain page
TRADE_NAME = OrderedDict([
    ("Doors & windows", "Doors and windows"),
    ("Equipment", "Equipment"),
    ("Roof drains", "Roof drains"),
    ("Areas", "Room areas"),
    ("Walls", "Walls"),
    ("Plumbing stacks", "Plumbing pipes (stacks)"),
    ("Structure", "Structure"),
])

UNIT_NAME = {"ea": "each", "sq ft": "SF", "SF": "SF", "LF": "LF", "ids": "each", "Floor locations": "each"}

#: how a unit is WRITTEN on the page and the sheets; the stored unit stays LF / SF
SHOWN_UNIT = {"LF": "feet", "SF": "sq ft"}


def shown_unit(u: str) -> str:
    return SHOWN_UNIT.get(u, u)


INTRO = ("How many of each thing the drawings show, for the whole building. "
         "A red or yellow box means something needs your attention.")
CAVEAT_TITLE = "Check this line"

_WALL_BASIS = {
    "Gross LF (framing, plus headers)": "Wall length (doors included)",
    "Gross LF (measured wall runs)": "Wall length (doors included; some door headers not counted)",
    "Net LF (sheetrock)": "Wall length (doors taken out)",
    "Openings matched (LF)": "Door and window widths taken out",
    "Gross SF (framing, plus headers)": "Wall area (doors included)",
    "Gross SF (measured wall runs)": "Wall area (doors included; some door headers not counted)",
    "Net SF (sheetrock)": "Wall area (doors taken out)",
}
_STACK_ITEM = {
    "Distinct stack IDs located": "Pipe stacks found (each numbered stack once)",
    "Stack-floor locations (a riser counted once per floor)": "Pipe stack positions (every floor counted)",
}


FLOORS = ("1", "2", "3", "4", "Mezz", "Roof")


AT_LEAST_WHY = "At least this many - some tags on the drawing could not be read"
AT_LEAST_NAME = " (at least)"


class Item(NamedTuple):
    set_key: str            # "filed" | "latest"
    trade: str              # plain trade name
    what: str               # the item, in plain words
    qty: Optional[float]    # the whole building; None when the item is not checked
    unit: str               # each | LF | SF
    checked: bool
    why: str                # "" when checked
    floors: Tuple[Tuple[str, float], ...] = ()   # (floor, qty) the total is the sum of
    minimum: bool = False   # "at least": some tags on the drawing could not be read
    caveat: str = ""        # a checked number that still carries a plain warning

    @property
    def checked_text(self) -> str:
        if self.minimum:
            return AT_LEAST_WHY
        if self.checked:
            return f"Yes - {self.caveat}" if self.caveat else "Yes"
        return self.why if self.why.startswith(("Not checked", "Not given")) else f"No - {self.why}"


class NotChecked(NamedTuple):
    set_key: str
    trade: str
    what: str               # a short plain reason
    count: int
    kind: str = "gap"      # "gap": items left out of a total; "sf": the wall square feet line


class PrintedRoom(NamedTuple):
    """A room area the drawing PRINTS that nothing measured: never in a total,
    never "checked" (lib.plan_areas.stated_text says how it is stated)."""
    set_key: str
    unit: str               # the apartment its table heading names, "" at floor level
    name: str
    kind: str               # twice | plan | table | refused
    sentence: str           # what a contractor reads, with the printed figure
    sheets: str
    detail: str             # the engineer's reason; never leads a line
    figure: Optional[float] = None


class Plain(NamedTuple):
    rows: List[Item]
    not_checked: List[NotChecked]
    height: Optional[dict]
    printed: Tuple[PrintedRoom, ...] = ()

    def floors_used(self) -> List[str]:
        used = {f for r in self.rows for f, _q in r.floors}
        return [f for f in FLOORS if f in used] + sorted(used - set(FLOORS))


def which_set(label: str) -> str:
    return "filed" if "filed" in str(label or "").lower() and "owner" not in str(label or "").lower() else "latest"


def _title(s: str) -> str:
    s = re.sub(r"\s+SCHEDULE\b", "", str(s or ""), flags=re.I).strip()
    return s[:1].upper() + s[1:].lower() if s else s


def _unit(u: str) -> str:
    return UNIT_NAME.get(u, u)


def _num(q):
    if q is None:
        return None
    return int(q) if float(q).is_integer() else q


def short_reason(trade: str, reason: str) -> str:
    r = str(reason or "").lower()
    rules = (
        (r"^not stated: the (plan|apartment table)", "the plan's labels and the apartment table print different areas for the same room"),
        (r"^not stated: a figure", "the room name printed with the figure could not be read whole"),
        (r"^printed (on|in) the", "the area is printed on the drawing and was not measured (listed under the printed room areas)"),
        (r"no wall-type tag|tag names no wall|leader reaches no wall", "the wall type is not marked on the drawing"),
        (r"scale was assumed|scale not verified|no verified scale|scale not recorded", "the drawing scale is not confirmed"),
        (r"registration|offset .* holds|best peak|margin", "the drawing sheets could not be lined up with each other"),
        (r"no width and height printed|no width and height", "door or window size is not printed in a schedule"),
        (r"tag or symbol .* could not be read|could not be read", "a tag on the drawing could not be read"),
        (r"on no riser|cross-check", "the pipe is not on the riser drawing"),
        (r"tag and the pipe disagree|points at a", "the pipe tag and the pipe drawing disagree"),
        (r"not located|no pipe circle", "the pipe could not be found on the drawing"),
        (r"printed room areas|printed .* sq ft|no area is printed", "the printed room area and the drawn room do not agree"),
        (r"no identifier column|cannot be counted", "the schedule has no item numbers, so items cannot be counted"),
        (r"no located symbols", "no symbol was found on the drawing"),
        (r"legend symbol count", "symbol counts are not yet checked against a benchmark"),
        (r"light fixture", "fixture counts are not yet checked against a benchmark"),
        (r"no length on the row", "a wall run has no length on the drawing"),
        (r"sheet refused", "the drawing sheet could not be used"),
        (r"no wall type", "the wall type is not marked on the drawing"),
        (r"could not classify", "a wall could not be told apart as braced frame or bearing wall"),
        (r"no row in the shear wall schedule", "the shear wall is not in the shear wall schedule"),
        (r"shear wall .* is not verified", "its shear wall is not confirmed"),
        (r"not placed|no placement|placement", "the item could not be placed on the plan"),
    )
    for rx, txt in rules:
        if re.search(rx, r):
            return txt
    return "it could not be confirmed from the drawings"


def only_set(takeoff, which: Optional[str]):
    """The takeoff cut to one drawing set ("filed" or "latest"); None keeps both."""
    if which not in ("filed", "latest"):
        return takeoff
    keep = lambda lab: which_set(lab) == which  # noqa: E731
    tr = takeoff.trades
    if tr is not None:
        tr = type(tr)([l for l in tr.lines if keep(l.track)], [l for l in tr.refused if keep(l.track)],
                      [t for t in tr.totals if keep(t.track)], [o for o in tr.openings if keep(o.track)])
    return takeoff._replace(lines=[l for l in takeoff.lines if keep(l.set_label)],
                            refused=[l for l in takeoff.refused if keep(l.set_label)], trades=tr)


# ── names ──────────────────────────────────────────────────────────────────

_NOUN = {"ROOMS PTAC UNITS": "room AC unit", "EXHAUST FAN": "exhaust fan", "WALL ELECTRIC UNIT HEATER": "wall electric heater",
         "WINDOW": "window", "INTERIOR DOOR": "interior door", "EXTERIOR DOOR": "exterior door"}


def item_name(item: str, tag: str) -> str:
    """'INTERIOR DOOR SCHEDULE' + 'type F' -> 'Type F interior door'; 'EXHAUST FAN SCHEDULE' + 'EF-1' -> 'EF-1 exhaust fan'."""
    item, tag = str(item or "").strip(), str(tag or "").strip()
    m = re.fullmatch(r"Apartment (NET|GROSS)", item, re.I)
    if m:
        return f"Apartment {tag} {m.group(1).lower()} area"
    key = re.sub(r"\s+SCHEDULE\b", "", item, flags=re.I).strip().upper()
    if key in _NOUN or item.upper().endswith("SCHEDULE"):
        noun = _NOUN.get(key, key.lower())
        t = tag[:1].upper() + tag[1:] if tag else ""
        return f"{t} {noun}".strip()
    if tag and tag.lower() != item.lower():
        return f"{_title(item)} {tag}"
    return _title(item) or tag


_FLOOR_RX = (("1", r"\b(first|1st)\b"), ("2", r"\b(second|2nd)\b"), ("3", r"\b(third|3rd)\b"),
             ("4", r"\b(fourth|4th)\b"), ("Mezz", r"\bmezz"), ("Roof", r"\b(roof|bulk ?head|bulkead)\b"))


def floor_key(level: str) -> str:
    l = str(level or "").lower()
    for k, rx in _FLOOR_RX:
        if re.search(rx, l):
            return k
    return "Other"


def _r(q):
    return None if q is None else (int(q) if float(q).is_integer() else round(float(q), 2))


WALL_AREA_ITEM = "Wall square feet"
WALL_HEIGHT_WHY = "Not given – the ceiling height is not on the drawings"


def is_sf_refusal(reason: str) -> bool:
    return str(reason or "").startswith("Square feet not given")

_PLURAL = {"Post": "Posts", "Beam": "Beams", "Header": "Headers", "Hold-down": "Hold-downs", "Joist bay": "Joist bays",
           "Shear wall": "Shear walls", "Bearing wall": "Bearing walls"}


def plain(takeoff, height: Optional[dict] = None) -> Plain:
    """One row per item for the whole building. An old line set for one item is its floor rows
    (summed) and, where the source states one, a building total: the two must agree, and
    only one number is printed."""
    rows: List[Item] = []
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for ln in takeoff.lines:
        groups.setdefault((which_set(ln.set_label), ln.trade, ln.item, ln.tag, ln.unit), []).append(ln)
    for (sk, trade, item, tag, unit), lns in groups.items():
        floors: Dict[str, float] = OrderedDict()
        building = None
        other = 0.0
        for ln in lns:
            q = float(ln.qty or 0)
            if ln.scope == "Floor":
                f = floor_key(ln.level)
                floors[f] = floors.get(f, 0.0) + q
            elif ln.scope == "Building":
                building = (building or 0.0) + q
            else:
                other += q
        name = item_name(item, tag)
        tname = TRADE_NAME.get(trade, trade)
        mn = any(getattr(ln, "minimum", False) for ln in lns)
        if floors:
            tot = sum(floors.values())
            if building is not None and abs(building - tot) > 1e-6:
                rows.append(Item(sk, tname, name, None, _unit(unit), False, "Not checked – floors and total disagree"))
                continue
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r(tot), _unit(unit), not mn, "",
                             tuple((f, _r(v)) for f, v in floors.items()), minimum=mn))
        else:
            rows.append(Item(sk, tname, name + (AT_LEAST_NAME if mn else ""), _r((building or 0.0) + other),
                             _unit(unit), not mn, "", (), minimum=mn))
    tr = takeoff.trades
    if tr is not None:
        wall: "OrderedDict[tuple, dict]" = OrderedDict()
        for l in tr.lines:
            if l.trade != "Walls" or not l.basis.startswith("Gross"):
                continue
            kind = "area" if l.basis.startswith("Gross SF") else "length"
            d = wall.setdefault((which_set(l.track), l.item, kind), {"fl": OrderedDict(), "conf": False, "unit": l.unit, "meas": []})
            f = floor_key(l.level)
            d["fl"][f] = d["fl"].get(f, 0.0) + float(l.qty or 0)
            d["conf"] = d["conf"] or l.status != "Verified"
            if "measured wall runs" in l.basis and f not in d["meas"]:
                d["meas"].append(f)
        for (sk, item, kind), d in wall.items():
            tot = sum(d["fl"].values())
            if kind == "area":
                if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
                    rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, _unit(d["unit"]), False, WALL_HEIGHT_WHY))
                continue
            what = f"{item} (length)"
            cav = ""
            if d["meas"] and not d["conf"]:
                where = ", ".join(d["meas"])
                cav = (f"some door headers are not counted (floor{'s' if len(d['meas']) > 1 else ''} {where}); "
                       "a framer must add those headers")
            rows.append(Item(sk, TRADE_NAME["Walls"], what, _r(tot), _unit(d["unit"]), not d["conf"],
                             "", tuple((f, _r(v)) for f, v in d["fl"].items()), caveat=cav))
        for t in tr.totals:
            if t.trade == "Walls":
                continue
            sk = which_set(t.track)
            if t.trade == "Plumbing stacks":
                what = _STACK_ITEM.get(t.item, t.item)
            else:
                what = _PLURAL.get(t.item, t.item)
            if t.trade == "Structure" and "structure per the filed set" in t.track:
                what += " (from the city-filed drawings)"
            rows.append(Item(sk, TRADE_NAME.get(t.trade, t.trade), what, _r(t.qty), _unit(t.unit), True, ""))
    order = {v: i for i, v in enumerate(TRADE_NAME.values())}
    rank = {k: i for i, k in enumerate(SET_ORDER)}
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    nc: Dict[Tuple[str, str, str], int] = defaultdict(int)
    refused = [(which_set(l.set_label), l.trade, l.reason) for l in takeoff.refused]
    if tr is not None:
        refused += [(which_set(l.track), l.trade, l.reason) for l in tr.refused]
    sf_types: Dict[str, set] = defaultdict(set)
    sf_lines = [(which_set(l.track), l.item) for l in (tr.refused if tr is not None else []) if is_sf_refusal(l.reason)]
    for sk, item in sf_lines:
        sf_types[sk].add(item)
    printed: List[PrintedRoom] = []
    for l in takeoff.refused:
        if getattr(l, "stated", ""):
            sent, _, det = l.reason.partition(" Detail: ")
            who = str(l.tag or "")
            unit = who if who and who != l.item else ""
            printed.append(PrintedRoom(which_set(l.set_label), unit, str(l.item or ""), l.stated, sent, l.sheets,
                                       det, l.stated_sf))
    for sk, trade, reason in refused:
        if is_sf_refusal(reason):
            continue            # square-foot refusals are not walls left out of the length totals
        nc[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason))] += 1
    for sk in sf_types:
        if not any(r.set_key == sk and r.what == WALL_AREA_ITEM for r in rows):
            rows.append(Item(sk, TRADE_NAME["Walls"], WALL_AREA_ITEM, None, "SF", False, WALL_HEIGHT_WHY))
    rows.sort(key=lambda r: (rank[r.set_key], order.get(r.trade, 99)))
    notc = [NotChecked(sk, t, w, n) for (sk, t, w), n in sorted(
        nc.items(), key=lambda kv: (rank[kv[0][0]], order.get(kv[0][1], 99), -kv[1]))]
    for sk in sorted(sf_types, key=lambda k: rank[k]):
        n = len(sf_types[sk])
        notc.append(NotChecked(sk, TRADE_NAME["Walls"], f"Wall square feet: {WALL_HEIGHT_WHY[0].lower() + WALL_HEIGHT_WHY[1:]} ({n} wall type{'s' if n != 1 else ''})", n, "sf"))
    notc.sort(key=lambda n: (rank[n.set_key], order.get(n.trade, 99), n.kind == "sf"))
    printed.sort(key=lambda q: (rank[q.set_key], q.unit == "", q.unit, q.name, q.figure or 0.0))
    return Plain(rows, notc, height, tuple(printed))


# ── the page ───────────────────────────────────────────────────────────────

_CSS = """
@page { size: A4; margin: 8mm 10mm; @bottom-right { content: counter(page) " / " counter(pages); font-size: 10pt; color: #444; } }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 10pt; color: #111; }
h1 { font-size: 18pt; margin: 0 0 1mm 0; }
.meta { font-size: 11pt; margin: 0 0 1.5mm 0; line-height: 1.45; }
.intro { font-size: 10pt; margin: 0 0 2mm 0; color: #333; }
h2 { font-size: 12.5pt; margin: 2.5mm 0 1mm 0; background: #e8eef5; padding: 1.2mm 2.5mm; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 2.2mm 0 0.3mm 0; break-after: avoid; }
table { width: 100%; border-collapse: collapse; }
td.i { white-space: nowrap; }
td.g, th.g { border-left: 1.2pt solid #888; }
th { text-align: left; font-size: 10pt; border-bottom: 1.2pt solid #333; padding: 0.8mm 1.6mm; }
td { padding: 0.5mm 1.6mm; border-bottom: 0.4pt solid #ccc; vertical-align: top; }
tr { break-inside: avoid; }
td.n, th.n { text-align: right; white-space: nowrap; }
.no { color: #8a1c1c; font-weight: bold; }
.yes { color: #1d5e2a; }
.warn { color: #7a4a00; font-weight: bold; }
.gap { color: #7a1818; background: #fbecec; border-left: 1.6mm solid #b03030; font-weight: bold; margin: 0.8mm 0 0 0; padding: 1mm 2.5mm; font-size: 10pt; }
.hdrnote { color: #5c3900; background: #fdf3dc; border-left: 1.6mm solid #c98a00; margin: 0.8mm 0 0 0; padding: 1mm 2.5mm; font-size: 10pt; }
.small { font-size: 10pt; color: #333; margin: 1.5mm 0 0 0; }
.pb { break-before: page; }
ul { margin: 1mm 0 0 5mm; padding: 0; } li { margin: 0 0 0.4mm 0; }
"""


PRINTED_TITLE = "Room areas printed on the drawings (not measured)"
PRINTED_INTRO = ("These areas are printed on the drawings. Nobody measured them, and they are NOT in any "
                 "total above. Where a plan label and the apartment table print the same figure it says so.")


def printed_who(q: "PrintedRoom") -> str:
    return f"Apartment {q.unit}" if q.unit else "Floor level"

def summary(p: Plain) -> dict:
    """The two numbers the screen's Quantities card says, counted from the SAME Plain the PDF and the workbook's first
    sheet are printed from: `checked` = rows whose number is shown as checked ("Yes"), `not_checked` = the PDF's
    "Not checked (N)" total. Read only; nothing here is a new measurement."""
    return {"checked": sum(1 for r in p.rows if r.checked), "not_checked": sum(n.count for n in p.not_checked)}


def floor_label(f: str) -> str:
    return f"Floor {f}" if f.isdigit() else f


def trades_for(p: Plain, k: str) -> List[str]:
    """Every trade that has a row or a not-checked item in set k, in page order."""
    have = {r.trade for r in p.rows if r.set_key == k} | {n.trade for n in p.not_checked if n.set_key == k}
    order = list(TRADE_NAME.values())
    return sorted(have, key=lambda t: order.index(t) if t in order else 99)


def trade_heading(trade: str) -> str:
    return "Walls (typed walls only)" if trade == TRADE_NAME["Walls"] else trade


#: what one left-out item IS, by trade: (one, many); anything else is "item(s)"
_LEFT_OUT = {"Doors and windows": ("door or window", "doors or windows"), "Equipment": ("unit", "units"),
             "Roof drains": ("roof drain", "roof drains"), "Room areas": ("room", "rooms"),
             "Walls": ("wall", "walls"), "Plumbing pipes (stacks)": ("pipe stack", "pipe stacks"),
             "Structure": ("structural item", "structural items")}


def left_out_words(trade: str, count: int) -> str:
    one, many = _LEFT_OUT.get(trade, ("item", "items"))
    return f"{count} {one if count == 1 else many}"


def not_in_totals(p: Plain, k: str, trade: str):
    """(N, the red line) for the not-checked items of one trade in one set, or None. The counts
    are the ones in the Not checked list, grouped the same way."""
    ns = [n for n in p.not_checked if n.set_key == k and n.trade == trade and n.kind == "gap"]
    if not ns:
        return None
    return sum(n.count for n in ns), "Not in these totals: " + "; ".join(f"{left_out_words(n.trade, n.count)} \u2013 {n.what}" for n in ns)


def _fmt(q) -> str:
    if q is None:
        return ""
    return f"{q:,}" if isinstance(q, int) else f"{q:,.2f}"


def _sets(p: Plain, only: Optional[str]) -> List[str]:
    return [k for k in SET_ORDER if any(r.set_key == k for r in p.rows) and only in (None, k)]


FOOTNOTE = ("Counts are for the whole building. Wall lengths do not include the header over a door "
            "that could not be matched on the drawing.")


def html(p: Plain, *, project_name: str = "", generated: str = "", only: Optional[str] = None) -> str:
    e = _html.escape
    sets = _sets(p, only)
    floors = p.floors_used()
    out = [f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>",
           "<h1>What to order</h1>",
           f"<p class='meta'><b>Project:</b> {e(project_name or '-')} &nbsp;&nbsp; <b>Date:</b> {e(generated or '-')}<br>"
           f"<b>Drawings:</b> {e(' and '.join(SET_NAME[k] for k in sets) or '-')}</p>"
           f"<p class='intro'>{e(INTRO)}</p>"]
    for si, k in enumerate(sets):
        out.append(f"<h2>{e(SET_NAME[k])}</h2>")
        for tname in trades_for(p, k):
            trs = [r for r in p.rows if r.set_key == k and r.trade == tname]

            def chk(r):
                return (f"<span class='warn'>Yes, see note below</span>" if r.caveat else "<span class='yes'>Yes</span>") if r.checked else f"<span class='no'>{e(r.checked_text)}</span>"
            if not trs:
                out.append(f"<h3>{e(trade_heading(tname))}</h3>")
            elif len(trs) > 5 and not any(r.caveat for r in trs):           # long lists go two side by side to keep the page short
                half = (len(trs) + 1) // 2
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:31%'><col style='width:12%'><col style='width:7%'>"
                           "<col style='width:31%'><col style='width:12%'><col style='width:7%'></colgroup>"
                           "<tr><th width='31%'>Item</th><th width='12%' class='n'>How many</th><th width='7%'>Each one checked?</th>"
                           "<th width='31%' class='g'>Item</th><th width='12%' class='n'>How many</th><th width='7%'>Each one checked?</th></tr>")
                for i in range(half):
                    cells = ""
                    for j, r in enumerate((trs[i], trs[i + half] if i + half < len(trs) else None)):
                        g = " g" if j else ""
                        cells += (f"<td class='i{g}'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)} {e(shown_unit(r.unit))}</td><td>{chk(r)}</td>"
                                  if r else f"<td class='{g.strip()}'></td><td></td><td></td>")
                    out.append(f"<tr>{cells}</tr>")
            else:
                out.append(f"<h3>{e(trade_heading(tname))}</h3><table><colgroup><col style='width:52%'><col style='width:11%'><col style='width:7%'>"
                           "<col style='width:30%'></colgroup><tr><th width='52%'>Item</th><th width='11%' class='n'>How many</th><th width='7%'>Unit</th><th width='30%'>Each one checked?</th></tr>")
                for r in trs:
                    out.append(f"<tr><td class='i'>{e(r.what)}</td><td class='n'>{_fmt(r.qty)}</td><td>{e(shown_unit(r.unit))}</td><td>{chk(r)}</td></tr>")
                    if r.caveat and r.checked:
                        out.append(f"<tr><td colspan='4'><div class='hdrnote'><b>{CAVEAT_TITLE}:</b> {e(r.what)} - {e(r.caveat)}.</div></td></tr>")
            if trs:
                out.append("</table>")
            nit = not_in_totals(p, k, tname)
            if nit:
                out.append(f"<p class='gap'>{e(nit[1])}</p>")
    out.append(f"<p class='small'>{e(FOOTNOTE)}</p>")
    pk = [k for k in SET_ORDER if any(q.set_key == k for q in p.printed) and only in (None, k)]
    if pk:
        out.append(f"<h2>{e(PRINTED_TITLE)}</h2><p class='intro'>{e(PRINTED_INTRO)}</p>")
        for k in pk:
            out.append((f"<h3>{e(SET_NAME[k])}</h3>" if len(pk) > 1 else "")
                       + "<table><tr><th>Apartment</th><th>Room</th><th>What the drawing prints</th><th>Sheet</th></tr>")
            for q in p.printed:
                if q.set_key == k:
                    cls = "no" if q.kind in ("refused", "unread") else ""
                    out.append(f"<tr><td>{e(printed_who(q))}</td><td>{e(q.name.title())}</td>"
                               f"<td class='{cls}'>{e(q.sentence)}</td><td>{e(q.sheets)}</td></tr>")
            out.append("</table>")
    out.append("<h1 class='pb'>By floor</h1><p class='intro'>The same numbers, split by floor. The last column is the whole building.</p>")
    for k in sets:
        out.append((f"<h2>{e(SET_NAME[k])}</h2>" if len(sets) > 1 else "") + "<table><tr><th>Item</th>"
                   + "".join(f"<th class='n'>{e(floor_label(f))}</th>" for f in floors) + "<th class='n'>Whole building</th></tr>")
        for r in p.rows:
            if r.set_key == k and r.floors:
                d = dict(r.floors)
                out.append(f"<tr><td>{e(r.what)}{'' if r.unit == 'each' or r.what.endswith('(length)') else ' (' + e(shown_unit(r.unit)) + ')'}</td>"
                           + "".join(f"<td class='n'>{_fmt(d.get(f))}</td>" for f in floors)
                           + f"<td class='n'><b>{_fmt(r.qty)}</b></td></tr>")
        out.append("</table>")
    nc = [n for n in p.not_checked if only in (None, n.set_key)]
    out.append(f"<h2>Not checked ({sum(n.count for n in nc)})</h2><p class='intro'>These are NOT in the numbers above. Please check them by hand on the drawings.</p><ul>")
    for n in nc:
        out.append(f"<li><b>{(e(SET_NAME[n.set_key]) + ' - ') if len(sets) > 1 else ''}{e(n.trade)}:</b> {(str(n.count) + ' x ') if n.kind == 'gap' else ''}{e(n.what)}</li>")
    out.append("</ul></body></html>")
    return "".join(out)
