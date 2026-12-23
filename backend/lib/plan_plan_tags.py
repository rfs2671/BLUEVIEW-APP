"""TAGS THE PLANS PRINT THAT NO SCHEDULE MARK ANSWERS.

    census(floors, open_page, schedules, families)  -> set health items

Two things a plan can tag a door or a window with that lib.plan_openings does not count:

  a WIDTH     an oval holding 36" where another office would print a mark. Counted by width, as its own list, and
              tied to a schedule row only when exactly one door row has that width and every door row states one.
  a MARK      D-3 or W-2 on a set with no readable schedule of that kind. Counted as an unlisted mark, size not
              shown, only when every printed place of it on the sheet is a read tag (the unlisted-mark rule).

A count here is a count of TAGS on one plan sheet. It is added to a floor only when the sheet's title says which
floors it is (once for each, as a typical floor is), and nothing says where a door is.
Pure of the database.
"""
from __future__ import annotations

import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Sequence, Tuple

from lib import plan_openings as popen
from lib import plan_schedule_any as psa
from lib import plan_tag_symbols as pts

log = logging.getLogger(__name__)

KIND = "tags_counted_from_plans"
_WIDTH = re.compile(r"^(?:\d{2}\s*\"|\d\s*'\s*-?\s*\d{1,2}\s*\")$")
#: a door leaf or opening, inches; outside this a printed length is not a door tag
WIDTH_MIN, WIDTH_MAX = 18.0, 96.0
_MARK = re.compile(r"^(DR|D|WIN|W)-?\d{1,3}[A-Z]?$")
#: two tags of one width this close (points) may be the two leaves of one door
PAIR_PT = 45.0


def width_of(text: str):
    """The inches of a tag that is a door width, else None."""
    t = str(text or "").strip()
    if not _WIDTH.match(t):
        return None
    v = psa.inches(t)
    return v if v is not None and WIDTH_MIN <= v <= WIDTH_MAX else None


def _layer_tags(page) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "layer_kind", "shape"}] of the outlines on a door or window tag layer. A word belongs to
    an outline when its centre is inside it (a dimension running beside the oval is not in the tag)."""
    boxes: Dict[str, List[Any]] = defaultdict(list)
    for d in page.drawings:
        m = popen.IDEN_LAYER.search(d.get("layer") or "")
        if m:
            boxes["door" if m.group(1).upper() == "DOOR" else "window"].append(d["rect"])
    out = []
    words = pts.word_frame(page)[0] if boxes else None
    if boxes and words is None:
        return out
    for kind, bs in boxes.items():
        for c in popen._clusters(bs, popen.OUTLINE_LINK_PT):
            inside = sorted((w for w in words
                             if c[0] <= (w[1] + w[3]) / 2 <= c[2] and c[1] <= (w[2] + w[4]) / 2 <= c[3]),
                            key=lambda w: w[1])
            text = "".join(w[0] for w in inside).strip().upper()
            if text:
                out.append({"text": text, "x": (c[0] + c[2]) / 2, "y": (c[1] + c[3]) / 2,
                            "layer_kind": kind, "shape": None})
    return out


def page_tags(page) -> Tuple[List[Dict[str, Any]], bool]:
    """(tags, layered). A page with tag layers is read by them; else by its tag symbols."""
    tags = _layer_tags(page)
    if tags:
        return tags, True
    got = popen.tag_symbols_of(page)
    return [dict(s, layer_kind=None) for s in got["symbols"] if not s.get("table") and not s.get("grid")], False


def door_rows(schedules: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The door rows of every schedule that can be read."""
    out, seen = [], set()
    for s in schedules or []:
        name = str(s.get("name") or "").upper()
        if not popen.schedule_kind(name):
            continue
        for e in psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]:
            if e["kind"] == "door" and (e["mark"], e["width_in"]) not in seen:
                seen.add((e["mark"], e["width_in"]))
                out.append(e)
    return out


