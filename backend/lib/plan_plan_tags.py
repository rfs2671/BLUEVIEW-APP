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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_door_leaves as dl
from lib import plan_openings as popen
from lib import plan_schedule_any as psa
from lib import plan_tag_symbols as pts
from lib.plan_records import schedule_proven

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
            text = tag_text([w[0] for w in inside])
            if text:
                out.append({"text": text, "x": (c[0] + c[2]) / 2, "y": (c[1] + c[3]) / 2,
                            "layer_kind": kind, "shape": None})
    return out


def tag_text(words: Sequence[str]) -> str:
    """What the tag says. A dimension drawn across the oval puts a second length inside it: one door-sized width
    with only lengths under a foot beside it is that width."""
    sizes = [w.strip() for w in words if width_of(w.strip().upper()) is not None]
    rest = [w.strip() for w in words if width_of(w.strip().upper()) is None]
    if len(sizes) == 1 and rest and all(re.fullmatch(r'(?:[1-9]|1[01])"', w) for w in rest):
        return sizes[0].upper()
    return "".join(words).strip().upper()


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
    fams = popen.families(schedules or [])              # whose width a mark has is decided there, once
    for s in psa.expand_schedules(schedules or []):     # the families' own records, so a line joins by their names
        name = str(s.get("name") or "").strip().upper()
        if not popen.schedule_kind(name) or psa.is_hardware(name) or not schedule_proven(s.get("tier")):
            continue
        for e in psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]:
            f = fams.get(name) or {}
            two = e["mark"] in (f.get("two_rows") or {})
            e = dict(e, width_in=(f.get("widths") or {}).get(e["mark"]), height_in=None if two else e["height_in"])
            if e["kind"] == "door" and (e["mark"], e["width_in"]) not in seen:
                seen.add((e["mark"], e["width_in"]))
                out.append(dict(e, family=name, sheet=s.get("sheet_number")))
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


def _size_words(n: int, width) -> str:
    return f'pair of {width:g}" doors' if n == 2 else f'{width:g}" doors'


def drawn_doors(page, tags: Sequence[Dict[str, Any]], door_marks: Sequence[str],
                missed: Optional[List[Dict[str, Any]]] = None):
    """(openings, why). The doors drawn on the page, each given the door tag that names it: a printed door mark, or a
    width tag. `why` is set when they cannot be read (then nothing is said about how many there are)."""
    boxes = pts.word_frame(page)[0]
    if boxes is None:
        return None, "its words and its drawing are in different frames"
    ppi = dl.sheet_scale(boxes)
    if not ppi:
        return None, "the sheet prints no one scale to measure a door against"
    found = dl.openings(page, boxes, ppi)
    # a door is tagged when a mark the schedule DECLARES stands at it, whatever the mark's shape
    named = [{"text": t["text"], "x": t["x"], "y": t["y"]} for t in tags
             if width_of(t["text"]) is not None or _door_tag(t["text"], door_marks)]
    # (by its printed text alone only where the text could be nothing else: a bare number is also a room number and a
    # bare letter a grid line, so those take a door only from a tag symbol)
    worded = sorted(m for m in door_marks if re.search(r"\d", m) and re.search(r"[A-Z]", m))
    for mark, places in pts.printed_places(page, worded).items() if worded else ():
        named += [{"text": mark, "x": x, "y": y} for x, y in places
                  if not any(n["text"] == mark and math.hypot(n["x"] - x, n["y"] - y) < 12 for n in named)]
    loose = dl.claim(found, named, ppi)
    _may_be(found, [t for t in loose if width_of(t["text"]) is None], ppi)
    for o in found:
        if o["tags"] and width_of(o["tags"][0]["text"]) is None and dl.out_of_place(o, ppi, page.drawings):
            loose += o["tags"]
            o.update(may_be=o["tags"][0]["text"], tags=[], far=True)
    if missed is not None:
        missed += loose
    page.size_doors, page.size_loose = found, loose     # read once more by lib.plan_size_questions, from the same page
    return found, None


