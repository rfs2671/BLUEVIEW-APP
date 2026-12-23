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
    for s in schedules or []:
        name = str(s.get("name") or "").upper()
        if not popen.schedule_kind(name) or not schedule_proven(s.get("text_source"), s.get("tier")):
            continue
        for e in psa.read_entries(name, s.get("columns") or [], s.get("rows") or [])["entries"]:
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
    if missed is not None:
        missed += loose
    return found, None


def _door_tag(text: str, door_marks: Sequence[str]) -> bool:
    m = _MARK.match(text)
    return text in door_marks or bool(m and m.group(1) in ("D", "DR"))


def _may_be(found: Sequence[Dict[str, Any]], loose: Sequence[Dict[str, Any]], ppi: float) -> None:
    """A door mark no door is in reach of is still counted as a tag, so the nearest untagged door a little further
    off may be the one it names: that door is asked about, not counted a second time. One door to a mark. A door
    that prints its own width is what it says, and is never taken."""
    taken: set = set()
    for t in loose:
        near = [(dl._opening_dist(o, (t["x"], t["y"])), i) for i, o in enumerate(found)
                if not o["tags"] and o["width_in"] is None and i not in taken]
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
            asked.append(dict(o, why=f"may be the door the tag {o['may_be']} names, which is counted as a tag"))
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


def _no_door_words(text: str, n: int, by_width: bool) -> str:
    """What the line says of a tag no drawn door is in reach of. A MARK on a sheet that also tags doors by width may be
    one of those doors, counted a second time: the line says so, and a mark with no width tags says where to look."""
    if width_of(text) is not None:
        return f"{n} tag(s) reading {text} have no door drawn beside them that could be read"
    one = n == 1
    head = f"{text} ({n}): no door drawn beside the {'mark' if one else 'marks'}. "
    if not by_width:
        return head + f"Check the plan at the {'mark' if one else 'marks'}."
    return head + ("It may be one of the doors counted by its width." if one
                   else "They may be among the doors counted by their width.")


def tags_with_no_door(missed: Sequence[Dict[str, Any]], by_width: bool = False) -> List[Dict[str, Any]]:
    """The door tags no drawn opening is in reach of. `by_width`: the sheet also counts doors by width tags."""
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in missed:
        by[t["text"]].append(t)
    return [{"subject": text, "class": "tag_no_door", "kind_of": "door", "count": len(ts), "counted": False,
             "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
             "detail": _no_door_words(text, len(ts), by_width)}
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


def listed_already(found: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]]) -> set:
    """The places in `found` of the doors with no tag that the layer path already lists, by a tag or as a symbol no
    tag names: none of them is listed again. One symbol lists one door: a symbol drawn round a tagged door is that
    door's, so the untagged door whose frame touches it is not listed by it."""
    def touching(r):
        return [i for i, o in enumerate(found) if popen._touch(o["box"], r["symbol_bbox"], 1.0)]

    have = [r for r in records if r.get("symbol_bbox")]
    taken: set = set()
    for r in sorted(have, key=lambda r: not r.get("tag")):        # the named symbols first
        here = touching(r)
        if not r.get("tag") and any(found[i]["tags"] for i in here):
            continue
        b = r["symbol_bbox"]
        free = sorted((math.dist(found[i]["centre"], ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)), i)
                      for i in here if i not in taken)
        if free:
            taken.add(free[0][1])
    return {i for i in taken if not found[i]["tags"]}


#: a piece of door ink this long that no read door explains may be another door (the narrowest leaf is 18")
LEFT_OVER_IN = 14.0
#: how far off a door's own leaf, swing or closed position its ink may be drawn (frames, stops, a doubled arc)
OWN_INK_IN = 5.0
#: the thickest wall a door's threshold is drawn across
WALL_IN = 16.0


def _ink_points(d) -> List[Tuple[float, float, float, float]]:
    """A drawing's ink, a point every point or so: (x, y, the way its stroke runs there)."""
    out: List[Tuple[float, float, float, float]] = []
    for it in d.get("items") or []:
        if it[0] == "l":
            paths = [[it[1], it[2]]]
        elif it[0] == "c":
            p0, c1, c2, p3 = it[1], it[2], it[3], it[4]
            paths = [[tuple((1 - t) ** 3 * p0[i] + 3 * (1 - t) ** 2 * t * c1[i] + 3 * (1 - t) * t * t * c2[i]
                            + t ** 3 * p3[i] for i in (0, 1)) for t in (k / 8 for k in range(9))]]
        elif it[0] == "re":
            r = it[1]
            paths = [[(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]), (r[0], r[1])]]
        else:
            continue
        for path in paths:
            for p, q in zip(path, path[1:]):
                long = math.dist(p, q)
                n = max(1, int(long))
                way = ((q[0] - p[0]) / long, (q[1] - p[1]) / long) if long else (0.0, 0.0)
                out += [(p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n, *way) for k in range(n + 1)]
    return out