def link_width(inches: float, rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """{"mark": the one row, or None, "words": what can be said}. Never a silent match."""
    same = [e["mark"] for e in rows if e["width_in"] is not None and abs(e["width_in"] - inches) < 0.01]
    unstated = [e["mark"] for e in rows if e["width_in"] is None]
    if not rows:
        return {"mark": None, "words": "no door schedule row could be read"}
    if len(same) == 1 and not unstated:
        return {"mark": same[0], "words": f"the one door schedule row of this width is {same[0]}"}
    if not same and not unstated:
        return {"mark": None, "words": "no door schedule row has this width"}
    could = []
    if same:
        could.append("of this width: " + ", ".join(same))
    if unstated:
        could.append("with no stated width: " + ", ".join(unstated))
    return {"mark": None, "words": "which schedule row it is cannot be said (" + "; ".join(could) + ")"}


def _paired(places: Sequence[Tuple[float, float]]) -> int:
    """How many of these tags stand beside another of the same width."""
    return sum(any(i != j and math.hypot(x - a, y - b) <= PAIR_PT for j, (a, b) in enumerate(places))
               for i, (x, y) in enumerate(places))


def page_items(page, rows: Sequence[Dict[str, Any]], listed_kinds: set) -> List[Dict[str, Any]]:
    """[{"subject", "class": "width" | "mark", "count", "counted", "detail", ...}] for one plan page."""
    tags, layered = page_tags(page)
    widths: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    printed_as: Dict[float, str] = {}
    marks: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    # A PLAN WITHOUT TAG LAYERS has no way to say an oval round 24" is a door tag but the doors' own tags: a
    # sheet that tags doors by MARK does not also tag them by width, so its ovals round a length are something else
    by_mark = not layered and any((m := _MARK.match(t["text"])) and m.group(1) in ("D", "DR") for t in tags)
    for t in tags:
        v = width_of(t["text"])
        if v is not None and (t["layer_kind"] == "door" or (not layered and not by_mark and t["shape"] == "circle")):
            widths[v].append((t["x"], t["y"]))
            printed_as.setdefault(v, f'{v:g}"')
            continue
        m = _MARK.match(t["text"])
        if m and t.get("shape") != "diamond":
            kind = "door" if m.group(1) in ("D", "DR") else "window"
            if kind not in listed_kinds:
                marks[t["text"]].append(dict(t, kind=kind))
    out: List[Dict[str, Any]] = []
    for v, places in sorted(widths.items()):
        link = link_width(v, rows)
        pairs = _paired(places)
        counted = not pairs
        detail = link["words"]
        if pairs:
            detail = (f"{len(places)} tags read {printed_as[v]} and {pairs} of them stand side by side: whether two "
                      f"such tags are one door or two is not shown; {detail}")
        out.append({"subject": printed_as[v], "class": "width", "kind_of": "door", "width_in": v,
                    "count": len(places), "counted": counted, "mark": link["mark"], "detail": detail})
    if marks:
        printed = {} if layered else pts.printed_places(page, sorted(marks), tables=True)
        for mark, got in sorted(marks.items()):
            shapes = {g.get("shape") for g in got}
            short = len(printed.get(mark) or []) - len(got)
            why = None
            if short > 0:
                why = f"{short} printed place(s) of it are not read as a tag"
            elif len(shapes) > 1:
                why = "it is drawn in different shapes"
            out.append({"subject": mark, "class": "mark", "kind_of": got[0]["kind"], "count": len(got),
                        "counted": why is None, "mark": None,
                        "detail": why or f"no {got[0]['kind']} schedule was read: size not shown"})
    return out


def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
           schedules: Sequence[Dict[str, Any]], families: Dict[str, Dict[str, Any]], *,
           track: str = "filed") -> List[Dict[str, Any]]:
    """Set health items (kind KIND), one per tag per plan sheet. A sheet that cannot be read is said, never
    skipped in silence."""
    rows = door_rows(schedules)
    listed = {f.get("kind") for f in families.values() if f.get("tags") or f.get("numeric") or f.get("unproven")}
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for f in floors or []:
        p = f.get("arch_p") or {}
        sheet = str(p.get("sheet_number") or f"p{p.get('page_number')}")
        if sheet in seen:
            continue
        seen.add(sheet)
        try:
            items = page_items(open_page(p), rows, listed)
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("plan tags on %s not counted: %r", sheet, e)
            out.append({"kind": KIND, "sheet": sheet, "subject": "(all)", "track": track, "class": "unread",
                        "count": 0, "counted": False,
                        "detail": f"the door and window tags of {sheet} could not be read ({type(e).__name__})"})
            continue
        from lib.plan_glyph_pass import _own_levels
        levels = [str(x) for x in p.get("typical_levels") or _own_levels(p)]
        for it in items:
            out.append(dict(it, kind=KIND, sheet=sheet, track=track, floor=str(p.get("sheet_title") or ""),
                            levels=levels))
    return out