def _door_tag(text: str, door_marks: Sequence[str]) -> bool:
    m = _MARK.match(text)
    return text in door_marks or bool(m and m.group(1) in ("D", "DR"))


def _may_be(found: Sequence[Dict[str, Any]], loose: Sequence[Dict[str, Any]], ppi: float) -> None:
    """A door mark no door is in reach of is still counted as a tag, so the nearest untagged door a little further
    off may be the one it names: that door is asked about, not counted a second time. One door to a mark."""
    taken: set = set()
    for t in loose:
        near = [(dl._opening_dist(o, (t["x"], t["y"])), i) for i, o in enumerate(found)
                if not o["tags"] and i not in taken]
        near = [x for x in near if x[0] <= 2 * dl.TAG_REACH_IN * ppi]
        if near:
            i = min(near)[1]
            taken.add(i)
            found[i]["may_be"] = t["text"]


def understood(found: Sequence[Dict[str, Any]]) -> bool:
    """At least half of what the reader takes for doors on the sheet is tied to something printed: a door tag, or a
    width that agrees with the drawn leaf. Below that it is reading some other linework as doors."""
    return 2 * sum(bool(o["tags"]) or o["width_in"] is not None for o in found) >= len(found)


#: the leaf widths doors are made in, inches
STOCK_IN = (18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 40, 42, 48)
#: the sheet's scale is proven by the drawing itself when this many doors on it print the width they are drawn
PROOF_DOORS = 3


def _places(found: Sequence[Dict[str, Any]]) -> List[List[float]]:
    return [[round(v, 1) for v in o["box"]] for o in found]