def _own_ink(ink: Tuple[float, float, float, float], o: Dict[str, Any], ppi: float) -> bool:
    """`p` is ink of this door: its leaf, the swing round a hinge, the closed position of a leaf, or between hinges."""
    near = OWN_INK_IN * ppi
    p = ink[:2]
    if o.get("sliding") or o.get("elevator"):
        x0, y0, x1, y1 = o["box"]
        return x0 - 2 * near <= p[0] <= x1 + 2 * near and y0 - 2 * near <= p[1] <= y1 + 2 * near
    for lf in o["leaves"]:
        if dl._seg_dist(p, lf["a"], lf["b"]) <= near:
            return True
        for hinge, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
            if lf.get("hinge") not in (None, hinge):
                continue
            n = math.dist(hinge, tip) or 1.0
            ux, uy = (tip[0] - hinge[0]) / n, (tip[1] - hinge[1]) / n
            vx, vy = p[0] - hinge[0], p[1] - hinge[1]
            if abs(math.hypot(vx, vy) - n) <= near and vx * ux + vy * uy >= -near:
                return True
            # the closed position, and the opening's two faces: a line across it, in the wall behind the open leaf
            along, across = vx * ux + vy * uy, vy * ux - vx * uy
            a_line_across = abs(ink[2] * ux + ink[3] * uy) <= 0.1
            if -(WALL_IN * ppi if a_line_across else near) <= along <= near and abs(across) <= n + near:
                return True
    if o["n"] == 2:
        a, b = o.get("hinges") or (o["leaves"][0]["a"], o["leaves"][1]["a"])
        return dl._seg_dist(p, a, b) <= near
    return False


def _longest_piece(points: Sequence[Sequence[float]], link: float = 3.0) -> float:
    """The longest side of the box round any connected run of `points`."""
    cells: Dict[Tuple[int, int], List[Tuple[float, float]]] = defaultdict(list)
    for p in points:
        cells[(int(p[0] // link), int(p[1] // link))].append(p)
    seen: set = set()
    longest = 0.0
    for start in cells:
        if start in seen:
            continue
        seen.add(start)
        todo, box = [start], [1e18, 1e18, -1e18, -1e18]
        while todo:
            i, j = todo.pop()
            for x, y, *_way in cells[(i, j)]:
                box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
            for k in ((i + a, j + b) for a in (-1, 0, 1) for b in (-1, 0, 1)):
                if k in cells and k not in seen:
                    seen.add(k)
                    todo.append(k)
        longest = max(longest, box[2] - box[0], box[3] - box[1])
    return longest


def may_hold_another(page, found: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]],
                     ppi: float) -> List[List[float]]:
    """A DOOR SYMBOL IS EXPLAINED ONLY WHEN ALL OF ITS DOOR-LIKE INK IS. The symbols of the door layers in which, once
    every read door's own ink is taken out, a door-sized piece is left: it may be a door the reader does not know, and
    the symbol's one line would hide it. A symbol with no read door that is already listed as a symbol no tag names is
    named by that line."""
    draws = [d for d in page.drawings
             if popen._symbol_kind(d.get("layer")) == "door" and not popen.is_removal_layer(d.get("layer"))]
    inks = [(d["rect"], _ink_points(d)) for d in draws]
    inks = [(r, ps) for r, ps in inks if ps]
    boxes = [(min(q[0] for q in ps), min(q[1] for q in ps), max(q[0] for q in ps), max(q[1] for q in ps))
             for _r, ps in inks]
    out = []
    for c in popen._clusters(boxes, popen.DOOR_LINK_PT):
        here = [o for o in found if popen._touch(o["box"], c, 1.0)]
        if not here and any(not r.get("tag") and r.get("symbol_bbox") and popen._touch(r["symbol_bbox"], c, 0.5)
                            for r in records):
            continue
        left = [p for b, (_r, ps) in zip(boxes, inks) if popen._touch(b, c, 0.0) for p in ps
                if not any(_own_ink(p, o, ppi) for o in here)]
        if _longest_piece(left) >= LEFT_OVER_IN * ppi:
            out.append([round(v, 1) for v in c])
    return out


def page_items(page, rows: Sequence[Dict[str, Any]], listed_kinds: set,
               door_marks: Sequence[str] = (), records: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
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
    # THE DRAWN DOORS: to count what no tag names, and to say whether two width tags side by side are two doors or
    # one pair
    found, unread = None, None
    missed: List[Dict[str, Any]] = []
    doubles = _double_rows(rows)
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
    there = listed_already(found, records) if found is not None and records else set()
    unlisted = [o for i, o in enumerate(found or []) if i not in there]
    if found is not None and not understood(found):
        out.append({"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False,
                    "mark": None, "places": _places([o for o in unlisted if not o["tags"]]),
                    "detail": "doors with no tag were not counted here: most of what is drawn like a door has "
                              "neither a tag nor a printed width that agrees"})
    elif found is not None:
        drawn = untagged_items(unlisted) + tags_with_no_door(missed, bool(widths))
        if any(found[i].get("elevator") for i in there):      # the layer path lists those: no count of them here
            drawn = [it for it in drawn if it["class"] != "elevator"]
        out += drawn
    elif unread:
        out.append({"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False,
                    "mark": None, "detail": f"doors with no tag were not counted here: {unread}"})
    if found is not None:
        out += _marked_widths(found, rows)
        out += _symbols_to_check(page, found, records)
    return out


def _symbols_to_check(page, found: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]]):
    """One item for a sheet's door symbols whose ink the read doors do not explain (may_hold_another)."""
    if not understood(found) or not dl.door_layers(page):
        return []
    places = may_hold_another(page, found, records, dl.sheet_scale(pts.word_frame(page)[0]))
    if not places:
        return []
    said = ("A door symbol at this place may hold another door. Check the plan." if len(places) == 1 else
            f"{len(places)} door symbols on this sheet may each hold another door. Check the plan.")
    return [{"subject": "may hold another door", "class": "may_hold", "kind_of": "door", "count": len(places),
             "counted": False, "mark": None, "places": places, "detail": said}]


