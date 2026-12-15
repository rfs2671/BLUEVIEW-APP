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


class Row(NamedTuple):
    set_key: str            # "filed" | "latest"
    trade: str              # plain trade name
    what: str
    qty: Optional[float]
    unit: str               # each | LF | SF
    checked: bool
    why: str                # "" when checked, else the short reason after "No - "


class NotChecked(NamedTuple):
    set_key: str
    trade: str
    what: str               # a short plain reason
    count: int


class Plain(NamedTuple):
    rows: List[Row]
    not_checked: List[NotChecked]
    height: Optional[dict]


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


def _level(s: str) -> str:
    return _title(s)


def _old_what(ln) -> str:
    item, tag = str(ln.item or "").strip(), str(ln.tag or "").strip()
    name = _title(item)
    t = tag if tag.lower() not in name.lower() else ""
    parts = [x for x in (t, name) if x]
    what = " - ".join(parts) if len(parts) > 1 and t else (parts[0] if parts else "")
    lvl = _level(ln.level) if ln.level else ""
    return f"{what} - {lvl}" if lvl else what


def short_reason(trade: str, reason: str) -> str:
    r = str(reason or "").lower()
    rules = (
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
    )
    for rx, txt in rules:
        if re.search(rx, r):
            return txt
    return "it could not be confirmed from the drawings"


def _height_text(height: Optional[dict]) -> str:
    if not height:
        return "not given"
    from lib.plan_project_settings import feet_inches
    return f"{feet_inches(height['inches'])} (given by {height.get('by')}, {height.get('at')})"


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


def plain(takeoff, height: Optional[dict] = None) -> Plain:
    rows: List[Row] = []
    for ln in takeoff.lines:
        rows.append(Row(which_set(ln.set_label), TRADE_NAME.get(ln.trade, ln.trade), _old_what(ln),
                        _num(ln.qty), _unit(ln.unit), True, ""))
    tr = takeoff.trades
    if tr is not None:
        status = defaultdict(set)
        for l in tr.lines:
            status[(l.track, l.item, l.basis)].add(l.status)
        confirmed_why = (f"floor height given by {height.get('by')}, not drawn"
                         if height else "floor height not drawn")
        for t in tr.totals:
            sk = which_set(t.track)
            if t.trade == "Walls":
                what = f"{t.item} - {_WALL_BASIS.get(t.basis, t.basis)}"
            elif t.trade == "Plumbing stacks":
                what = _STACK_ITEM.get(t.item, t.item)
            else:
                what = f"{t.item} (count)" if t.basis == "Count" else f"{t.item} - {t.basis}"
            if t.trade == "Structure" and "structure per the filed set" in t.track:
                what += " (structure is taken from the city-filed drawings)"
            unit = _unit(t.unit)
            conf = any(s != "Verified" for s in status.get((t.track, t.item, t.basis), ()))
            rows.append(Row(sk, TRADE_NAME.get(t.trade, t.trade), what, _num(t.qty), unit,
                            not conf, confirmed_why if conf else ""))
    order = {k: i for i, k in enumerate(TRADE_NAME)}
    rank = {k: i for i, k in enumerate(SET_ORDER)}
    inv = {v: k for k, v in TRADE_NAME.items()}
    rows.sort(key=lambda r: (rank[r.set_key], order.get(inv.get(r.trade, r.trade), 99)))
    nc: Dict[Tuple[str, str, str], int] = defaultdict(int)
    refused = [(which_set(l.set_label), l.trade, l.reason) for l in takeoff.refused]
    if tr is not None:
        refused += [(which_set(l.track), l.trade, l.reason) for l in tr.refused]
    for sk, trade, reason in refused:
        nc[(sk, TRADE_NAME.get(trade, trade), short_reason(trade, reason))] += 1
    notc = [NotChecked(sk, t, w, n) for (sk, t, w), n in sorted(
        nc.items(), key=lambda kv: (rank[kv[0][0]], list(TRADE_NAME.values()).index(kv[0][1])
                                    if kv[0][1] in TRADE_NAME.values() else 99, -kv[1]))]
    return Plain(rows, notc, height)


# ── the page ───────────────────────────────────────────────────────────────

_CSS = """
@page { size: A4; margin: 14mm 12mm; @bottom-right { content: counter(page) " / " counter(pages); font-size: 10pt; color: #444; } }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 11.5pt; color: #111; }
h1 { font-size: 20pt; margin: 0 0 2mm 0; }
.meta { font-size: 11pt; margin: 0 0 4mm 0; line-height: 1.5; }
h2 { font-size: 15pt; margin: 7mm 0 2mm 0; background: #e8eef5; padding: 2mm 3mm; break-after: avoid; }
h3 { font-size: 13pt; margin: 5mm 0 1.5mm 0; break-after: avoid; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-size: 10.5pt; border-bottom: 1.5pt solid #333; padding: 1.5mm 2mm; }
td { padding: 1.5mm 2mm; border-bottom: 0.5pt solid #bbb; vertical-align: top; }
tr { break-inside: avoid; }
td.n, th.n { text-align: right; white-space: nowrap; }
.no { color: #8a1c1c; font-weight: bold; }
.yes { color: #1d5e2a; }
ul { margin: 1mm 0 0 5mm; padding: 0; } li { margin: 0 0 1.5mm 0; }
"""


def html(p: Plain, *, project_name: str = "", generated: str = "", only: Optional[str] = None) -> str:
    e = _html.escape
    sets = [k for k in SET_ORDER if any(r.set_key == k for r in p.rows) and (only in (None, k))]
    out = [f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head><body>",
           "<h1>What to order</h1>",
           f"<p class='meta'><b>Project:</b> {e(project_name or '-')}<br>"
           f"<b>Drawings:</b> {e(' and '.join(SET_NAME[k] for k in sets) or '-')}<br>"
           f"<b>Date:</b> {e(generated or '-')}<br><b>Floor height:</b> {e(_height_text(p.height))}</p>"]
    for k in sets:
        out.append(f"<h2>{e(SET_NAME[k])}</h2>")
        trades = list(OrderedDict.fromkeys(r.trade for r in p.rows if r.set_key == k))
        for tname in trades:
            out.append(f"<h3>{e(tname)}</h3><table><tr><th>What</th><th class='n'>How much</th><th>Unit</th>"
                       "<th>Checked against drawings?</th></tr>")
            for r in p.rows:
                if r.set_key != k or r.trade != tname:
                    continue
                q = "" if r.qty is None else (f"{r.qty:,}" if isinstance(r.qty, int) else f"{r.qty:,.2f}")
                chk = "<span class='yes'>Yes</span>" if r.checked else f"<span class='no'>No</span> - {e(r.why)}"
                out.append(f"<tr><td>{e(r.what)}</td><td class='n'>{q}</td><td>{e(r.unit)}</td><td>{chk}</td></tr>")
            out.append("</table>")
    nc = [n for n in p.not_checked if only in (None, n.set_key)]
    total = sum(n.count for n in nc)
    out.append(f"<h2>Not checked ({total})</h2><ul>")
    for n in nc:
        out.append(f"<li><b>{e(SET_NAME[n.set_key])} - {e(n.trade)}:</b> {n.count} x {e(n.what)}</li>")
    out.append("</ul></body></html>")
    return "".join(out)


def sheet_rows(p: Plain, only: Optional[str] = None) -> List[tuple]:
    """(Trade, What, How much, Unit, Checked, set_key) for the workbook's first sheet."""
    return [(r.trade, r.what, r.qty, r.unit, "Yes" if r.checked else f"No - {r.why}", r.set_key)
            for r in p.rows if only in (None, r.set_key)]