def _from_drawing(o: Dict[str, Any], proven: Sequence[Tuple[float, float]]):
    """The stock width the drawn leaf says, or None. A sheet's proven doors say how much its drawing leaves off a
    leaf (a frame's stops), and a narrow closet door is not drawn as a wide door is: the doors drawn nearest this
    one's length answer. `proven` is [(drawn leaf, printed width)]."""
    d = o["drawn_in"]
    close = min(abs(leaf - d) for leaf, _w in proven)
    off = sorted(w - leaf for leaf, w in proven if abs(leaf - d) <= close + 1.0)
    got = d + off[len(off) // 2]
    near = min(STOCK_IN, key=lambda w: abs(w - got))
    return near if abs(near - got) <= 2.0 else None


def untagged_items(found: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The doors no tag names: a count for each settled width; one question for each width the drawing alone gives;
    the elevator doors, as elevator doors; and everything else that may be a door, named with its place."""
    printed = [(o["drawn_in"], o["width_in"]) for o in found if o["width_in"] is not None]
    proven = len(printed) >= PROOF_DOORS
    by: Dict[Tuple[int, float], List[Dict[str, Any]]] = defaultdict(list)
    about: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    lifts, asked = [], []
    for o in found:
        if o["tags"]:
            continue
        if o.get("elevator"):
            lifts.append(o)
        elif o.get("may_be"):
            asked.append(dict(o, why=f"may be the door the tag {o['may_be']} names, which is counted as a tag"
                                       + (f'; {o["width_in"]:g}" is printed at it' if o.get("far") and o["width_in"] is not None else "")))
        elif o["width_in"] is not None:
            by[(o["n"], o["width_in"])].append(o)
        elif proven and o.get("unprinted") and (o["gaps"] or o["on_layer"]) and _from_drawing(o, printed):
            about[(o["n"], _from_drawing(o, printed))].append(o)
        else:
            asked.append(o)
    base = {"class": "untagged", "kind_of": "door", "mark": None}
    out = [dict(base, subject=_size_words(n, w), width_in=w, count=len(os_), counted=True, places=_places(os_),
                detail="a door drawn with no tag: its width is printed at it and agrees with what is drawn")
           for (n, w), os_ in sorted(by.items())]
    for (n, w), os_ in sorted(about.items()):
        k = len(os_)
        words = f'pair of {w}" doors' if n == 2 else f'{w}" doors'
        head = f"{k} doors have no tag and are not in this count" if k > 1 else "1 door has no tag and is not in this count"
        out.append(dict(base, subject=f"about {words}, from the drawing", confirm_width_in=w, leaves=n, count=k,
                        counted=False, places=_places(os_),
                        detail=f"{head}: no width is printed; drawn about {w}\" from the drawing (one answer settles "
                               f"all {k})"))
    shafts = max((o.get("shafts") or 0 for o in found), default=0)
    if lifts or shafts:
        k, at = len(lifts), sum(bool(o.get("elevator")) for o in found)
        whole = k > 0 and at == shafts
        out.append(dict(base, subject="Elevator doors", kind_of="elevator door", count=k, counted=whole,
                        places=_places(lifts), **{"class": "elevator"},
                        detail=("one at each shaft labelled ELEVATOR, on their own line and not among the doors"
                                if whole else
                                f"{shafts} shaft(s) are labelled ELEVATOR and {at} elevator door(s) are read: "
                                f"not a count")))
    if asked:
        why = defaultdict(int)
        for o in asked:
            why[o["why"]] += 1
        n = len(asked)
        head = f"{n} doors have no tag and are not in this count" if n > 1 else "1 door has no tag and is not in this count"
        out.append(dict(base, subject="width not read", count=n, counted=False, places=_places(asked),
                        detail=head + ": " + "; ".join(f"{k} ({v})" for k, v in sorted(why.items()))))
    return out


def tags_with_no_door(missed: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The door tags no drawn opening is in reach of."""
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in missed:
        by[t["text"]].append(t)
    return [{"subject": text, "class": "tag_no_door", "kind_of": "door", "count": len(ts), "counted": False,
             "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
             "detail": f"{len(ts)} tag(s) reading {text} have no door drawn beside them that could be read"}
            for text, ts in sorted(by.items())]


def settle_pairs(found: Sequence[Dict[str, Any]], text_width: float, places: Sequence[Tuple[float, float]]):
    """{1: single doors, 2: pair doors} when every tag of this width has its own drawn leaf of that width, else None."""
    mine = []
    for o in found:
        here = [t for t in o["tags"] if width_of(t["text"]) == text_width
                and any(math.hypot(t["x"] - x, t["y"] - y) < 1 for x, y in places)]
        if not here:
            continue
        if len(here) != o["n"] or abs(o["drawn_in"] - text_width) > dl.WIDTH_TOL_IN:
            return None
        mine.append((o, len(here)))
    if sum(k for _o, k in mine) != len(places):
        return None
    return {k: sum(1 for _o, n in mine if n == k) for k in (1, 2)}


# ── the schedule against the plan ─────────────────────────────────────────

#: two widths are the same within this (inches)
SAME_IN = 0.01
#: a plan label is at a door within this distance of its leaves (inches)
LABEL_IN = 48.0
#: an elevator's label is at its door panels within this distance (inches)
ELEVATOR_IN = 96.0
_CLOSET_FILLER = {"CLOSET", "CLOSETS", "DOOR", "DOORS", "DOUBLE", "AND", "THE", "AT"}


def _feet(inches: float) -> str:
    ft, rest = divmod(round(inches), 12)
    return f"{ft}'-{rest}\""


def _on(sheet) -> str:
    return f"the door schedule (sheet {sheet})" if sheet else "the door schedule"


def _double_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The rows that say they are a closet's double door and state no one width."""
    return [r for r in rows if r.get("width_in") is None
            and re.search(r"\bCLOSETS?\b.*\bDOUBLE\s+DOOR", str(r.get("words") or "").upper())]


def _closet_names(row: Dict[str, Any]) -> set:
    """The closets a double-door row names ("W/D & HWH CLOSETS DOUBLE DOOR": W/D, HWH)."""
    words = str(row.get("words") or "").upper()
    before = words[:words.find("DOUBLE")]
    return {w for w in re.findall(r"[A-Z][A-Z/]*[A-Z]", before) if w not in _CLOSET_FILLER and len(w) <= 4}


def _place_names(row: Dict[str, Any]) -> set:
    """The places a double-door row names, the closet itself aside."""
    words = str(row.get("words") or "").upper()
    return {w for w in re.findall(r"[A-Z][A-Z/]*[A-Z]", words[:words.find("DOUBLE")]) if w not in _CLOSET_FILLER}


def _near(o: Dict[str, Any], box: Sequence[Any], reach: float) -> bool:
    x, y = (box[1] + box[3]) / 2, (box[2] + box[4]) / 2
    return math.hypot(max(o["box"][0] - x, 0.0, x - o["box"][2]), max(o["box"][1] - y, 0.0, y - o["box"][3])) <= reach


def _marked_widths(found: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each marked door whose printed width (agreeing with its drawn leaf) is not the scheduled one. The door is
    counted once either way; which width is ordered is not decided here."""
    by = {r["mark"]: r for r in rows if r.get("width_in")}
    out, seen = [], set()
    for o in found:
        for t in o["tags"]:
            r = by.get(t["text"])
            if r is None or o["width_in"] is None or abs(o["n"] * o["width_in"] - r["width_in"]) <= SAME_IN:
                continue
            if (t["text"], o["width_in"]) not in seen:
                seen.add((t["text"], o["width_in"]))
                out.append({"subject": t["text"], "class": "schedule_plan", "kind_of": "door", "count": 0,
                            "counted": False, "family": r.get("family"), "schedule_width": r["width_in"],
                            "schedule_sheet": r.get("sheet"), "plan_width": o["n"] * o["width_in"],
                            "leaves": o["n"], "leaf_width": o["width_in"]})
    return out


def disagreements(items: Sequence[Dict[str, Any]], track: str) -> List[Dict[str, Any]]:
    """One set-health item per mark: the schedule's width, what the plans print, and the sheets of both."""
    by: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        by[(str(it.get("family")), it["subject"])].append(it)
    out = []
    for (family, mark), got in sorted(by.items()):
        plan = []
        for width in sorted({(g["leaves"], g["leaf_width"]) for g in got}):
            sheets = sorted({str(g.get("sheet")) for g in got if (g["leaves"], g["leaf_width"]) == width})
            shown = f'{width[1]:g}"' if width[0] == 1 else f'two {width[1]:g}" leaves'
            plan.append(f"{shown} on sheet {', '.join(sheets)}")
        out.append({"kind": "schedule_plan_width_disagrees", "sheet": got[0].get("schedule_sheet"), "subject": mark,
                    "family": family, "track": track,
                    "detail": f"Schedule and plan disagree: {_on(got[0].get('schedule_sheet'))} gives {mark} as "
                              f"{_feet(got[0]['schedule_width'])} wide, the plans print {' and '.join(plan)} at "
                              f"the door. Counted once, both widths shown"})
    return out


def not_looked_reason(families: Dict[str, Dict[str, Any]], door_marks, layers: Sequence[bool]) -> str:
    """Why doors with no tag were not looked for on a set: the true reason, never a guess."""
    doors = [f for f in families.values() if f.get("kind") == "door"]
    if not doors:
        return "no door schedule was read"
    if not door_marks:
        if any(f.get("picture") for f in doors):
            return "the door schedule was read from a picture, so its sizes are not used to know a door tag by"
        widths = sorted({m for f in doors for m in f.get("widths") or {}})
        if widths:
            return ("the door schedule states sizes, but for marks that are not read as door tags on the plans "
                    f"({', '.join(widths[:6])})")
        unread = [f'{m} shows "{cell}"' + (" (unit not stated)" if m in (f.get("no_unit") or ()) else "")
                  for f in doors for m, cell in sorted((f.get("no_size") or {}).items()) if cell]
        why = [f["sizes_not_read"] for f in doors if f.get("sizes_not_read")]
        if unread or why:
            return f"the sizes in the door schedule were not read: {', '.join(unread[:3] or why[:1])}"
        if all(f.get("sizes_none") for f in doors):
            return "the door schedule read for this set states no door sizes to know a door tag by"
        return ". ".join(psa.sizes_unread_says(n, f.get("sheet")) for n, f in sorted(families.items())
                         if f.get("kind") == "door" and not f.get("sizes_none")).replace("The ", "the ", 1)
    if layers and all(layers):
        return "its plans draw door tag layers, and doors with no tag are not read on such plans"
    return "its floor plans could not be read for them"


def page_items(page, rows: Sequence[Dict[str, Any]], listed_kinds: set,
               door_marks: Sequence[str] = ()) -> List[Dict[str, Any]]:
    """[{"subject", "class": "width" | "mark" | "untagged", "count", "counted", "detail", ...}] for one plan page."""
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
    # THE DRAWN DOORS: on a plan with no tag layers, to count what no tag names; on any plan, to say whether two
    # width tags side by side are two doors or one pair. A layered plan's untagged symbols are the layer path's.
    found, unread = None, None
    missed: List[Dict[str, Any]] = []
    # DOORS WITH NO TAG are read on every plan but one: a tag-layered plan of a set with a door schedule, where the
    # layer path already names every door symbol no tag answers
    look = not layered or not (door_marks or "door" in listed_kinds)
    doubles = _double_rows(rows)
    if look or any(_paired(p) for p in widths.values()) or (doubles and widths):
        # only a tag that is counted as a door may take a drawn door: a printed length that is a dimension may not,
        # or the door beside it would be in neither list
        named = [{"text": printed_as[v], "x": x, "y": y} for v, places in widths.items() for x, y in places]
        named += [t for t in tags if _door_tag(t["text"], door_marks)
                  and (t.get("shape") != "diamond" or t["text"] in door_marks)]
        found, unread = drawn_doors(page, named, door_marks, missed)
    stated = sorted({r["width_in"] for r in rows if r.get("width_in")})
    words = (pts.word_frame(page)[0] or []) if found is not None else []

    def against_schedule(v: float) -> str:
        """A tagged width no schedule row states: both are named, neither is chosen."""
        if not stated or any(abs(v - w) <= SAME_IN for w in stated):
            return ""
        sheet = next((r.get("sheet") for r in rows if r.get("width_in")), None)
        listed = ", ".join(f'{w:g}"' for w in stated)
        open_rows = ", ".join(str(r["mark"]) for r in rows if r.get("width_in") is None)
        also = f", and gives no width for type {open_rows}" if open_rows else ""
        return (f". Schedule and plan disagree: this sheet tags {v:g}\" doors and {_on(sheet)} states no door of "
                f"that width (it states {listed}{also})")

    def place_on_plan(row: Dict[str, Any]) -> bool:
        """A row that names a place ("BEDROOM CLOSET DOUBLE DOOR") is the type of no pair on a plan without it."""
        names = _place_names(row)
        return not names or any(str(w[0]).upper().strip("().,:") in names for w in words)

    def closets(v: float) -> str:
        """A single door drawn at a closet the schedule calls a double door."""
        said = []
        for r in doubles:
            for o in found or []:
                if o["n"] != 1 or not any(width_of(t["text"]) == v for t in o["tags"]):
                    continue
                for name in sorted(_closet_names(r)):
                    if any(w[0].upper() == name and _near(o, w, LABEL_IN * dl.sheet_scale(words)) for w in words):
                        said.append(f". Schedule and plan disagree: {_on(r.get('sheet'))} calls {name} closets "
                                    f"double doors, this sheet draws a single {v:g}\" door at {name}. Counted as drawn")
        return "".join(dict.fromkeys(said))
    for v, places in sorted(widths.items()):
        link = link_width(v, rows)
        pairs = _paired(places)
        settled = settle_pairs(found, v, places) if found is not None and (pairs or doubles) else None
        if settled is not None:
            for n, k in sorted(settled.items()):
                if k:
                    mark, said = link["mark"], link["words"] + against_schedule(v) + closets(v)
                    if n == 2:      # a drawn pair is the type whose own row says it is a double door
                        mark, said = None, link["words"]
                        if len(doubles) == 1 and place_on_plan(doubles[0]):
                            mark = doubles[0]["mark"]
                            said = (f"type {mark} in {_on(doubles[0].get('sheet'))}: its row reads closets, double "
                                    f"door, and a pair is drawn")
                    out.append({"subject": _size_words(n, v), "class": "width", "kind_of": "door", "width_in": v,
                                "count": k, "counted": True, "mark": mark,
                                "detail": f"settled by the door drawn at each tag; {said}"})
            continue
        counted = not pairs
        detail = link["words"] + against_schedule(v) + closets(v)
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
    if look:
        if found is not None and not understood(found):
            out.append({"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False,
                        "mark": None, "places": _places([o for o in found if not o["tags"]]),
                        "detail": "doors with no tag were not counted here: most of what is drawn like a door has "
                                  "neither a tag nor a printed width that agrees"})
        elif found is not None:
            out += untagged_items(found) + tags_with_no_door(missed)
        elif unread:
            out.append({"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False,
                        "mark": None, "detail": f"doors with no tag were not counted here: {unread}"})
    if found is not None:
        out += _marked_widths(found, rows)
    return out


def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
           schedules: Sequence[Dict[str, Any]], families: Dict[str, Dict[str, Any]], *,
           track: str = "filed") -> List[Dict[str, Any]]:
    """Set health items (kind KIND), one per tag per plan sheet. A sheet that cannot be read is said, never
    skipped in silence."""
    rows = door_rows(schedules)
    listed = {f.get("kind") for f in families.values() if f.get("tags") or f.get("numeric") or f.get("unproven")}
    # DOORS WITH NO TAG are read only on a set whose door schedule states door sizes: the same schedule that says
    # what a door tag is
    doors_ = [f for f in families.values() if f.get("kind") == "door"]
    declared = sorted({str(t) for f in doors_ for t in list(f.get("tags") or []) + list(f.get("numeric") or [])
                       + [u[0] for u in f.get("unproven") or []] + list(f.get("widths") or {})})
    door_marks = sorted({t for f in doors_ if f.get("widths")
                         for t in list(f.get("tags") or []) + [u[0] for u in f.get("unproven") or []]
                         if _MARK.match(t)})
    out: List[Dict[str, Any]] = []
    differ: List[Dict[str, Any]] = []
    looked = False                      # whether doors with no tag were looked for on any sheet
    layers: List[bool] = []
    unlooked: List[Tuple[str, str]] = []
    seen: set = set()
    for f in floors or []:
        p = f.get("arch_p") or {}
        sheet = str(p.get("sheet_number") or f"p{p.get('page_number')}")
        if sheet in seen:
            continue
        seen.add(sheet)
        try:
            page = open_page(p)
            items = page_items(page, rows, listed, declared)
            layered = page_tags(page)[1]
            layers.append(layered)
            here = not layered or not (declared or "door" in listed)
            looked = looked or here
            if not here:
                unlooked.append((sheet, str(p.get("sheet_title") or "")))
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("plan tags on %s not counted: %r", sheet, e)
            out.append({"kind": KIND, "sheet": sheet, "subject": "(all)", "track": track, "class": "unread",
                        "count": 0, "counted": False,
                        "detail": f"the door and window tags of {sheet} could not be read ({type(e).__name__})"})
            continue
        from lib.plan_glyph_pass import _own_levels
        levels = [str(x) for x in p.get("typical_levels") or _own_levels(p)]
        differ += [dict(it, sheet=sheet) for it in items if it["class"] == "schedule_plan"]
        for it in items:
            if it["class"] != "schedule_plan":
                out.append(dict(it, kind=KIND, sheet=sheet, track=track, floor=str(p.get("sheet_title") or ""),
                            levels=levels))
    out += disagreements(differ, track)
    if looked:                          # some sheets were read and some were not: each of those is named
        out += [{"kind": KIND, "sheet": s, "track": track, "subject": "(all)", "class": "untagged",
                 "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": title, "levels": [],
                 "detail": f"Doors with no tag were not looked for on sheet {s}: its plan draws door tag layers, and "
                           f"doors with no tag are not read on such plans"} for s, title in unlooked]
    if seen and not looked:                 # silence is an undercount nobody sees
        why = not_looked_reason(families, door_marks, layers)
        out.append({"kind": KIND, "sheet": "(set)", "track": track, "subject": "(all)", "class": "untagged",
                    "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "", "levels": [],
                    "detail": f"Doors with no tag were not looked for on this set: {why}"})
    return out