def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
           schedules: Sequence[Dict[str, Any]], families: Dict[str, Dict[str, Any]], *,
           track: str = "filed") -> List[Dict[str, Any]]:
    """Set health items (kind KIND), one per tag per plan sheet. A sheet that cannot be read is said, never
    skipped in silence."""
    rows = door_rows(schedules)
    listed = {f.get("kind") for f in families.values() if f.get("tags") or f.get("numeric") or f.get("unproven")}
    # DOORS WITH NO TAG are read on every plan, a door tag being known by any mark the schedules declare; on a plan
    # with door tag layers the doors the layer path already lists (`records`) are left to it
    doors_ = [f for f in families.values() if f.get("kind") == "door"]
    declared = sorted({str(t) for f in doors_ for t in list(f.get("tags") or []) + list(f.get("numeric") or [])
                       + [u[0] for u in f.get("unproven") or []] + list(f.get("widths") or {})})
    door_marks = sorted({t for f in doors_ if f.get("widths")
                         for t in list(f.get("tags") or []) + [u[0] for u in f.get("unproven") or []]
                         if _MARK.match(t)})
    out: List[Dict[str, Any]] = []
    differ: List[Dict[str, Any]] = []
    looked = False                      # whether any sheet could be read for doors with no tag
    listed_tags = {n: f for n, f in families.items() if f.get("kind") == "door" and f.get("tags")}
    seen: set = set()
    for f in floors or []:
        p = f.get("arch_p") or {}
        sheet = str(p.get("sheet_number") or f"p{p.get('page_number')}")
        if sheet in seen:
            continue
        seen.add(sheet)
        try:
            page = open_page(p)
            records: List[Dict[str, Any]] = []
            if listed_tags and page_tags(page)[1]:
                got = popen.floor_records(page, families, None, "")["records"]
                records = [r for n in listed_tags for r in got.get(n) or []]
            items = page_items(page, rows, listed, declared, records)
            looked = True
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
    if seen and not looked:                 # silence is an undercount nobody sees
        if not any(f.get("kind") == "door" for f in families.values()):
            why = "no door schedule was read"
        elif not door_marks and any(f.get("kind") == "door" and f.get("picture") for f in families.values()):
            why = "the door schedule was read from a picture, so its sizes are not used to know a door tag by"
        elif not door_marks:
            why = "the door schedule read for this set states no door sizes to know a door tag by"
        else:
            why = "its floor plans could not be read for them"
        out.append({"kind": KIND, "sheet": "(set)", "track": track, "subject": "(all)", "class": "untagged",
                    "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "", "levels": [],
                    "detail": f"Doors with no tag were not looked for on this set: {why}"})
    return out
