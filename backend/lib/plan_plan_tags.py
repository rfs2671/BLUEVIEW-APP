"""TAGS THE PLANS PRINT THAT NO SCHEDULE MARK ANSWERS.

    census(floors, open_page, schedules, families)  -> set health items

Two things a plan can tag a door or a window with that lib.plan_openings does not count:

  a WIDTH     an oval holding 36" where another office would print a mark. Counted by width, as its own list, and
              tied to a schedule row only when exactly one door row has that width and every door row states one.
  a MARK      D-3 or W-2 on a set with no readable schedule of that kind. Counted as an unlisted mark, size not
              shown, only when every printed place of it on the sheet is a read tag (the unlisted-mark rule).

Every drawn door is in one place of these lists: counted by its tag, counted by its printed width, asked, or named
as a door that could not be read. None is left out without a word (`read_doors`).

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
from lib import plan_door_ledger as pdl
from lib import plan_mark_account as pma
from lib import plan_door_sizes as pds
from lib import plan_drawn_widths as pdw
from lib import plan_layer_words as plw
from lib import plan_legend_samples as pls
from lib import plan_openings as popen
from lib import plan_schedule_any as psa
from lib import plan_schedule_marks as psm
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
            boxes["door" if m.group(1).upper() == "DOOR" else "window"].append(d)
    out = []
    words = pts.word_frame(page)[0] if boxes else None
    if boxes and words is None:
        return out
    for kind, bs in boxes.items():
        for c in popen.outline_boxes(bs):
            inside = sorted((w for w in words
                             if c[0] <= (w[1] + w[3]) / 2 <= c[2] and c[1] <= (w[2] + w[4]) / 2 <= c[3]),
                            key=lambda w: w[1])
            many = popen.tags_in(c, [(w[0], (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in inside])
            text = tag_text([w[0] for w in inside])
            if many:
                out += [dict(t, layer_kind=kind, shape=None, lines=pts.two_lines(inside) if len(many) == 1 else None) for t in many]
            elif text:
                out.append({"text": text, "x": (c[0] + c[2]) / 2, "y": (c[1] + c[3]) / 2,
                            "layer_kind": kind, "shape": None, "box": tuple(c), "lines": pts.two_lines(inside)})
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


def _one_size(rows: Sequence[Dict[str, Any]]) -> Dict[str, float]:
    """{mark: its width} of the marks the door schedules give one width."""
    by: Dict[str, set] = defaultdict(set)
    for e in rows:
        by[str(e.get("mark"))].add(e.get("width_in"))
    return {m: float(next(iter(v))) for m, v in by.items() if len(v) == 1 and next(iter(v))}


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


def _is_table_place(page, x: float, y: float) -> bool:
    boxes = pts.word_frame(page)[0] or []
    here = [w for w in boxes if w[1] <= x <= w[3] and w[2] <= y <= w[4]]
    return bool(here) and pts.table_place(here[0], pts.proven_schedule_regions(page))


def read_doors(page, tags: Sequence[Dict[str, Any]], door_marks: Sequence[str],
               other: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """Everything drawn like a door on the page, each given the door tag that names it: {"found" (the openings, those
    with "unread" known by their swing or their ink only), "missed" (the tags no drawn door is in reach of), "hold"
    (the symbols with more ink than their doors explain), "why"}. `other`: the tags of the page that are no door's (a
    room's, in its own outline). `why` is set when the doors cannot be read."""
    out: Dict[str, Any] = {"found": None, "missed": [], "hold": [], "why": None, "ppi": None}
    boxes = pts.word_frame(page)[0]
    if boxes is None:
        return dict(out, why="its words and its drawing are in different frames")
    ppi = dl.page_scale(page, boxes)
    if not ppi:
        return dict(out, why="this sheet has plans at two different scales" if dl.many_scales(boxes) else
                    "the sheet prints no scale to measure a door against, and its dimensions do not prove one")
    # a door is tagged when a mark the schedule DECLARES stands at it, whatever the mark's shape
    named = [{"text": t["text"], "x": t["x"], "y": t["y"], "box": t.get("box")} for t in tags
             if width_of(t["text"]) is not None or _door_tag(t["text"], door_marks) or t.get("layer_kind") == "door"]
    sizes = [t for t in named if width_of(t["text"]) is not None]
    found = dl.openings(page, boxes, ppi, sizes)
    if any(o.get("post") for o in found):                   # (the marks, read as tags or known by their print alone)
        marks_ = [t for t in named if width_of(t["text"]) is None]
        marks_ += [{"text": m, "x": x, "y": y} for m, places in pts.printed_places(page, sorted(
            m for m in door_marks if re.search(r"\d", m) and re.search(r"[A-Z]", m))).items() for x, y in places
            if not any(math.dist((x, y), (t["x"], t["y"])) < 12 for t in marks_)]
        found = dl.part_at_posts(page, found, boxes, marks_, ppi, dl.led(page, found, named, ppi))
    found += dl.unread_doors(page, found, ppi, boxes)
    dl.settle_widths(found, boxes, ppi, sizes, page)              # a door that is not read keeps the text at it
    found += dl.panels_elsewhere(page, boxes, found, ppi)
    found += dl.printed_openings(page, boxes, found, ppi, sizes)
    alone, hold = ink_left(page, found, ppi)
    # (the width printed at such ink, when it is no read door's: a width the door left out may have)
    theirs = {tuple(p) for o in found for p in o.get("prints_at") or []}
    dl._widths(alone, boxes, ppi, sizes)
    for o in alone:
        if any(tuple(p) in theirs for p in o.get("prints_at") or []):
            o["prints"] = None
    found += alone
    walls = dl._walls_of(page, ppi)
    for o in found:                                         # (a leaf on the doors' own layer is a door's)
        if not o.get("unread") and not o["on_layer"] and not o["sliding"] and o["kind"] is None:
            o["window"] = any(dl.is_window_at(w, walls, o["strips"]) for w in o["doorways"]
                              if abs(math.dist(*w) / ppi - o["n"] * o["drawn_in"]) <= 8.0)
    found += doors_to_remove(page, boxes, ppi)
    for o in found:
        o["ppi"] = ppi
    loose = dl.claim(found, named, ppi, walls, dl.led(page, found, named, ppi))
    for o in found:         # the nearest door is not the one it names: a leader may say which, else the mark is counted alone
        if o["tags"] and width_of(o["tags"][0]["text"]) is None and dl.out_of_place(o, ppi):
            loose, o["far"], o["tags"] = [*loose, *o["tags"]], o["tags"][0], []
    missed = dl.follow_leaders(page, found, loose, ppi)
    for o in found:         # (the width printed at such a door is to be confirmed for that mark: lib.plan_size_questions)
        if o.get("far"):
            o["far"] = o["far"]["text"] if not o["tags"] and any(t is o["far"] for t in missed) else None
    # A TAG THAT STANDS IN ONE DOOR'S OWN DOORWAY and was led to another: which of the two it names is asked, not decided
    for o in found:
        for t in o["tags"]:
            at = (t["x"], t["y"])
            if dl._at_door(o, at, ppi) <= 6.0 * ppi:
                continue
            for p in found:
                if p is not o and not p["tags"] and not p.get("removal") and any(
                        dl._seg_dist(at, *w) <= 6.0 * ppi for w in p.get("doorways") or []):
                    p["may_be"] = t["text"]
    # A TAGGED DOOR'S OTHER PANELS, in the same opening of the wall, are no second door
    for o in [o for o in found if o["tags"]]:
        found = [p for p in found if p is o or p["tags"] or p["width_in"] is not None
                 or not dl.in_one_gap(o, p, walls, getattr(walls, "leaf_weight", 0.0))]
    # A MARK KNOWN ONLY BY ITS PRINTED TEXT, with no tag outline read round it: it may name a door no tag names (where
    # the text could be nothing else: a bare number is also a room number and a bare letter a grid line), and is never
    # said to be a tag with no door. On a plan with tag layers the tags are read off those layers, so such a text is a
    # room's or a table's.
    worded = sorted(m for m in door_marks if re.search(r"\d", m) and re.search(r"[A-Z]", m))
    if worded and not any(t.get("layer_kind") for t in tags) and not popen.is_layered(page):
        every = [(t["x"], t["y"]) for t in [*named, *other]]
        extra = [{"text": mark, "x": x, "y": y} for mark, places in pts.printed_places(page, worded).items()
                 for x, y in places if not any(math.hypot(a - x, b - y) < 12 for a, b in every)
                 and not _is_table_place(page, x, y)]
        open_ = [o for o in found if not o["tags"]]
        if extra and open_:
            dl.claim(open_, extra, ppi, walls)
    _may_be(found, [t for t in missed if width_of(t["text"]) is None], ppi)
    _perhaps(found, [t for t in missed if width_of(t["text"]) is None and not t.get("asked")], ppi, walls)
    for pair in dl.facing_leaves(found, ppi):
        for i in pair:
            found[i]["facing"] = True
    page.size_doors, page.size_loose = found, missed     # read once more by lib.plan_size_questions, from the same page
    return dict(out, found=found, missed=missed, hold=hold, ppi=ppi)


def doors_to_remove(page, boxes: Sequence[Any], ppi: float) -> List[Dict[str, Any]]:
    """The doors drawn on a layer that names its ink as work to be removed (TO REMOVE, A-DOOR-DEMO), each with
    "removal", the layer's name. They are no doors of the finished floor until a person says so, and the tags that
    name them name these doors and no others."""
    import copy

    gone = [d for d in page.drawings if popen.is_removal_layer(d.get("layer"))]
    if not gone or not hasattr(page, "_drawings"):
        return []
    view = copy.copy(page)
    for name in ("_door_walls", "_door_openings", "_door_swings", "_drawn_swings", "_opening_ink"):
        view.__dict__.pop(name, None)
    # read as the doors' own layer is, beside the walls of the sheet and without its other doors
    view._drawings = [dict(d, layer="DOORS", colour=(0, 0, 0) if not d.get("filled") else d.get("colour"))
                      if popen.is_removal_layer(d.get("layer")) else d
                      for d in page.drawings if popen.is_removal_layer(d.get("layer")) or not plw.is_door(d.get("layer"))]
    read = [o for o in dl.openings(view, boxes, ppi) if any(lf.get("hinge") for lf in o["leaves"]) or o["gaps"]]
    read += [o for o in dl.unread_doors(view, read, ppi, boxes) if o["in_wall"] and all(
        any(dl._seg_dist(a[0], (r[0], r[1]), (r[2], r[3])) <= a[1] for r in (d["rect"] for d in gone)) for a in o["arcs"])]
    out = []
    for o in read:
        x, y = o["centre"]
        name = min(gone, key=lambda d: math.dist(((d["rect"][0] + d["rect"][2]) / 2, (d["rect"][1] + d["rect"][3]) / 2), (x, y)))
        out.append(dict(o, removal=plw.own_name(name.get("layer")), window=False, tags=[]))
    return out


def drawn_doors(page, tags: Sequence[Dict[str, Any]], door_marks: Sequence[str],
                missed: Optional[List[Dict[str, Any]]] = None):
    """(openings, why): read_doors for a caller that wants the doors alone."""
    got = read_doors(page, tags, door_marks)
    if missed is not None:
        missed += got["missed"]
    return got["found"], got["why"]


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
                if not o["tags"] and o["width_in"] is None and i not in taken and not o.get("unread")
                and not o.get("removal")]
        near = [x for x in near if x[0] <= 2 * dl.TAG_REACH_IN * ppi]
        if near:
            i = min(near)[1]
            taken.add(i)
            found[i]["may_be"] = t["text"]
            t["asked"] = True                           # the door's own line says it


def _perhaps(found: Sequence[Dict[str, Any]], loose: Sequence[Dict[str, Any]], ppi: float, walls) -> None:
    """TWO COUNTS OF ONE DOOR. A mark no door is in reach of may name a door a little further off that is counted by
    the width printed at it ("perhaps", that width), or stand at a door that already has the same mark, on the wall's
    other side ("twice"). Either number is then a minimum. One door to a mark, the nearest first."""
    taken: set = set()
    pairs = []
    for j, t in enumerate(loose):
        p = (t["x"], t["y"])
        near = sorted((dl._opening_dist(o, p), i) for i, o in enumerate(found))[:4]
        for d, i in near:
            o = found[i]
            if d <= dl.TAG_REACH_IN * ppi and [u["text"] for u in o["tags"]] == [t["text"]]:
                pairs.append((d, j, i))
            elif d <= 2 * dl.TAG_REACH_IN * ppi and not o["tags"] and o["width_in"] is not None \
                    and not o.get("unread") and not o.get("removal") and not dl.wall_between(p, o, walls):
                pairs.append((d, j, i))
    done: set = set()
    for _d, j, i in sorted(pairs):
        if j in done or i in taken:
            continue
        done.add(j)
        taken.add(i)
        o, t = found[i], loose[j]
        if o["tags"]:
            t["twice"] = True
        else:
            t["perhaps"] = (o["n"], o["width_in"])


def drawn_whole(o: Dict[str, Any]) -> bool:
    """Drawn as nothing but a door is: a leaf with its swing round it, in a wall opening or on the doors' own layer, or
    the leaves of a folding, a sliding or an uneven door in their doorway."""
    if o.get("unread") or o.get("kind") == "end to end":
        return False
    if o["sliding"]:
        return bool(o["gaps"] or o["on_layer"] or o.get("kind") == "two rows")
    if o.get("kind"):
        return o["kind"] == "pocket" or bool(o.get("doorways") or o["on_layer"])
    return any(lf.get("hinge") for lf in o["leaves"]) and bool(o["gaps"] or o["on_layer"])


#: the share of a sheet's door shapes that are doors for certain, when few of them carry a tag or a width
WHOLE_SHARE = 0.8


def understood(found: Sequence[Dict[str, Any]]) -> bool:
    """At least half of what the reader takes for doors on the sheet is tied to something printed: a door tag, or a
    width that agrees with the drawn leaf. Or, on a sheet that prints little, nearly all of it (`WHOLE_SHARE`) is drawn
    whole. Below that it is reading some other linework as doors: among enough of it some is drawn like a whole door. (A leaf that is
    named for the width printed at it alone says nothing of the sheet's lines.)"""
    read = [o for o in found if not o.get("unread") and not (o.get("by_words") and not o["tags"]) and not o.get("removal") and not (o.get("window") and not o["tags"])]
    tied = [bool(o["tags"]) or o["width_in"] is not None for o in read]
    hung = sum(not t and _hangs_on_nothing(o) for t, o in zip(tied, read))
    return 2 * sum(tied) >= len(read) - hung \
        or sum(t or drawn_whole(o) for t, o in zip(tied, read)) >= WHOLE_SHARE * len(read)


#: an inch sign is a size's: what is no width and has one is a width run together with another tag, and no mark
_INCHES = re.compile(r'\d\s*["”]')


def doors_read(found: Sequence[Dict[str, Any]], missed: Sequence[Dict[str, Any]] = ()) -> bool:
    """The sheet's doors were read: its lines are understood, and where there are door tags or anything drawn like a door,
    at least one hinged door is read whole. A sheet with none draws its doors in a way we do not read."""
    return understood(found) and (not (missed or found) or any(
        not o.get("unread") and not o.get("window") and (o["tags"] and not missed if o["sliding"] or o.get("kind") else True) for o in found))


def not_understood(found: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """The one line of a sheet whose lines are not understood (`understood`). What is left on it beside the doors with
    tags is mostly other linework, so no number and no place of it is given as a door's."""
    tagged = " The doors with tags are counted." if any(o["tags"] for o in found) else ""
    return {"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False, "mark": None,
            "detail": "doors with no tag were not counted here: this drawing's lines did not let us tell a door with no "
                      f"tag from other lines.{tagged} Look for doors with no tag on the plan"}


#: the leaf widths doors are made in, inches
STOCK_IN = (12, 14, 15, 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 40, 42, 48)
#: a leaf and its wall opening drawn this near each other say one width; a stock width is this near what is drawn
SAME_DRAWN_IN = 0.75
#: what a sheet leaves off the leaf of a proven door is left off a leaf this near its length, and no other
LIKE_LEAF_IN = 3.0
#: the sheet's scale is proven by the drawing itself when this many doors on it print the width they are drawn
PROOF_DOORS = 3


def _places(found: Sequence[Dict[str, Any]]) -> List[List[float]]:
    return [[round(v, 1) for v in o["box"]] for o in found]


def where_words(places: Sequence[Sequence[float]], width: float, height: float) -> str:
    """Where on the sheet, in words: "2 at the top left, 1 at the middle"."""
    if not places or not width or not height:
        return ""
    by: Dict[Tuple[int, int], int] = defaultdict(int)
    for p in places:
        x, y = ((p[0] + p[2]) / 2, (p[1] + p[3]) / 2) if len(p) == 4 else (p[0], p[1])
        by[(min(2, max(0, int(3 * y / height))), min(2, max(0, int(3 * x / width))))] += 1
    name = {(r, c): " ".join(w for w in (("top", "middle", "bottom")[r], ("left", "", "right")[c]) if w)
            for r in range(3) for c in range(3)}
    one = len(places) == 1
    return ", ".join(("" if one else f"{k} ") + f"at the {name[at]}" for at, k in sorted(by.items())) + " of the sheet"


def with_places(items: Sequence[Dict[str, Any]], page) -> List[Dict[str, Any]]:
    """Each line that sends a person to the plan says where on the sheet to look."""
    out = []
    for it in items:
        said = where_words(it.get("places") or [], page.width, page.height) \
            if not it.get("counted") and it.get("class") != "elevator" and it.get("subject") != "(all)" else ""
        out.append(dict(it, detail=f"{it['detail'].rstrip('.')} ({said})") if said else it)
    return out


def _as_wide_as_its_leaf(o: Dict[str, Any]) -> bool:
    return bool(o.get("gaps")) and abs(min(o["gaps"]) - o["drawn_in"]) <= SAME_DRAWN_IN


def printed_widths(found: Sequence[Dict[str, Any]]) -> List[Tuple[float, float, bool]]:
    """What the doors that print their width say of how this sheet draws a leaf (`_from_drawing`): the one shape every
    reader of it hands over."""
    return [(o["drawn_in"], o["width_in"], _as_wide_as_its_leaf(o)) for o in found if o.get("width_in") is not None]


def _from_drawing(o: Dict[str, Any], proven: Sequence[Tuple[float, float, bool]]):
    """The stock width the drawing itself says of a door that prints none, or None. A leaf and its wall opening drawn
    the same size are that size. Else the sheet's proven doors say what its drawing leaves off a leaf (a frame's
    stops), and they say it of leaves about as long as theirs: a closet's leaf is not framed as an entrance door is.
    A leaf whose opening is also as wide as the bare leaf is told only by doors drawn so too. What neither settles is
    not read. `proven` is [(drawn leaf, printed width, is its opening as wide as its bare leaf)]."""
    d = o["drawn_in"]
    if o.get("wall_gaps"):                                  # (a gap measured from the leaf's own line is no opening)
        o = dict(o, gaps=o["wall_gaps"])
    if o["gaps"] and abs(max(o["gaps"]) - d) <= SAME_DRAWN_IN:
        got = d
    else:
        # (a leaf of any length, when the opening says the same; when it may hang in one of several, any one of them says
        # it only where no leaf about as long and no whole opening does)
        bare, wide = _as_wide_as_its_leaf(o), max(o["gaps"], default=None)

        def says(over: Sequence[float], like: float) -> List[Tuple[float, float]]:
            return [(abs(leaf - d), w - leaf) for leaf, w, same in proven if (same or not bare)
                    and (abs(leaf - d) <= like or any(abs(d + w - leaf - g) <= SAME_DRAWN_IN for g in over))]
        near = says([wide] if wide is not None else [], LIKE_LEAF_IN) or says(o["gaps"], 0.0)
        if not near:
            return None
        close = min(near)[0]
        off = sorted(w for far, w in near if far <= close + 1.0)
        got = d + off[len(off) // 2]
        if o["gaps"] and not any(abs(g - got) <= dl.AGREE_IN for g in o["gaps"]):
            return None                                     # the opening in the wall says another width
    width = min(STOCK_IN, key=lambda w: abs(w - got))
    return width if abs(width - got) <= SAME_DRAWN_IN else None


def _measured(os_: Sequence[Dict[str, Any]], width: float) -> Dict[str, float]:
    """What was measured on the drawing of doors about as wide: a leaf's length, and the opening in the wall."""
    leaf = sum(o["drawn_in"] for o in os_) / len(os_)
    gaps = [min(o.get("wall_gaps") or o["gaps"], key=lambda g: abs(g - width)) for o in os_ if o["gaps"]]
    return {"leaf": round(leaf, 1), **({"opening": round(sum(gaps) / len(gaps), 1)} if len(gaps) == len(os_) else {})}


def _sizes(os_: Sequence[Dict[str, Any]]) -> List[List[float]]:
    """[leaves (0: not known, -1: of no one width), one leaf's drawn length, how many, the other widths each may have
    ([leaves, inches]; when there are any)] of the doors one line leaves out."""
    by: Dict[Tuple[Any, ...], int] = defaultdict(int)
    for o in os_:
        if o.get("arcs") or o.get("by_text") or not o.get("unread"):
            n = o["n"]
            if o.get("kind") or o["sliding"]:       # (a folding, a sliding or an uneven door is no door of one width)
                n = {"two ways": 2, "same": 1, "end to end": 0}.get(o.get("kind") or "", -1)
            # EVERY WIDTH IT MAY HAVE: its drawn leaf, the width printed at it, and the opening it stands in
            more: set = set()
            if not (o.get("kind") or o["sliding"]):
                more = {(n, float(g)) for g in o.get("wall_gaps") or o.get("gaps") or []}
                more |= {(o["prints"][0], float(o["prints"][1]))} if o.get("prints") else set()
            by[(n, round(o["drawn_in"], 1), tuple(sorted(more)))] += 1
        else:
            said = ((o["prints"][0], float(o["prints"][1])),) if o.get("prints") else ()
            by[(0, round(max(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]) / o["ppi"], 1), said)] += 1
    return [[n, w, k, *([[list(x) for x in more]] if more else [])] for (n, w, more), k in sorted(by.items())]


def as_wide(sizes: Sequence[Sequence[float]], leaves: int, width: float) -> int:
    """How many of the left-out doors (`_sizes`) may be `leaves` leaves of `width`, each counted once."""
    return sum(int(k) for n, w, k, *more in sizes
               if n in (0, leaves) and -dl.AGREE_IN <= width - w <= dl.WIDTH_TOL_IN
               or any(m in (0, leaves) and abs(width - v) <= dl.AGREE_IN for m, v in (more[0] if more else [])))


#: how the page says a swing that closes no opening in a wall: it is a door only perhaps
SOFT = ("{n} door swings are drawn at no wall opening and are not in this count: each may be a door or a gate, or the "
        "door of a cabinet or an appliance",
        "1 door swing is drawn at no wall opening and is not in this count: it may be a door or a gate, or the door of a "
        "cabinet or an appliance")
EITHER = ("{n} drawn openings may be doors or windows that open and are not in this count: two lines close the wall across each",
          "1 drawn opening may be a door or a window that opens and is not in this count: two lines close the wall across it")
BY_TEXT = ("{n} doors have no tag and are not in this count: " + dl.WITH_NO_SWING,
           "1 door has no tag and is not in this count: " + dl.WITH_NO_SWING)
WINDOWS = ("{n} drawn openings may be windows that open and are not in this count: lines close the wall across each",
           "1 drawn opening may be a window that opens and is not in this count: lines close the wall across it")


#: a plan that draws a part of the floor again, by its title, and what makes a line of text a note that only speaks of one
_AGAIN = re.compile(r"\bENLARGED\b.*\bPLANS?\b|\bPLANS?\b.*\bENLARGED\b|\bPART(?:IAL)?\s+(?:\w+\s+)?PLANS?\b|\bBLOW[- ]?UP\b")
_NO_TITLE = re.compile(r"\b(?:SEE|REFER|FOR|DWGS?|DRAWINGS?|NOTES?|AS|PER|KEY)\b|:")


def _titles(words: Sequence[Any]) -> List[Tuple[str, float, float, float]]:
    """[(text, left, right, y)] of the plan titles printed on a page: a short line with the word PLAN and a SCALE line
    under it, or in letters larger than the page's. (A layout and a key plan are one only with a scale of their own.)"""
    flat = sorted((w for w in words if w[5] == "ltr" and str(w[0]).strip()), key=lambda w: (round((w[2] + w[4]) / 2), w[1]))
    if not flat:
        return []
    usual = sorted(w[4] - w[2] for w in flat)[len(flat) // 2]
    lines: List[List[Any]] = []
    for w in flat:
        last = next((ln for ln in reversed(lines[-12:]) if abs((ln[-1][2] + ln[-1][4]) - (w[2] + w[4])) <= 0.6 * (w[4] - w[2])
                     and -1.0 <= w[1] - ln[-1][3] <= 1.5 * (w[4] - w[2])), None)
        if last is None:
            lines.append([w])
        else:
            last.append(w)
    said = [(" ".join(str(w[0]) for w in ln).upper(), ln[0][1], ln[-1][3], (ln[0][2] + ln[0][4]) / 2, ln[0][4] - ln[0][2]) for ln in lines]
    scales = [(a, b, y) for text, a, b, y, _h in said if re.search(r"\bSCALE\b", text)]
    drawn = [(a, b, y) for text, a, b, y, _h in said if re.search(r"\bSCALE\b.*\d", text)]

    def over(a: float, b: float, y: float, h: float, them: Sequence[Tuple[float, float, float]]) -> bool:
        return any(0 < sy - y <= 4 * h and sa <= b and sb >= a - 4 * h for sa, sb, sy in them)
    return [(text, a, b, y) for text, a, b, y, h in said if len(text.split()) <= 8 and (
        re.search(r"\bPLANS?\b", text) and not _NO_TITLE.search(text) and (h >= 1.4 * usual or over(a, b, y, h, scales))
        or re.search(r"\bLAYOUTS?$|^(?:\d+\s+)?KEY PLAN$", text) and not _NO_TITLE.search(text.replace("KEY PLAN", "")) and over(a, b, y, h, drawn))]


#: words that say a title is the plan of a floor (its number is read by lib.plan_sheet_roles.title_levels)
_FLOOR_SAID = re.compile(r"\b(?:FLOORS?|FL|LEVELS?|STOR(?:Y|IES|EYS?)|ROOF|CELLAR|BASEMENT|MEZZ(?:ANINE)?|ATTIC|PENTHOUSE|LOBBY|GROUND|BULKHEAD|GARAGE)\b")


_TITLE_WORDS = re.compile(r"\b(?:PROPOSED|EXISTING|NEW|PLANS?|LAYOUTS?|SHEET|DRAWING|ARCHITECTURAL|CONSTRUCTION|AND|THE|OF)\b")
_NAMES_IT = re.compile(r"[A-Z]")


def _names_a_floor(title: str) -> bool:
    from lib.plan_sheet_roles import title_levels
    return bool(_FLOOR_SAID.search(title) or title_levels(title))


def _one_plan_each(page) -> bool:
    """The sheet has a plan of its own for each of two floors or more: what is drawn on it is not drawn for each of them."""
    from lib.plan_sheet_roles import title_levels
    own = [lv[0] for t in _titles(pts.word_frame(page)[0] or []) if len(lv := title_levels(t[0])) == 1]
    return len(set(own)) > 1


def drawn_again(page) -> Callable[[Sequence[float]], Optional[str]]:
    """THE SAME DOOR DRAWN A SECOND TIME: a sheet with a floor plan and, beside it, an enlarged plan or a part plan of the
    same floor (its title says so, or names no floor where another title does: a unit's, a bathroom's, a key plan). The title of that second plan for a place in it, else None. A place is in the plan whose frame holds it
    when the plans are framed, else in the one whose title is the next under it. A sheet with no other plan has none."""
    titles = _titles(pts.word_frame(page)[0] or [])
    floors = any(_names_a_floor(t[0]) and not _AGAIN.search(t[0]) for t in titles)
    # (not the sheet's own title in its title block, nor the last line of a title that is printed over two)
    again = [t for t in titles if _AGAIN.search(t[0]) or floors and not _names_a_floor(t[0]) and _NAMES_IT.search(_TITLE_WORDS.sub(" ", t[0]))
             and (t[1] + t[2]) / 2 <= 0.86 * page.width and t[3] <= 0.93 * page.height]
    if not again or len(again) == len(titles):
        return lambda _p: None
    frames = []
    for d in page.drawings:
        r = d.get("rect")
        if r and not d.get("filled") and 100 <= r[2] - r[0] <= 0.8 * page.width and 100 <= r[3] - r[1] <= 0.8 * page.height \
                and (len(d["items"]) == 1 and d["items"][0][0] == "re" or len(d["items"]) in (4, 5) and all(it[0] == "l" for it in d["items"])):
            frames.append(r)

    def of(p: Sequence[float]) -> Optional[str]:
        for text, a, b, y in again:                         # (the title stands in the frame, or right under or over it)
            if any(r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3] and a <= r[2] and b >= r[0] and r[1] - 60 <= y <= r[3] + 60
                   and not any(t not in again and r[0] <= (t[1] + t[2]) / 2 <= r[2] and r[1] <= t[3] <= r[3] for t in titles)
                   for r in frames):
                return text
        under = [t for t in titles if t[3] > p[1]]
        if not under:
            return None
        # (two plans side by side have their titles on one line: the nearer one across is this place's)
        first = min(t[3] for t in under)
        row = [t for t in under if t[3] <= first + 60]
        near = min(row, key=lambda t: max(t[1] - p[0], 0.0, p[0] - t[2]))
        return near[0] if near in again else None
    return of


#: the share of the listed bare letters or numbers in one outline that stand at doors, when the outline is the doors'
BARE_AT_DOORS = 0.6
#: the lines of one tag stand this near each other, points
ONE_TAG_PT = 18.0
#: a second mark this many times further from a door than the nearest may be the door's as well
OTHER_MARK = 1.35


def _is_bare(mark: str) -> bool:
    """A letter or a number alone: a room, a wall type and a grid line are named so too."""
    return not re.search(r"\d", mark) or not re.search(r"[A-Z-]", mark)


def _printed_marks(page, marks: Sequence[str], tags: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "look"}]: every place on the plan the words of a listed door mark are printed, whatever is printed over
    them or drawn round them: not in a table, not under a room's name, not in the tag of a window or of another thing's layer.
    "look" is the outline round it (one number to one shape and size), "plain" with none; "strange": how many other texts of the
    plan stand in that outline."""
    boxes = pts.word_frame(page)[0] or []
    looks: List[Dict[str, Any]] = []

    def look(x: float, y: float, mark: str) -> str:
        o = popen.outline_round(page, x, y, mark)
        if not o:
            return "plain"
        k = next((k for k, z in enumerate(looks) if popen.same_shape(o["shape"], z)), None)
        if k is None:
            looks.append(o["shape"])
            k = len(looks) - 1
        return f"look {k}"
    out = []
    printed = {m: list(at) for m, at in pts.printed_places(page, sorted(marks)).items()}
    held = set()                                            # (a mark in brackets is a mark: they are its outline)
    for w in boxes:
        if (m := re.fullmatch(r"[(\[]\s*(\S+?)\s*[)\]]", str(w[0]).strip())) and (t := pts.normal_mark(m.group(1))) in marks:
            at = ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
            held.add((t, round(at[0]), round(at[1])))
            if not any(math.dist(at, p[:2]) < 3 for p in printed.get(t, ())):
                printed.setdefault(t, []).append(at)
    for text, places in sorted(printed.items()):
        for x, y in places:
            own = [w for w in boxes if abs((w[1] + w[3]) / 2 - x) <= 1 and abs((w[2] + w[4]) / 2 - y) <= 1]
            seen = next((t for t in tags if t["text"] == text and math.hypot(t["x"] - x, t["y"] - y) < 12), None)
            if any(t.get("walled") and math.hypot(t["x"] - x, t["y"] - y) < pdl.SAME_TAG_PT for t in tags):
                continue                                    # a wall's type, at the end of its leader
            if seen and seen.get("layer_kind") == "window" or _is_table_place(page, x, y) or popen._on_another_kind_of_tag_layer(page, x, y):
                continue
            if own and psm.is_numeric(text) and pds.named_there(boxes, own[0][1:5]):
                continue                                    # a room's number, under its name
            z = "brackets" if (text, round(x), round(y)) in held else look(x, y, text)
            if not own and z == "plain":
                continue                                    # a letter and a number of two texts
            out.append({"text": text, "x": x, "y": y, "look": z})
    strange: Dict[str, int] = defaultdict(int)
    if any(_is_bare(p["text"]) and p["look"] != "plain" for p in out):
        for t in tags:
            b = t.get("box")
            if b and t["text"] not in marks and not any(b[0] <= p["x"] <= b[2] and b[1] <= p["y"] <= b[3] for p in out):
                strange[look(t["x"], t["y"], "")] += 1
    for p in out:
        p["strange"] = strange[p["look"]] if p["look"] != "plain" else 0
    return out


def _tags_not_read(page, found: Sequence[Dict[str, Any]], open_: Sequence[Dict[str, Any]], marks: Sequence[str],
                   tags: Sequence[Dict[str, Any]], counted: Sequence[Tuple[str, Sequence[float]]], sizes: Dict[str, float],
                   ppi: float) -> None:
    """A DOOR WITH THE WORDS OF A LISTED MARK AT IT HAS A TAG, READ OR NOT. Sets "text_marks" of each door of `open_` that has them:
    the mark or marks it may be. A mark of letters and digits is a door's wherever it stands at one, but in an outline the read
    door tags show to be another thing's. A bare letter or number is a room's, a wall's or a grid line's as well: it is a door's
    in the one outline (or as plain text) that stands at doors, and at doors drawn as wide as the schedule says. A mark that
    a wall parts from the nearest door is only said to stand beside it ("beside_mark"). `counted`: the tags in a number."""
    if not open_ or not marks:
        return
    walls = dl._walls_of(page, ppi)
    tagged = [o for o in found if o["tags"] and not o.get("removal")]
    ours = [(t["text"], t["x"], t["y"]) for o in tagged for t in pdl._tag_of(o)]
    read = [*ours, *((str(m), p[0], p[1]) for m, p in counted)]
    places = []
    for p in _printed_marks(page, marks, tags):
        p["read"] = any(m == p["text"] and math.hypot(x - p["x"], y - p["y"]) < pdl.SAME_TAG_PT for m, x, y in read)
        p["door"] = any(m == p["text"] and math.hypot(x - p["x"], y - p["y"]) < pdl.SAME_TAG_PT for m, x, y in ours)
        near = sorted((dl._reach(o, (p["x"], p["y"]), ppi), i) for i, o in enumerate(open_))
        p["near"] = [x for x in near if x[0] <= dl.TAG_REACH_IN * ppi]
        # (the door it stands at, open or not: what an outline or a plain text is, all of its places say)
        p["to"] = min(((dl._reach(o, (p["x"], p["y"]), ppi), i) for i, o in enumerate(found) if not o.get("removal")), default=(math.inf, -1))
        p["at"] = p["door"] or p["to"][0] <= dl.TAG_REACH_IN * ppi
        places.append(p)
    others = pdl.doors_outlines([dict(p, shape=p["look"]) for p in places if p["look"] != "plain"], lambda p: p["at"])
    theirs = set()                                          # the outlines a bare letter or number is a door's mark in
    bare = [p for p in places if _is_bare(p["text"])]
    # (where tags are read on the sheet, an outline none of them has is no door tag's: a window's, a wall type's)
    looks = {p["look"] for p in places if p["door"] or p["read"]}
    for z in {p["look"] for p in bare if not looks or p["look"] in looks} - others:     # (101 stands as 101B does: one look)
        its = [p for p in places if p["look"] == z]
        at = [p for p in its if p["at"]]
        w = [bool(p["door"] or dl.drawn_as(found[p["to"][1]], sizes[p["text"]])) for p in at if p["text"] in sizes]
        doors = {p["near"][0][1] for p in at if p["near"]} | {-1 - k for k, p in enumerate(at) if p["read"]}
        if len(at) >= 2 and len(at) >= BARE_AT_DOORS * len(its) and sum(w) >= BARE_AT_DOORS * len(w) and 2 * its[0]["strange"] <= len(its) \
                and (z != "plain" or 2 * len(doors) >= len(open_)):
            theirs.add(z)
    todo = []
    for p in places:
        if p["read"] or p["look"] in others or not p["near"] or any(p is b for b in bare) and (
                p["look"] not in theirs or any(q is not p and (q["door"] or q["read"]) and math.hypot(q["x"] - p["x"], q["y"] - p["y"]) <= ONE_TAG_PT
                                               for q in places)):
            continue                                        # (and a number in a tag that is read is that tag's: a hardware set)
        d, i = p["near"][0]
        own = min((dl._reach(o, (p["x"], p["y"]), ppi) for o in tagged), default=math.inf)
        if own <= 0.5 * d:
            continue                                        # (a second mark at a door that has its tag)
        if dl.wall_between((p["x"], p["y"]), open_[i], walls):
            if not dl.wall_between((p["x"], p["y"]), open_[i], walls, another=True):
                open_[i].setdefault("beside_mark", p["text"])
            continue
        todo.append((d, i, p))
    at_: Dict[int, List[Tuple[float, Dict[str, Any]]]] = defaultdict(list)
    left = []
    for d, i, p in sorted(todo, key=lambda x: (x[0], x[1], x[2]["text"], x[2]["x"], x[2]["y"])):
        i = next((k for r, k in p["near"] if k not in at_ and (k == i or r <= OTHER_MARK * d)), None)
        if i is not None:
            at_[i].append((d, p))
        else:
            left.append((d, p))
    for d, p in left:                                       # (words over words, or two marks at one door: it may be either)
        i = p["near"][0][1]
        first, q = at_[i][0]
        if p["text"] != q["text"] and (d <= OTHER_MARK * first or math.hypot(p["x"] - q["x"], p["y"] - q["y"]) < pdl.SAME_TAG_PT):
            at_[i].append((d, p))
    for i, got in at_.items():
        open_[i]["text_marks"] = list(dict.fromkeys(p["text"] for _d, p in got))


def _walls_tags(page, found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], ppi: float) -> None:
    """THE SAME LETTERS NAME THE WALLS: the tags drawn in an outline are the walls' ("walled") when most of the tags in that very
    outline, named in the same form (a letter, a number, a letter and a number), have a leader that ends in a wall. They are no
    door's marks, whatever door stands near them. One such line in an outline the doors' tags have as well says nothing: it may run
    to a door that could not be read."""
    mine = [t for t in tags if t.get("shape") and width_of(t["text"]) is None and t.get("layer_kind") != "door"]
    led = {id(mine[j]) for j in dl.led_to_a_wall(page, found, mine, ppi)}
    if not led:
        return
    looks: List[Tuple[Dict[str, Any], str, List[Dict[str, Any]]]] = []
    for t in mine:
        z = popen.outline_round(page, t["x"], t["y"], str(t["text"]))
        form = re.sub(r"\d+", "9", re.sub(r"[A-Z]+", "A", str(t["text"]).upper()))
        g = z and next((g for s, f, g in looks if f == form and popen.same_shape(z["shape"], s)), None)
        if z and g is None:
            looks.append((z["shape"], form, [t]))
        elif z:
            g.append(t)
    for _s, _f, its in looks:
        if 2 * sum(id(t) in led for t in its) >= len(its):
            for t in its:
                t["walled"] = True


def _marks_within(page, found: Sequence[Dict[str, Any]], marks: Sequence[str], tags: Sequence[Dict[str, Any]],
                  counted: Sequence[Tuple[str, Sequence[float]]], ppi: float) -> None:
    """TWO TAGS THAT TOUCH ARE READ AS ONE, or as the words they share: a door whose tag is no listed mark may be of every listed mark
    among the tag's words or printed at the tag or at the door, and in no other tag that was read ("marks_at")."""
    odd = [o for o in found if o["tags"] and not o.get("removal") and str(o["tags"][0]["text"]) not in marks
           and width_of(o["tags"][0]["text"]) is None and not psm.is_numeric(str(o["tags"][0]["text"]))]
    if not odd or not marks:
        return
    walls = dl._walls_of(page, ppi)
    used = [(t["text"], t["x"], t["y"]) for o in found for t in pdl._tag_of(o)] + [(m, p[0], p[1]) for m, p in counted]
    free = [p for p in _printed_marks(page, marks, tags)
            if not any(m == p["text"] and math.hypot(x - p["x"], y - p["y"]) < pdl.SAME_TAG_PT for m, x, y in used)]
    for o in odd:
        t = o["tags"][0]
        b = t.get("box") or (t["x"], t["y"], t["x"], t["y"])
        its = pdl.words_of(str(t["text"]), marks)
        for p in free:
            at = (p["x"], p["y"])
            if b[0] - 2 <= at[0] <= b[2] + 2 and b[1] - 2 <= at[1] <= b[3] + 2 or dl.on_the_door(o, at, ppi) \
                    or math.dist(at, (t["x"], t["y"])) <= ONE_TAG_PT and not dl.wall_between(at, o, walls):
                its.append(p["text"])
        o["marks_at"] = list(dict.fromkeys(its))


def _frames_not_read(page, found: Sequence[Dict[str, Any]], open_: Sequence[Dict[str, Any]], marks: set, known: Sequence[Dict[str, Any]],
                     ppi: float) -> None:
    """A DOOR WITH A DOOR TAG'S OUTLINE AT IT AND NO WORDS THAT CAN BE READ IN IT has a tag that was not read ("tag_frame"). The
    outline is one on the door tags' own layer, or one drawn as the sheet's read door tags are; it is empty, or what is printed
    in it is no mark, no number, no name and no size (two texts run into each other). A plain box or circle has to have words."""
    for o in open_:
        if o.get("tag_blurred") and not o.get("text_marks"):
            o["tag_frame"] = True
    rest = [o for o in open_ if not o.get("text_marks") and not o.get("tag_frame")]
    if not rest:
        return
    words = pts.word_frame(page)[0] or []
    layers = {str(d.get("layer") or "") for d in page.drawings
              if (m := popen.IDEN_LAYER.search(d.get("layer") or "")) and m.group(1).upper() == "DOOR"}
    like: List[List[Dict[str, Any]]] = []
    for o in found:
        for t in o["tags"][:1] if not o.get("removal") else ():
            z = popen.outline_round(page, t["x"], t["y"], str(t["text"]))
            if z:
                g = next((g for g in like if popen.same_shape(z["shape"], g[0])), None)
                like.append([z["shape"]]) if g is None else g.append(z["shape"])
    shapes = [g[0] for g in like if len(g) >= 2]
    if not shapes:
        return
    walls, regions = dl._walls_of(page, ppi), pts.proven_schedule_regions(page)

    def read(inside: Sequence[Any]) -> bool:
        texts = [pts.normal_mark(t.replace(" ", "")) for t in popen.texts_of(inside)]
        return popen.is_other_text(inside) or any(t in marks or _LEGIBLE.match(t) or pds.read_size(t) for t in texts) \
            or all(_LEGIBLE.match(pts.normal_mark(w[0])) for w in inside)
    got = []
    for z in popen.drawn_outlines(page, sorted(layers)):
        if any(math.hypot(t["x"] - z["x"], t["y"] - z["y"]) <= max(z["w"], z["h"]) / 2 for t in known if not t.get("text") or t["text"] in marks) \
                or not any(popen.same_shape(z["shape"], s) for s in shapes) or layers and z["layer"] not in layers \
                or pts.in_proven_region(("", z["x"], z["y"], z["x"], z["y"], "ltr"), regions) or popen._is_legend_key(page, z["x"], z["y"]):
            continue
        inside = popen.words_inside(words, z)
        if read(inside) if inside else popen.is_plain_shape(z["shape"]) and not layers:
            continue
        near = min(((dl._reach(o, (z["x"], z["y"]), ppi), i) for i, o in enumerate(rest)), default=None)
        if near and near[0] <= dl.TAG_REACH_IN * ppi and not dl.wall_between((z["x"], z["y"]), rest[near[1]], walls):
            got.append((*near, z))
    for _d, i, _z in sorted(got, key=lambda g: g[:2]):
        rest[i]["tag_frame"] = True


#: a mark, a number, a room's name: a text that says what it is
_LEGIBLE = re.compile(r"^(?:[A-Z]{0,4}-?\d{1,4}(?:-\d{1,3})?[A-Z]?|[A-Z][A-Z./&-]*)$")


def _run_together(text: str, marks: set) -> bool:
    """What was read in a door's tag is no text of one thing: a length with more letters run into it, two listed marks in one,
    or signs with no letter and no digit among them."""
    t = str(text).strip().upper()
    if t in marks or width_of(t) is not None or pds.read_size(t) or any(p.fullmatch(t) for p in popen.OTHER_TEXT):
        return False
    if not re.search(r"[A-Z0-9]", t):
        return True
    if re.search(r"\d\s?['\"]", t) and re.search(r"['\"]\s?[A-Z]|[A-Z]-?\d+['\"]", t):
        return True
    return any(not _is_bare(m) and t.startswith(m) and t[len(m):] in marks and not _is_bare(t[len(m):]) for m in marks)


def _marks_beside(page, found: Sequence[Dict[str, Any]], missed: Sequence[Dict[str, Any]], ppi: float) -> None:
    """A DOOR BESIDE WHICH A MARK STANDS THAT NO DOOR WAS READ FOR is no sure door with no tag, whatever line of its own wall runs
    between the two: the nearest door to each such mark is told of it ("beside_mark"). A mark past another wall is the next room's."""
    walls = dl._walls_of(page, ppi)
    for t in missed:
        if width_of(t["text"]) is not None or t.get("perhaps") or t.get("twice"):
            continue
        near = min(((dl._reach(o, (t["x"], t["y"]), ppi), i) for i, o in enumerate(found) if not o.get("removal")), default=None)
        if near and near[0] <= dl.TAG_REACH_IN * ppi and not found[near[1]]["tags"] \
                and not dl.wall_between((t["x"], t["y"]), found[near[1]], walls, another=True):
            found[near[1]].setdefault("beside_mark", t["text"])


def _unread_tag_items(out: List[Dict[str, Any]], os_: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The lines of the doors whose tag was not read, one to a mark, put into `out`; returns the doors they name."""
    base = {"kind_of": "door", "counted": False, "mark": None}
    by: Dict[Tuple[str, ...], List[Dict[str, Any]]] = defaultdict(list)
    for o in os_:
        by[tuple(sorted(o.get("text_marks") or ()))].append(o)
    for marks, here in sorted(by.items()):
        n = len(here)
        more = {"count": n, "places": _places(here), "sizes": _sizes(here), "symbols": [b for b in (_symbol_of(o, records) for o in here) if b]}
        if not marks:
            out.append(dict(base, subject="tag not read", **{"class": "unread_door"}, **more, detail=(
                "1 door has a tag that could not be read and is not in this count" if n == 1 else
                f"{n} doors have a tag that could not be read and are not in this count")))
            continue
        text = " or ".join(marks)
        told = [it for it in out if it["class"] == "number" and not it["counted"] and it["subject"] == text]
        if sum(it["count"] for it in told) > n:             # (the line that names every place of the mark says it)
            continue
        out[:] = [it for it in out if not any(it is t for t in told)]
        out.append(dict(base, subject=text, **{"class": "other_kind"}, **more, detail=(
            f"{text} ({n}): the door at {'this tag' if n == 1 else 'each of these tags'} is drawn, and the "
            f"tag could not be read, so {'it is' if n == 1 else 'they are'} not in the count")))
    return list(os_)


def _symbol_of(o: Dict[str, Any], records: Sequence[Dict[str, Any]]) -> Optional[List[float]]:
    """The place of the symbol no tag names that the layer path lists this door by, or None."""
    x, y = (o["box"][0] + o["box"][2]) / 2, (o["box"][1] + o["box"][3]) / 2
    near = [(math.dist((x, y), r["symbol_at"]), r) for r in records
            if not r.get("tag") and r.get("symbol_at") and r.get("symbol_bbox") and popen._touch(o["box"], r["symbol_bbox"], 1.0)]
    return [round(float(v), 1) for v in min(near, key=lambda n: n[0])[1]["symbol_at"]] if near else None


def _hangs_on_nothing(o: Dict[str, Any]) -> bool:
    """One leaf with its swing, in no wall opening, on no door layer and with no width at it: a refrigerator's and a
    cabinet's doors are drawn so, and a gate."""
    return bool(o.get("unprinted")) and not (o.get("unread") or o.get("elevator") or o.get("may_be") or o["tags"]
                                             or o["on_layer"] or o["sliding"] or o.get("kind") or o["gaps"]
                                             or o.get("prints") or o.get("doorways")) and all(lf.get("hinge") for lf in o["leaves"])


def untagged_items(found: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The doors no tag names: a count for each settled width; one question for each width the drawing alone gives;
    the elevator doors, as elevator doors; and everything else that may be a door, named with its place."""
    base = {"class": "untagged", "kind_of": "door", "mark": None}
    found = [o for o in found if not o.get("removal")]
    windows = [o for o in found if o.get("window") and not o["tags"]]
    found = [o for o in found if not (o.get("window") and not o["tags"])]
    unread = [o for o in found if not o["tags"] and (o.get("unread") and not o.get("elsewhere") or _hangs_on_nothing(o))]
    found = [o for o in found if not _hangs_on_nothing(o)]
    found = [o for o in found if not o.get("unread") or o.get("elsewhere")]
    printed = printed_widths(found)
    proven = len(printed) >= PROOF_DOORS
    by: Dict[Tuple[int, float], List[Dict[str, Any]]] = defaultdict(list)
    about: Dict[Tuple[int, int, float], List[Dict[str, Any]]] = defaultdict(list)
    lifts, asked = [], []
    for o in found:
        if o["tags"]:
            continue
        if o.get("elevator"):
            lifts.append(o)
        elif o.get("may_be"):
            asked.append(dict(o, why=f"may be the door the tag {o['may_be']} names"))
        elif o["width_in"] is not None:
            by[(o["n"], o["width_in"])].append(o)
        elif o.get("facing"):
            asked.append(dict(o, why="another leaf faces this one: the two may be one door of two leaves"))
        elif proven and o.get("unprinted") and (o["gaps"] or o["on_layer"]) and (w := _from_drawing(o, printed)):
            # ONE QUESTION, ONE DRAWN SIZE: the answer for one is the answer for all of them
            key = next((k for k in about if k[:2] == (o["n"], w) and abs(k[2] - o["drawn_in"]) <= 1.0),
                       (o["n"], w, o["drawn_in"]))
            about[key].append(o)
        else:
            asked.append(o)
    out = [dict(base, subject=_size_words(n, w), width_in=w, leaves=n, count=len(os_), counted=True, places=_places(os_),
                detail="a door drawn with no tag: its width is printed at it and agrees with what is drawn" + pdw.printed_note(os_))
           for (n, w), os_ in sorted(by.items())]
    for (n, w, _drawn), os_ in sorted(about.items(), key=lambda kv: (kv[0][:2], -len(kv[1]))):
        k = len(os_)
        words = _size_words(n, w)
        head = f"{k} doors have no tag and are not in this count" if k > 1 else "1 door has no tag and is not in this count"
        if any(o.get("confirm_width_in") == w and o.get("leaves") == n for o in out):
            # drawn another size and nearest the same stock width: named, not put in the same question
            asked += [dict(o, why="no width is printed at this door, and it is not drawn as the others about as wide are")
                      for o in os_]
            continue
        out.append(dict(base, subject=f"about {words}, from the drawing", confirm_width_in=w, leaves=n, count=k,
                        counted=False, places=_places(os_), sizes=_sizes(os_), measured=_measured(os_, w),
                        detail=f"{head}: no width is printed; drawn about {'a pair of ' * (n == 2)}{w}\" from the drawing (one answer settles "
                               f"{'it' if k == 1 else f'all {k}'})"))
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
        out.append(dict(base, subject="width not read", count=n, counted=False, places=_places(asked), sizes=_sizes(asked),
                        detail=head + ": " + "; ".join(f"{k} ({v})" for k, v in sorted(why.items()))))
    for subject, here, words in (
            ("not read", [o for o in unread if o.get("arcs") and o.get("in_wall") and not o.get("either")],
             ("{n} doors have no tag and are not in this count: a door swing is drawn and the door could not be read",
              "1 door has no tag and is not in this count: a door swing is drawn and the door could not be read")),
            ("at a printed width", [o for o in unread if o.get("by_text")], BY_TEXT),
            ("drawn on the door layer", [o for o in unread if not o.get("arcs") and not o.get("by_text") and o.get("unread")],
             ("{n} drawings on the door layer have no tag and are not in this count: each is drawn on the door layer in a "
              "way that could not be read",
              "1 drawing on the door layer has no tag and is not in this count: it is drawn on the door layer in a way "
              "that could not be read")),
            ("perhaps a door or a window", [o for o in unread if o.get("arcs") and o.get("in_wall") and o.get("either")], EITHER),
            ("perhaps a door", [o for o in unread if o.get("arcs") and not o.get("in_wall") or not o.get("unread")], SOFT),
            ("perhaps a window", windows, WINDOWS)):
        if here:
            n = len(here)
            out.append(dict(base, subject=subject, count=n, counted=False, places=_places(here),
                            detail=words[n == 1].format(n=n), **{"class": "unread_door"},
                            **({"sizes": s} if (s := _sizes([o for o in here if words not in (SOFT, WINDOWS) or words is WINDOWS and o.get("prints")
                                                             or not o.get("unread") and words is SOFT])) else {})))
    return out


def removal_items(found: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The doors drawn on a layer named for work to be removed: one line a layer, with their tags, and the question."""
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for o in found:
        if o.get("removal"):
            by[o["removal"]].append(o)
    out = []
    for layer, os_ in sorted(by.items()):
        n = len(os_)
        texts: Dict[str, int] = defaultdict(int)
        for o in os_:
            texts[o["tags"][0]["text"] if o["tags"] else ""] += 1
        tagged = ", ".join(f"{t} ({k})" for t, k in sorted(texts.items()) if t)
        said = "; ".join(x for x in (f"tagged {tagged}" if tagged else "",
                                     f"{texts['']} with no tag" if texts.get("") else "") if x)
        out.append({"subject": "to be removed?", "class": "removal", "kind_of": "door", "count": n, "counted": False,
                    "mark": None, "places": _places(os_), "layer": layer,
                    "less": [{"mark": t, "count": k, "why": f"{k} more {'are' if k > 1 else 'is'} drawn on a layer named "
                                                            f"{layer}"} for t, k in sorted(texts.items()) if t],
                    "detail": (f"{n} doors are drawn on a layer named {layer} ({said}): are they to be removed? They are in "
                               f"no sure number" if n > 1 else
                               f"1 door is drawn on a layer named {layer} ({said}): is it to be removed? It is in no sure "
                               f"number")})
    return out


def _no_door_words(text: str, n: int, by_width: bool, across: bool = False) -> str:
    """What the line says of a tag no drawn door is in reach of, or (`across`) of a mark whose nearest door stands on
    the other side of a line drawn like a wall: both are said. It never says that none is DRAWN: a door that rolls up,
    or is drawn as nothing but its opening, may be there and is not read. A MARK on a sheet that also tags doors by width may
    be one of those doors, counted a second time: the line says so, and a mark with no width tags says where to look."""
    one = n == 1
    if width_of(text) is not None:
        return (f"{text} ({n}): no door could be read at {'this width' if one else 'these widths'}, so "
                f"{'it is' if one else 'they are'} not in the count. Check the plan there.")
    head = f"{text} ({n}): no door could be read at {'this mark' if one else 'these marks'}. "
    if across:
        head = (f"{text} ({n}): no door could be read at {'this mark' if one else 'these marks'} on the mark's side of a "
                f"wall line; the nearest door is across it. ")
    if not by_width:
        return head + f"Check the plan at the {'mark' if one else 'marks'}."
    return head + ("It may be one of the doors counted by its width." if one
                   else "They may be among the doors counted by their width.")


def _by_text(tags: Sequence[Dict[str, Any]]) -> List[Tuple[str, List[Dict[str, Any]]]]:
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in tags:
        by[t["text"]].append(t)
    return sorted(by.items())


def _counted_twice(missed: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The marks that may name a door already counted (`_perhaps`): what is said, and which number is a minimum."""
    out = []
    for text, ts in _by_text([t for t in missed if t.get("perhaps")]):
        n, widths = len(ts), sorted({t["perhaps"] for t in ts})
        out.append({"subject": text, "class": "tag_no_door", "kind_of": "door", "count": n, "counted": False,
                    "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
                    "less": [{"width": w, "leaves": k, "count": sum(t["perhaps"] == (k, w) for t in ts),
                              "why": f"{sum(t['perhaps'] == (k, w) for t in ts)} of them may be counted by the mark {text} too"}
                             for k, w in widths],
                    "detail": f"{text} ({n}): {'this mark stands' if n == 1 else 'these marks stand'} off the doors. "
                              f"{'It' if n == 1 else 'Each'} may name a door that is also counted by the width printed at "
                              f"it ({', '.join(_size_words(k, w) for k, w in widths)})."})
    for text, ts in _by_text([t for t in missed if t.get("twice")]):
        n = len(ts)
        out.append({"subject": text, "class": "tag_no_door", "kind_of": "door", "count": n, "counted": False,
                    "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
                    "less": [{"mark": text, "count": n, "why": f"{n} more of the marks may be the second at one door"}],
                    "detail": f"{text} ({n}): {'this mark stands' if n == 1 else 'these marks stand'} at a door that has "
                              f"the same mark on the wall's other side. {'It' if n == 1 else 'Each'} may be one door "
                              f"marked twice."})
    return out


def tags_with_no_door(missed: Sequence[Dict[str, Any]], by_width: bool = False, sure: bool = True
                      ) -> List[Dict[str, Any]]:
    """The door tags no drawn opening is in reach of. `by_width`: the sheet also counts doors by width tags. `sure`:
    what is drawn as a door on the sheet is read. (A mark whose door is asked about is said in that door's line.)"""
    twice = _counted_twice(missed)
    missed = [t for t in missed if not t.get("perhaps") and not t.get("twice") and not (sure and t.get("asked"))]
    return twice + [{"subject": text, "class": "tag_no_door", "kind_of": "door", "count": len(ts), "counted": False,
             "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
             "detail": _no_door_words(text, len(ts), by_width, across)}
            for across in (False, True)
            for text, ts in _by_text([t for t in missed if bool(t.get("behind_wall")) == across])]


def tags_of_unread_doors(found: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]] = (),
                         open_texts: Sequence[str] = (), counted: Optional[Callable[[Dict[str, Any]], bool]] = None
                         ) -> List[Dict[str, Any]]:
    """The door tags whose door is drawn and could not be read: they are counted by the tag, and the line says so. A
    tag the layer path (`records`) could give no symbol holds back its mark's number, and a text of `open_texts` is not
    counted on this sheet at all: that is said instead, as of a tag that is not `counted`. (What is drawn at a window's tag is a window.)"""
    out = []
    bare = [(r.get("label_text"), r["label_at"]) for r in records if r.get("label_at") and not r.get("symbol_at")]
    all_ = [t for o in found if o.get("unread") and not o.get("removal") for t in o["tags"][:1]
            if not (o.get("window") and re.match(r"W(?:IN)?-?\d", t["text"]))]
    open_ = [t for t in all_ if t["text"] in open_texts or counted is not None and not counted(t) or any(t["text"] == w and math.hypot(t["x"] - at[0], t["y"] - at[1]) < 3 for w, at in bare)]
    for text, ts in _by_text(open_):
        n = len(ts)
        out.append({"subject": text, "class": "tag_unread_door", "kind_of": "door", "count": n, "counted": False,
                    "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
                    "detail": f"{text} ({n}): a door is drawn at {'this mark' if n == 1 else 'each of these marks'} and "
                              f"could not be read, so {'it is' if n == 1 else 'they are'} not in a sure number."})
    for text, ts in _by_text([t for t in all_ if not any(t is u for u in open_)]):
        n = len(ts)
        what = "this width" if width_of(text) is not None else "this mark"
        many = "these widths" if width_of(text) is not None else "these marks"
        out.append({"subject": text, "class": "tag_unread_door", "kind_of": "door", "count": n, "counted": False,
                    "in_the_count": True,
                    "mark": None, "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts],
                    "detail": (f"{text} (1): the door drawn at {what} could not be read; it is counted by its tag."
                               if n == 1 else
                               f"{text} ({n}): the doors drawn at {many} could not be read; they are counted by their "
                               f"tags.")})
    return out


def _is_drawn(o: Dict[str, Any], width: float) -> bool:
    """The opening is drawn as wide as its tag says: its leaf, its wall gap, or its leaves together."""
    if o.get("unread") and not o.get("arcs") or o.get("kind") or o["sliding"]:
        return True                                     # nothing measured to hold against the tag
    said = [o["drawn_in"], o["n"] * o["drawn_in"]]
    return any(abs(v - width) <= dl.WIDTH_TOL_IN for v in said) \
        or any(abs(v - width) <= dl.AGREE_IN for g in o["gaps"] for v in (g, o["n"] * g))


def widths_that_differ(found: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A width tag and its own drawn leaf that do not agree: both are said. The door is counted once, by its tag."""
    by: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for o in found:
        v = width_of(o["tags"][0]["text"]) if o["tags"] else None
        if v is not None and not _is_drawn(o, v):
            by[(o["tags"][0]["text"], round(o["drawn_in"]))].append(o)
    # TWO DOORS MAY HAVE EACH OTHER'S TAG: a door drawn 24" that carries another width's tag, while the 24" tag stands at
    # a door drawn another width, is perhaps a 24" door all the same
    strays = {width_of(text) for text, _d in by}
    out = []
    for (text, drawn), os_ in sorted(by.items()):
        n = len(os_)
        out.append({"subject": text, "class": "width_differs", "kind_of": "door", "count": n, "counted": False,
                    "in_the_count": True,
                    "mark": None, "places": _places(os_), "plan_width": drawn,
                    **({"sizes": _sizes(os_)} if any(abs(drawn - v) <= dl.AGREE_IN for v in strays) else {}),
                    "detail": f'{text} ({n}): the tag says {text} and the door is drawn {drawn}" wide. '
                              f"{'It is counted once' if n == 1 else 'Each is counted once'}, by the tag. "
                              f"Check which width is right."})
    return out


#: two doors of one mark whose leaves are drawn this much apart (inches) are drawn in two sizes
TWO_SIZES_IN = 5.0


def marks_in_two_widths(found: Sequence[Dict[str, Any]], marks: Sequence[str]) -> List[Dict[str, Any]]:
    """A counted mark that stands on doors drawn clearly in two widths: the count is right, and one size ordered for all of
    them may not be. The fewer are named, with their places."""
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for o in found:
        if o["tags"] and o["tags"][0]["text"] in marks and o["n"] == 1 and o.get("drawn_in") and not o.get("kind") \
                and not o["sliding"] and not o.get("unread") and not o.get("removal"):
            by[o["tags"][0]["text"]].append(o)
    out = []
    for mark, os_ in sorted(by.items()):
        groups: List[List[Dict[str, Any]]] = []
        for o in sorted(os_, key=lambda o: o["drawn_in"]):
            if groups and o["drawn_in"] - groups[-1][-1]["drawn_in"] < TWO_SIZES_IN:
                groups[-1].append(o)
            else:
                groups.append([o])
        most = max(groups, key=len)
        wide = lambda g: f'about {round(sum(o["drawn_in"] for o in g) / len(g))}" wide'          # noqa: E731
        for g in groups:
            if g is not most:
                n, k = len(g), len(most)
                out.append({"subject": mark, "class": "two_widths", "kind_of": "door", "count": n, "counted": False,
                            "in_the_count": True, "mark": None, "places": _places(g),
                            "detail": f"{mark} ({n}): {'this door is' if n == 1 else 'these doors are'} drawn {wide(g)}, and the "
                                      f"other {f'{k} with this mark are' if k > 1 else 'one with this mark is'} drawn {wide(most)}. "
                                      f"{'It is' if n == 1 else 'Each is'} counted once, by the mark. Check the size before ordering."})
    return out


def settle_pairs(found: Sequence[Dict[str, Any]], text_width: float, places: Sequence[Tuple[float, float]]):
    """{1: single doors, 2: pair doors} when every tag of this width has its own drawn leaf of that width, and "sliding"
    ({panels tagged: doors}) when some are sliding doors; else None."""
    mine: List[Tuple[Any, int]] = []
    seen = 0
    for o in found:
        here = [t for t in o["tags"] if width_of(t["text"]) == text_width
                and any(math.hypot(t["x"] - x, t["y"] - y) < 1 for x, y in places)]
        if not here:
            continue
        seen += len(here)
        if o["sliding"] and not o.get("kind"):
            mine.append(("sliding", len(here)))
            continue
        if o.get("kind") == "end to end" or o.get("unread") and not o.get("arcs"):
            return None
        if o["n"] == 2 and o.get("kind") is None and len(here) == 1:
            # one tag at a pair says the leaves' width, or the whole doorway's
            if abs(o["drawn_in"] - text_width) <= dl.WIDTH_TOL_IN:
                mine.append((2, 1))
            elif abs(2 * o["drawn_in"] - text_width) <= 2 * dl.WIDTH_TOL_IN:
                mine.append((1, 1))
            else:
                return None
            continue
        mine.append((len(here), 1))
    if seen != len(places):
        return None
    out: Dict[Any, Any] = {k: sum(1 for kind, _n in mine if kind == k) for k in (1, 2)}
    slid = [n for kind, n in mine if kind == "sliding"]
    if slid:
        out["sliding"] = {n: slid.count(n) for n in sorted(set(slid))}
    return out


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


def listed_already(found: Sequence[Dict[str, Any]], records: Sequence[Dict[str, Any]],
                   missed: Sequence[Dict[str, Any]] = ()) -> set:
    """The places in `found` of the doors with no tag that the layer path already lists, by a tag or as a symbol no
    tag names: none of them is listed again. One symbol lists one door: a symbol drawn round a tagged door is that
    door's, so the untagged door drawn against it is not listed by it. A tag of `missed` that has a wall between it and
    the only door near it lists no door: that door is counted by its own width."""
    def middle(b):
        return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2

    have = [r for r in records if r.get("symbol_bbox")]
    taken: set = set()
    for r in sorted(have, key=lambda r: not r.get("tag")):        # the named symbols first
        at = r.get("label_at")
        if r.get("tag") and at and any(t["text"] == r["tag"] and math.hypot(t["x"] - at[0], t["y"] - at[1]) < 3
                                       for t in [t for o in found for t in o["tags"]]
                                       + [t for t in missed if t.get("behind_wall")]):
            continue                                              # its door is known, and has the tag; or it has none
        b = r["symbol_bbox"]
        free = sorted((math.dist(middle(o["box"]), middle(b)), i) for i, o in enumerate(found)
                      if i not in taken and popen._touch(o["box"], b, 1.0))
        if not free:
            continue
        own = free[0][0] <= 3.0 and not found[free[0][1]]["tags"]                       # drawn round this door alone
        if not own and not r.get("tag") and any(found[i]["tags"] for _d, i in free):
            continue
        taken.add(free[0][1])
    return {i for i in taken if not found[i]["tags"]}


#: a piece of door ink this long that no read door explains may be another door (the narrowest leaf is 18")
LEFT_OVER_IN = 14.0
#: how far off a door's own leaf, swing or closed position its ink may be drawn (frames, stops, a doubled arc)
OWN_INK_IN = 5.0
#: a sliding door's track or pocket is drawn this near its leaf; the lines of one door stand this near each other
BESIDE_IN, APART_IN = 6.0, 4.0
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
    for lf in o.get("strips") or []:
        if dl._seg_dist(p, lf["a"], lf["b"]) <= near:
            return True
    for hinge, r, ends in o.get("arcs") or []:
        off = math.dist(p, hinge)
        if abs(off - r) <= near and min(math.dist(p, e) for e in ends) <= 1.5 * r \
                or any(dl._seg_dist(p, hinge, e) <= near for e in ends):
            return True
    if o.get("sliding") or o.get("elevator") or o.get("kind"):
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
            # (a leaf drawn with a swing round this end may stand open past square, or swing both ways)
            if abs(math.hypot(vx, vy) - n) <= near and (lf.get("open", 0) > 100 or vx * ux + vy * uy >= -near):
                return True
            # the closed position, and the opening's two faces: a line across it, in the wall behind the open leaf
            along, across = vx * ux + vy * uy, vy * ux - vx * uy
            a_line_across = abs(ink[2] * ux + ink[3] * uy) <= 0.1
            if -(WALL_IN * ppi if a_line_across else near) <= along <= near and abs(across) <= n + near:
                return True
    # a threshold on the wall's other face: a line along the doorway, the wall's thickness off it
    ways = [*(o.get("doorways") or []), *((h, e) for h, _r, ends in o.get("arcs") or [] for e in ends)]
    for a, b in ways:
        d = math.dist(a, b) or 1.0
        (s, t), (ux, uy) = dl._along(p, a, b), ((b[0] - a[0]) / d, (b[1] - a[1]) / d)
        if abs(ink[2] * uy - ink[3] * ux) <= 0.1 and abs(t) <= WALL_IN * ppi and -near <= s <= d + near:
            return True
    if any(dl._seg_dist(p, a, b) <= near for a, b in o.get("doorways") or []):
        return True                                         # across its doorway: a threshold, the leaf drawn shut
    if o["n"] == 2:
        a, b = o.get("hinges") or (o["leaves"][0]["a"], o["leaves"][1]["a"])
        return dl._seg_dist(p, a, b) <= near
    return False


def _longest_piece(points: Sequence[Sequence[float]], link: float = 3.0) -> float:
    """How far across (corner to corner of the box round it) the longest connected run of `points` is."""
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
        longest = max(longest, math.hypot(box[2] - box[0], box[3] - box[1]))
    return longest


def ink_left(page, found: Sequence[Dict[str, Any]], ppi: float
             ) -> Tuple[List[Dict[str, Any]], List[List[float]]]:
    """A DOOR SYMBOL IS EXPLAINED ONLY WHEN ALL OF ITS DOOR-LIKE INK IS. Of the symbols on the page's door layers, once
    every door's own ink is taken out: (those with no door in them, each as an opening known by its ink only; the
    places of those with a door and a door-sized piece more: it may be a door the reader does not know)."""
    names = set(dl.door_layers(page))
    draws = [d for d in page.drawings
             if (popen._symbol_kind(d.get("layer")) == "door" or (d.get("layer") or "") in names)
             and not popen.is_removal_layer(d.get("layer")) and dl._seen(d.get("colour"))]
    inks = [(d["rect"], _ink_points(d)) for d in draws]
    inks = [(r, ps) for r, ps in inks if ps]
    boxes = [(min(q[0] for q in ps), min(q[1] for q in ps), max(q[0] for q in ps), max(q[1] for q in ps))
             for _r, ps in inks]
    alone: List[List[float]] = []
    leafs: List[Tuple[List[float], Dict[str, Any]]] = []        # the same, each as the leaf its ink may be
    hold: List[Tuple[List[float], Tuple[float, ...]]] = []      # the symbol, and the part of it no door explains

    def beside(ps) -> bool:
        """Straight ink that runs along a read door's leaf, right beside it: its track, its pocket. Or its threshold."""
        for o in found:
            if any(all(dl._seg_dist(p[:2], lf["a"], lf["b"]) <= OWN_INK_IN * ppi for p in ps) for lf in o.get("strips") or []):
                return True
            for lf in o["leaves"]:
                ux, uy = ((lf["b"][k] - lf["a"][k]) / lf["len"] for k in (0, 1))
                if all(abs(p[2] * uy - p[3] * ux) <= 0.05
                       and abs((p[1] - lf["a"][1]) * ux - (p[0] - lf["a"][0]) * uy) <= BESIDE_IN * ppi for p in ps) \
                        and min(dl._seg_dist(p[:2], lf["a"], lf["b"]) for p in ps) <= BESIDE_IN * ppi:
                    return True
        return False
    def left_of(c, near):
        return [p for b, (_r, ps) in zip(boxes, inks) if popen._touch(b, c, 0.0) for p in ps
                if not any(_own_ink(p, o, ppi) for o in near)]
    places = popen._clusters(boxes, popen.DOOR_LINK_PT)
    # THE TWO PANELS OF A FOLD, each too short to be a door and drawn a hair apart, are one piece of ink
    free = [c for c in places if not any(popen._touch(o["box"], c, WALL_IN * ppi) for o in found)
            and LEFT_OVER_IN / 2 * ppi <= _longest_piece(left_of(c, ())) < LEFT_OVER_IN * ppi]
    folds = [f for f in popen._clusters(free, 2.0) if sum(popen._touch(f, c, 0.0) for c in free) > 1] if len(free) > 1 else []
    places = [c for c in places if not any(c in free and popen._touch(f, c, 0.0) for f in folds)] + folds
    for c in places:
        here = [o for o in found if popen._touch(o["box"], c, 1.0)]
        near = [o for o in found if popen._touch(o["box"], c, WALL_IN * ppi)]
        left = left_of(c, near)
        if _longest_piece(left, 6.0 if c in folds else 3.0) < LEFT_OVER_IN * ppi:
            continue
        if here:
            hold.append((c, (min(p[0] for p in left), min(p[1] for p in left),
                             max(p[0] for p in left), max(p[1] for p in left))))
        elif not beside(left):
            alone.append(list(c))
            ends = [min(left, key=lambda p: p[0] * i + p[1] * j)[:2] for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1),
                                                                                 (-1, -1), (1, -1), (-1, 1))]
            a, b = max(((p, q) for p in ends for q in ends), key=lambda e: math.dist(*e))
            leafs.append((alone[-1], {"a": a, "b": b, "len": max(math.dist(a, b), 1.0), "hinge": None}))
    # TWO PIECES HUNG AT THE TWO ENDS OF ONE WALL OPENING, together as long as it is wide, are the leaves of one door
    walls = dl._walls_of(page, ppi) if len(leafs) > 1 else None
    joined: set = set()
    for i, (c, a) in enumerate(leafs):
        for j in range(i + 1, len(leafs)):
            e, b = leafs[j]
            if {i, j} & joined or math.dist(a["a"], b["a"]) > 2 * (a["len"] + b["len"]) \
                    or max(a["len"], b["len"]) > dl.LEAF_IN[1] * ppi:
                continue
            if any(dl._same_doorway(v, w, ppi) and math.dist(v[0], w[0]) > 0.5 * math.dist(*v)
                   and abs(math.dist(*v) - a["len"] - b["len"]) <= 7.0 * ppi
                   for v in dl._doorways(a, walls, getattr(walls, "leaf_weight", 0.0))
                   for w in dl._doorways(b, walls, getattr(walls, "leaf_weight", 0.0))):
                joined |= {i, j}
                alone = [x for x in alone if x is not c and x is not e]
                alone.append([min(c[0], e[0]), min(c[1], e[1]), max(c[2], e[2]), max(c[3], e[3])])
    # TWO FOLDS THAT FACE EACH OTHER across an opening, on one line and with no wall between them, are one door's
    if len(folds) > 1:
        walls = walls or dl._walls_of(page, ppi)
        two = [list(c) for c in alone if any(popen._touch(c, f, 0.0) for f in folds)]
        for i, c in enumerate(two):
            for e in two[i + 1:]:
                k = 0 if abs(c[1] - e[1]) <= ppi and abs(c[3] - e[3]) <= ppi else 1 if abs(c[0] - e[0]) <= ppi and abs(c[2] - e[2]) <= ppi else None
                if k is None or abs((c[k + 2] - c[k]) - (e[k + 2] - e[k])) > ppi or c not in alone or e not in alone:
                    continue
                gap = max(c[k], e[k]) - min(c[k + 2], e[k + 2])
                mid = ((min(c[0], e[0]) + max(c[2], e[2])) / 2, (min(c[1], e[1]) + max(c[3], e[3])) / 2)
                if 0 < gap <= 6 * (c[k + 2] - c[k]) and not any(
                        n >= 0.5 * gap and abs(a[1 - k] - b[1 - k]) <= 0.07 * n and dl._seg_dist(mid, a, b) <= WALL_IN * ppi
                        for a, b, _w, n in walls.near(mid, WALL_IN * ppi)):
                    alone = [x for x in alone if x != c and x != e]
                    alone.append([min(c[0], e[0]), min(c[1], e[1]), max(c[2], e[2]), max(c[3], e[3])])
    # the lines of one door drawn apart from each other (a track, a panel, its place overhead) are one door
    out: List[Dict[str, Any]] = []
    for c in popen._clusters([tuple(c) for c in alone], APART_IN * ppi):
        a, b = (c[0], (c[1] + c[3]) / 2), (c[2], (c[1] + c[3]) / 2)
        if c[3] - c[1] > c[2] - c[0]:
            a, b = ((c[0] + c[2]) / 2, c[1]), ((c[0] + c[2]) / 2, c[3])
        o = dl._opening([{"a": a, "b": b, "len": max(math.dist(a, b), 1.0), "hinge": None}], ppi)
        o.update(unread=True, why="drawn on the door layer in a way that could not be read", gaps=[], on_layer=True,
                 tags=[], doorways=[], box=tuple(c), ppi=ppi)
        out.append(o)
    # (and when a line of it touches a read door's symbol, that symbol is not a second one to check)
    return out, [[round(v, 1) for v in c] for c, part in hold
                 if not any(popen._touch(part, o["box"], APART_IN * ppi) for o in out)]


def _round_by_chance(found: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]]) -> set:
    """With no tag layer, A LENGTH IN A ROUND OUTLINE is a door's width tag when the door it stands at is drawn that wide,
    or when the sheet's width tags are drawn in that very outline (its size). Returns those that are neither: a basin or
    a table a length is written in. [(text, x, y)]"""
    def size(t):
        s = next((s for s in tags if s.get("box") and (s["x"], s["y"]) == (t["x"], t["y"])), None)
        return (s["box"][2] - s["box"][0], s["box"][3] - s["box"][1]) if s else None
    good, bad = [], []
    for o in found:
        for t in [*o["tags"], *([o["size_tag"]] if o.get("size_tag") else [])]:
            v = width_of(t["text"])
            if v is not None:
                (good if dl.drawn_as(o, v) and not (o.get("unread") and not o.get("arcs")) else bad).append((t, size(t)))
    sizes = [z for _t, z in good if z]
    return {(t["text"], t["x"], t["y"]) for t, z in bad
            if not (z and any(abs(z[0] - s[0]) <= 1.5 and abs(z[1] - s[1]) <= 1.5 for s in sizes))}


def _other_looks(marked: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]],
                 numbers: Dict[str, Dict[str, Any]]) -> set:
    """The outlines of `marked` that are not the doors' (lib.plan_door_ledger.doors_outlines). A number at a door drawn
    another width than the schedule gives it does not stand at its door."""
    at = {(t["text"], t["x"], t["y"]) for o in found if not o.get("removal") for t in o["tags"]
          if (w := (numbers.get(t["text"]) or {}).get("width")) is None or dl.drawn_as(o, w)}
    return pdl.doors_outlines(marked, lambda t: (t["text"], t["x"], t["y"]) in at)


def _numbers_at_doors(page, found: Sequence[Dict[str, Any]], numbers: Dict[str, Dict[str, Any]],
                      tags: Sequence[Dict[str, Any]], layered: bool) -> Tuple[List[Dict[str, Any]], set]:
    """DOORS MARKED WITH NUMBERS (1, 2, 101) that the door schedule lists: (one item a mark, the tags that are not
    proven to be doors'). On a door tag layer a tag is a door's. With none, a number in an outline is also a room's or a
    grid line's: the tags drawn in one outline are doors' when the doors they stand at are drawn as wide as the schedule
    says those marks are. A tag of theirs at a door drawn another width is named, and its mark's number is a minimum."""
    def look(t):
        s = next((s for s in tags if (s["x"], s["y"]) == (t["x"], t["y"])), t)
        b = s.get("box")
        return (s.get("shape"), round((b[3] - b[1]) / 3) if b else None)            # (a longer number has a longer box)
    held = [(o, o["tags"][0]) for o in found if o["tags"] and o["tags"][0]["text"] in numbers and not o.get("removal")]
    agree, differ, other = [], [], []
    for o, t in held:
        w = numbers[t["text"]].get("width")
        (other if w is None or o.get("unread") and not o.get("arcs") else agree if dl.drawn_as(o, w) else differ).append((o, t))
    good = set()
    if not layered:
        looks = {look(t) for _o, t in held}
        at = lambda here, z: sum(look(t) == z for _o, t in here)                    # noqa: E731
        in_look = {z: sum(t["text"] in numbers and look(t) == z for t in tags) for z in looks}
        # (one number beside one swing of a door that is not read is a room's as well: it takes two of those, or a door read whole)
        whole = {z for z in looks if sum(1 if o.get("unread") else 2 for o, t in agree if look(t) == z) >= 2}
        good = {z for z in whole if at(agree, z) >= max(1, 3 * at(differ, z)) and 2 * at(held, z) > in_look[z]}
        if len(good) > 1:                                   # two outlines hold numbers at doors: which is the doors'?
            good = set()
    ok = agree + other + (differ if layered else [])
    ok = [(o, t) for o, t in ok if layered or look(t) in good]
    off = [] if layered else [(o, t) for o, t in differ if look(t) in good]
    # a wall's or a window's number in the same outline stands at a folding or a sliding door as well: its size has to be the row's
    odd = [] if layered else [x for x in ok for o, t in (x,) if _special(o) and not _as_scheduled(o, numbers[t["text"]].get("width"))]
    ok, off = [x for x in ok if not any(x is y for y in odd)], off + odd
    loose = [] if layered else [(o, t) for o, t in held if look(t) not in good]
    # THE SAME NUMBERS WHERE NO DOOR IS READ: a door may be there, drawn in a way that is not known
    at_one = {(t["text"], t["x"], t["y"]) for _o, t in held}
    lost = [] if layered else [t for t in tags if t["text"] in numbers and t.get("shape") and not t.get("layer_kind")
                               and (t["text"], t["x"], t["y"]) not in at_one and (not good or look(t) in good)]
    if all(not t.get("shape") for _o, t in ok) and not (layered and ok):
        lost = lost + _as_plain_text(page, numbers, [*tags, *(t for _o, t in held)])
    out = []
    for mark in sorted({t["text"] for t in [*(t for _o, t in held), *lost]}, key=lambda m: (len(m), m)):
        base = {"subject": mark, "class": "number", "kind_of": "door", "mark": mark, "family": numbers[mark]["family"],
                "width_in": numbers[mark].get("width")}
        mine, wrong, doubt = ([(o, t) for o, t in some if t["text"] == mark] for some in (ok, off, loose))
        if mine:
            out.append(dict(base, count=len(mine), counted=True, places=_places([o for o, _t in mine]),
                            detail="the number is in the door schedule and stands at each of these doors"
                                   + ("" if layered else ", drawn as wide as the schedule says")
                                   + _printed_sizes([o for o, _t in mine], mark)))
        for special in (False, True):
            wrong_, n = [(o, t) for o, t in wrong if _special(o) == special], sum(_special(o) == special for o, _t in wrong)
            if not wrong_:
                continue
            how = "of another kind" if special else "drawn another width"
            drawn = "in another way than a single door or a pair" if special else \
                f"{', '.join(sorted({_drawn_words(o) for o, _t in wrong_}))} wide"
            out.append(dict(base, count=n, counted=False, places=_places([o for o, _t in wrong_]),
                            less=[{"mark": mark, "count": 0, "why": f"{n} more tag{'s' if n > 1 else ''} reading {mark} "
                                                                    f"{'stand' if n > 1 else 'stands'} at a door {how}"}],
                            detail=f"{mark} ({n}): {'these numbers stand' if n > 1 else 'this number stands'} at a door drawn "
                                   f"{drawn} and the schedule says "
                                   f"{_feet(numbers[mark]['width'])}, so {'they are' if n > 1 else 'it is'} not in the count"))
        gone = [t for t in lost if t["text"] == mark]
        if gone:
            n = len(gone)
            out.append(dict(base, count=n, counted=False, places=[[round(t["x"], 1), round(t["y"], 1)] for t in gone],
                            **({"plain": True} if all(t.get("plain") for t in gone) else {}),
                            **({"less": [{"mark": mark, "count": 0, "why": f"{n} more tag{'s' if n > 1 else ''} reading {mark} "
                                          f"{'stand' if n > 1 else 'stands'} where no door could be read"}]} if mine else {}),
                            detail=f"{mark} ({n}): {'these numbers stand' if n > 1 else 'this number stands'} where no door could be "
                                   f"read, and whether {'they are' if n > 1 else 'it is'} a door's mark is not shown, so "
                                   f"{'they are' if n > 1 else 'it is'} not in the count"))
        if doubt:
            n = len(doubt)
            out.append(dict(base, count=n, counted=False, places=[[round(t["x"], 1), round(t["y"], 1)] for _o, t in doubt],
                            detail=f"{mark} ({n}): {'these numbers stand' if n > 1 else 'this number stands'} near a door, and "
                                   f"whether {'they are' if n > 1 else 'it is'} the door's mark or a room's number is not "
                                   f"shown, so {'they are' if n > 1 else 'it is'} not in the count"))
    return out, {(t["text"], t["x"], t["y"]) for _o, t in loose}


def _as_plain_text(page, numbers: Dict[str, Dict[str, Any]], known: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The listed numbers printed on the plan as text alone (no outline, or a line under them), where no tag was read: outside
    the tables, not under a room's name, and not already one of the `known` tags."""
    seen = (pts.word_frame(page)[0] or []) if page is not None else []
    regions = pts.proven_schedule_regions(page) if seen else []
    out = []
    for w in seen:
        text, x, y = str(w[0]).strip().upper(), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
        if text not in numbers or not re.search(r"[A-Z-]", text) or pts.in_proven_region((text, x - 1, y - 1, x + 1, y + 1, "ltr"), regions) \
                or pds.named_there(seen, w[1:5]) or any(
                    t["text"] == text and (math.dist((t["x"], t["y"]), (x, y)) <= pdl.SAME_TAG_PT
                                           or (b := t.get("box")) and b[0] <= x <= b[2] and b[1] <= y <= b[3]) for t in known):
            continue
        out.append({"text": text, "x": x, "y": y, "plain": True})
    return out


def _special(o: Dict[str, Any]) -> bool:
    """A folding, a pocket, a sliding door or a pair of two widths."""
    return bool(o.get("kind") or o["sliding"]) and not o.get("unread")


def _as_scheduled(o: Dict[str, Any], w: Optional[float]) -> bool:
    """The leaves of a door that is no plain one come to the width of a schedule row: a bare number near such a door is
    no proof of its own, so the size has to be the row's."""
    if w is None or not o["leaves"]:
        return False
    lens = [lf["len"] for lf in o["leaves"]]
    one = o["drawn_in"] / (sum(lens) / len(lens)) if sum(lens) else 0.0         # inches in a point, from the door itself
    wide = [sum(lens) * one] + ([lens[0] * one] if o["sliding"] or o.get("kind") == "pocket" else [])
    return any(abs(v - w) <= 1.0 for v in wide)


def _drawn_words(o: Dict[str, Any]) -> str:
    return f'{"a pair of " if o["n"] == 2 else ""}{round(o["drawn_in"])}"'


def not_looked_reason(families: Dict[str, Dict[str, Any]], door_marks, numbers: Any = ()) -> str:
    """Why doors with no tag were not looked for on a set: the true reason, never a guess."""
    doors = [f for f in families.values() if f.get("kind") == "door"]
    if not doors:
        return "no door schedule was read"
    if not door_marks and not numbers:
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
    return "its floor plans could not be read for them"


def page_items(*args, **more) -> List[Dict[str, Any]]:
    """The items of one plan page (`page_read`), without its ledger."""
    return page_read(*args, **more)[0]


def page_read(page, rows: Sequence[Dict[str, Any]], listed_kinds: set,
              door_marks: Sequence[str] = (), records: Sequence[Dict[str, Any]] = (),
              shapes: Optional[Dict[str, str]] = None,
              numbers: Optional[Dict[str, Dict[str, Any]]] = None,
              counted_tags: Sequence[Dict[str, Any]] = (), unlisted_marks: Sequence[str] = (),
              refused: Sequence[str] = (), others: Sequence[Tuple[str, Sequence[float]]] = ()
              ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """[{"subject", "class": "width" | "mark" | "untagged", "count", "counted", "detail", ...}] for one plan page.
    `shapes`: {mark: the outline its real tags are drawn in}; the same letters in another outline are a room's.
    `numbers`: {mark: {"family", "width"}} of the marks a door schedule lists that are bare numbers. `counted_tags`: the
    records of the door marks another path counts on this page; `unlisted_marks`: the marks no schedule lists; `refused`:
    the marks whose number that path refuses, each said by it in a line of its own; `others`: (mark, place) of the tags that path
    counts as windows'.
    With them the sheet's ledger (lib.plan_door_ledger), which every door number of the page is held to."""
    numbers = numbers or {}
    tags, layered = page_tags(page)
    listed_marks = {*door_marks, *numbers}
    tags = [pts.as_marked(t, listed_marks) for t in tags]           # (a mark over its size or its hardware set is one tag)
    tags = pma.one_outline_each(page, tags, sorted(listed_marks - {*unlisted_marks}))
    if numbers and not layered:                             # a number under a room's name is the room's
        seen = pts.word_frame(page)[0] or []
        tags = [t for t in tags if t["text"] not in numbers or not (t.get("box") and pds.named_there(seen, t["box"]))]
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
    entries: List[Dict[str, Any]] = []                      # everything counted here, for the ledger
    # A TAG OF ONE LETTER, or in any other form, on the doors' own tag layer: with no schedule read it is listed too,
    # when a door is drawn at it (below)
    lettered = [t for t in tags if t.get("layer_kind") == "door" and "door" not in listed_kinds
                and width_of(t["text"]) is None and t["text"] not in marks and t["text"] not in door_marks
                and not _INCHES.search(t["text"])]
    # THE DRAWN DOORS: to count what no tag names, and to say whether two width tags side by side are two doors or
    # one pair
    doubles = _double_rows(rows)
    # only a tag that is counted as a door may take a drawn door: a printed length that is a dimension may not,
    # or the door beside it would be in neither list
    outline = {(t["x"], t["y"]): t.get("box") for t in tags}
    named = [{"text": printed_as[v], "x": x, "y": y, "box": outline.get((x, y))} for v, places in widths.items()
             for x, y in places]
    legend = [t for t in popen.read_tags(page) if t["legend"]] if layered else []
    other = {t for t, sh in (shapes or {}).items() if sh}
    # (a mark's tag on the windows' layer, where the mark's others are on the doors', takes no door)
    records = [r for r in records if not (r.get("tag") and r.get("label_at") and pma.of_window(tags, str(r["tag"]), r["label_at"]))]
    named += [t for t in tags if width_of(t["text"]) is None
              and (_door_tag(t["text"], door_marks) or t.get("layer_kind") == "door")
              and not (t.get("layer_kind") == "window" and (pma.of_window(tags, t["text"], (t["x"], t["y"])) or (numbers.get(t["text"]) or {}).get("shared")))
              and (t.get("shape") != "diamond" or t["text"] in door_marks)
              and not (t["text"] in other and t.get("shape") and t["shape"] != shapes[t["text"]])
              and not any(math.hypot(t["x"] - g["x"], t["y"] - g["y"]) < 3 for g in legend)]
    def read():
        mine = {(t["x"], t["y"]) for t in named}
        return read_doors(page, named, door_marks, [t for t in tags if (t["x"], t["y"]) not in mine])
    doors = read()
    if not layered and doors["found"] is not None and (no_tag := _round_by_chance(doors["found"], tags)):
        # what only looks like a width tag takes no door: the doors are read again without it
        named = [t for t in named if (t["text"], t["x"], t["y"]) not in no_tag]
        for v in list(widths):
            widths[v] = [(x, y) for x, y in widths[v] if (printed_as[v], x, y) not in no_tag]
            if not widths[v]:
                del widths[v]
        doors = read()
    # THE SAME LETTERS IN ANOTHER OUTLINE are a wall type's or a note's: with no tag layer, the outline that stands at the
    # drawn doors is the doors', and a mark in one that does not takes no door
    other_looks: set = set()
    if not layered and doors["found"] is not None and understood(doors["found"]):
        marked = [t for t in named if width_of(t["text"]) is None and t.get("shape")]
        other_looks = _other_looks(marked, doors["found"], numbers)
        if other_looks:
            named = [t for t in named if width_of(t["text"]) is not None or t.get("shape") not in other_looks]
            doors = read()
    if not layered and doors["found"] and doors["ppi"]:
        _walls_tags(page, doors["found"], tags, doors["ppi"])
        if any(t.get("walled") for t in named):
            named = [t for t in named if not t.get("walled")]
            doors = read()
    if numbers and doors["found"] is not None:
        counted, loose = _numbers_at_doors(page, doors["found"], numbers, [t for t in tags if not t.get("walled")], layered)
        out += counted
        # a number no door is proven to be marked with takes no door, and stands at none
        if not layered:
            shown = {(t["text"], t["x"], t["y"]) for o in doors["found"] for t in o["tags"]} - loose
            keep = [t for t in named if t["text"] not in numbers or (t["text"], t["x"], t["y"]) in shown
                    or any(it["counted"] for it in counted) and (t["text"], t["x"], t["y"]) not in loose]
            if len(keep) < len(named):
                named = keep
                doors = read()
    elif numbers:
        for mark in sorted({t["text"] for t in named if t["text"] in numbers}, key=lambda m: (len(m), m)):
            n = sum(t["text"] == mark for t in named)
            out.append({"subject": mark, "class": "number", "kind_of": "door", "mark": mark, "count": n, "counted": layered,
                        "family": numbers[mark]["family"],
                        "detail": "the number is in the door schedule and is drawn in a door tag" if layered else
                                  f"{mark} ({n}): whether this number is a door's mark or a room's is not shown: "
                                  f"{doors['why']}"})
    found, unread, missed = doors["found"], doors["why"], doors["missed"]
    if found is not None:
        # A WIDTH WITH NO DOOR AT IT is not a door: it is named, and is not in the count
        gone = {(t["text"], t["x"], t["y"]) for t in missed}
        for v in list(widths):
            widths[v] = [(x, y) for x, y in widths[v] if (printed_as[v], x, y) not in gone]
            if not widths[v]:
                del widths[v]
        # A WIDTH AT A DOOR THAT IS NO PLAIN ONE is not in the number of the plain doors of that width: it is named
        special_, words_of = defaultdict(list), {}
        for o in found:
            for t in o["tags"]:
                v = width_of(t["text"])
                if v is None or o.get("kind") not in _NO_PLAIN_DOOR or o.get("removal") or v not in widths:
                    continue
                here = [p for p in widths[v] if math.hypot(p[0] - t["x"], p[1] - t["y"]) < 1]
                if here:
                    widths[v] = [p for p in widths[v] if p not in here]
                    if not any(p is o for p in special_[(printed_as[v], o["kind"])]):       # (one door, however many tags)
                        special_[(printed_as[v], o["kind"])].append(o)
                    words_of[o["kind"]] = _NO_PLAIN_DOOR[o["kind"]]
            for v in [v for v in widths if not widths[v]]:
                del widths[v]
        for (text, kind), os_ in sorted(special_.items()):
            n = len(os_)
            out.append({"subject": text, "class": "other_kind", "kind_of": "door", "count": n, "counted": False, "mark": None,
                        "places": _places(os_),
                        "detail": f"{text} ({n}): the door at {'this tag' if n == 1 else 'each of these tags'} is "
                                  f"{words_of[kind]}, so {'it is' if n == 1 else 'they are'} not among the single doors or the "
                                  f"pairs of this width"})
        # A MARK AND A WIDTH AT ONE DOOR are one door: the mark counts it, and the width is its size
        sized = {(t["text"], t["x"], t["y"]) for o in found if (t := o.get("size_tag"))}
        for v in list(widths):
            widths[v] = [(x, y) for x, y in widths[v] if (printed_as[v], x, y) not in sized]
            if not widths[v]:
                del widths[v]
        for t in lettered:
            if any(u["text"] == t["text"] and math.hypot(u["x"] - t["x"], u["y"] - t["y"]) < 1
                   for o in found if not o.get("removal") for u in o["tags"]):
                marks[t["text"]].append(dict(t, kind="door"))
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
        """A single door drawn at a closet the schedule calls a double door: the door nearest the closet's label, on
        the label's side of every wall."""
        said = []
        if not (doubles and found):
            return ""
        ppi = doors["ppi"]
        walls = dl._walls_of(page, ppi)
        for r in doubles:
            for name in sorted(_closet_names(r)):
                for w in words:
                    if w[0].upper() != name:
                        continue
                    at = ((w[1] + w[3]) / 2, (w[2] + w[4]) / 2)
                    near = sorted((dl._opening_dist(o, at), i) for i, o in enumerate(found)
                                  if not o.get("unread") and _near(o, w, LABEL_IN * ppi)
                                  and not dl.wall_between(at, o, walls))
                    o = found[near[0][1]] if near else None
                    if o and o["n"] == 1 and any(width_of(t["text"]) == v for t in o["tags"]):
                        said.append(f". Schedule and plan disagree: {_on(r.get('sheet'))} calls {name} closets "
                                    f"double doors, this sheet draws a single {v:g}\" door at {name}. Counted as drawn")
        return "".join(dict.fromkeys(said))

    def sliding(v: float, slid: Dict[int, int]) -> None:
        """A SLIDING DOOR is its own kind: never a closet's double door, and no schedule row says it is this one."""
        for panels, k in slid.items():
            name = f'sliding door, two {v:g}" panels' if panels == 2 else f'sliding door, tagged {v:g}"'
            out.append({"subject": name, "class": "sliding", "kind_of": "door", "width_in": v, "count": k,
                        "counted": True, "mark": None,
                        "detail": "two panels that slide past each other are drawn at the tag: one sliding door. "
                                  "The plan does not say which row of the schedule it is"})
    for v, places in sorted(widths.items()):
        link = link_width(v, rows)
        # two tags side by side are doubtful only where the drawing does not say
        pairs = _paired(places)
        special = any(o["n"] == 2 or o["sliding"] for o in found or [] for t in o["tags"] if width_of(t["text"]) == v)
        settled = settle_pairs(found, v, places) if found is not None and (pairs or doubles or special) else None
        if settled is not None:
            sliding(v, settled.get("sliding") or {})
            for n in (1, 2):
                k = settled[n]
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
        counted = not pairs and not special
        detail = link["words"] + against_schedule(v) + closets(v)
        if not counted:
            detail = (f"{len(places)} tags read {printed_as[v]} and {pairs} of them stand side by side: whether two "
                      f"such tags are one door or two is not shown; {detail}")
        out.append({"subject": printed_as[v], "class": "width", "kind_of": "door", "width_in": v,
                    "count": len(places), "counted": counted, "mark": link["mark"], "detail": detail})
    # (a width tag's row is the door's at it: single, pair or sliding)
    of_door = {(t["text"], t["x"], t["y"]): o for o in found or [] for t in o["tags"]}
    for v, places in widths.items():
        for x, y in places:
            o = of_door.get((printed_as[v], x, y))
            if o is not None and o["sliding"] and not o.get("kind"):
                n = len([t for t in o["tags"] if width_of(t["text"]) == v])
                row = ("sliding", f'sliding door, two {v:g}" panels' if n == 2 else f'sliding door, tagged {v:g}"')
                if any(e["row"] == row and math.dist(e["at"], (u["x"], u["y"])) < 1 for e in entries for u in o["tags"]):
                    continue                                # the tag of its other panel
            else:
                pair = o is not None and o["n"] == 2 and (len(o["tags"]) == 2 or abs(o["drawn_in"] - v) <= dl.WIDTH_TOL_IN)
                row = ("width", 2 if pair else 1, v)
                if pair and any(e["row"] == row and math.dist(e["at"], (u["x"], u["y"])) < 1 for e in entries for u in o["tags"]):
                    continue                                # the tag of its other leaf
            entries.append(pdl.entry(row, (x, y), outline.get((x, y)), words=printed_as[v]))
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
            if why is None and got[0]["kind"] == "door":
                entries += [pdl.entry(("mark", mark), (g["x"], g["y"]), g.get("box"), look=g.get("shape")) for g in got]
            out.append({"subject": mark, "class": "mark", "kind_of": got[0]["kind"], "count": len(got),
                        "counted": why is None, "mark": None,
                        "detail": why or f"no {got[0]['kind']} schedule was read: size not shown"
                                         + _printed_sizes(found, mark)})
    there = listed_already(found, records, missed) if found is not None and records else set()
    if found is not None and there:
        # a mark the layer path gave its door: that door is in the mark's number and in no other
        given = [r for r in records if r.get("tag") and r.get("label_at") and r.get("symbol_bbox")]
        missed = [t for t in missed if not any(
            r["tag"] == t["text"] and math.hypot(t["x"] - r["label_at"][0], t["y"] - r["label_at"][1]) < 3
            and any(popen._touch(found[i]["box"], r["symbol_bbox"], 1.0) for i in there) for r in given)]
    unlisted = [o for i, o in enumerate(found or []) if i not in there]
    clear = found is not None and doors_read(found, missed)
    # A DOOR WITH THE WORDS OF A MARK OR THE OUTLINE OF A TAG AT IT has a tag, and it was not read: it is never a door with none
    if found is not None:
        for o in found:                     # (the words of two texts printed over each other are no mark of their own)
            if o["tags"] and not o.get("size_tag") and _run_together(o["tags"][0]["text"], {*door_marks, *numbers}):
                o["tags"], o["tag_blurred"] = [], True
        named_by = {i for r in records if r.get("tag") and r.get("symbol_bbox") for i in there
                    if popen._touch(found[i]["box"], r["symbol_bbox"], 1.0)}
        open_ = [o for o in [*unlisted, *(found[i] for i in sorted(there - named_by))]
                 if not (o["tags"] or o.get("removal") or o.get("elevator")) and (clear or o.get("unread") or o.get("on_layer") or drawn_whole(o))]
        walled = [(t["x"], t["y"]) for t in tags if t.get("walled")]
        ours = [(str(r["tag"]), r["label_at"]) for r in counted_tags if r.get("tag") and r.get("label_at")
                and not any(math.dist(r["label_at"][:2], w) < pdl.SAME_TAG_PT for w in walled)]
        _tags_not_read(page, found, open_, sorted({*door_marks, *numbers}), tags, ours, _one_size(rows), doors["ppi"])
        _frames_not_read(page, found, open_, {*door_marks, *numbers}, [*tags, *({"x": at[0], "y": at[1]} for _m, at in ours)], doors["ppi"])
        _marks_beside(page, found, missed, doors["ppi"])
        rest = [o for o in [*unlisted, *(found[i] for i in sorted(there - named_by))] if not (o.get("removal") or o.get("elevator"))]
        used = [(t["x"], t["y"]) for o in found for t in pdl._tag_of(o)] + [p[:2] for _m, p in ours]
        late = pma.at_untagged_doors(page, rest, found, sorted({*door_marks, *numbers}), tags, used, doors["ppi"], others)
        _marks_within(page, found, sorted({*door_marks, *numbers} - {*unlisted_marks}), tags, ours, doors["ppi"])
        open_ += [o for o in late if not any(o is p for p in open_)]
        named_ = _unread_tag_items(out, [o for o in open_ if o.get("text_marks") or o.get("tag_frame")], records)
        unlisted = [o for o in unlisted if not any(o is p for p in named_)]
    # A SHEET WHOSE TAGS ARE PART OF A PICTURE says that first: its lines, or its scales, are not why (lib.plan_picture_tags)
    pictured = None
    if not clear:
        from lib import plan_picture_tags
        pictured = plan_picture_tags.reason(page, named, door_marks, counted_tags, unread or "its lines did not let us tell a door from other lines")
    if found is not None and not clear:
        out.append(dict(not_understood(found), **({"detail": f"doors with no tag were not counted here: {pictured}"} if pictured else {})))
    elif found is not None:
        drawn = untagged_items(unlisted)
        if any(found[i].get("elevator") for i in there):      # the layer path lists those: no count of them here
            drawn = [it for it in drawn if it["class"] != "elevator"]
        out += drawn
    elif unread:
        out.append({"subject": "(all)", "class": "untagged", "kind_of": "door", "count": 0, "counted": False,
                    "mark": None, "detail": f"doors with no tag were not counted here: {pictured or unread}"})
    if found is not None:
        if not clear:                       # the doors known by a swing alone are named on every sheet
            out += untagged_items([o for o in unlisted if o.get("unread")
                                   or drawn_whole(o) and (o["sliding"] or o["on_layer"] and o["width_in"] is None)])
            if not widths:                  # no door there has a width for its tag: such a length is a dimension
                missed = [t for t in missed if width_of(t["text"]) is None]
        closed = {it["subject"] for it in out if it["class"] in ("width", "mark") and not it["counted"]}
        closed |= {it["subject"] for it in out if it["class"] == "number"} - {it["subject"] for it in out if it["counted"]}
        # A NUMBER IN A DOOR'S TAG THAT NO DOOR SCHEDULE LISTS names its door and counts it nowhere: it is said
        known = {*closed, *(it["subject"] for it in out if it["counted"]), *door_marks}
        for text, ts in _by_text([o["tags"][0] for o in found if o["tags"] and not o.get("removal") and not o.get("unread")
                                  and psm.is_numeric(o["tags"][0]["text"])] if "door" in listed_kinds else []):
            if text not in known and text not in numbers and width_of(text) is None:
                n = len(ts)
                out.append({"subject": text, "class": "number", "kind_of": "door", "mark": None, "count": n, "counted": False,
                            "places": [[round(t["x"], 1), round(t["y"], 1)] for t in ts], "unlisted": True,
                            "detail": f"{text} ({n}): {'these numbers stand' if n > 1 else 'this number stands'} at a door and "
                                      f"no door schedule lists {'them' if n > 1 else 'it'}, so "
                                      f"{'they are' if n > 1 else 'it is'} not in the count"})
        closed |= {o["tags"][0]["text"] for o in found if o["tags"] and psm.is_numeric(o["tags"][0]["text"])
                   and "door" in listed_kinds} - known
        out += tags_with_no_door(missed, bool(widths), clear)
        unread_at, out_ = len(out), widths_that_differ(found)
        out += out_ + removal_items(found)
        out += _marked_widths(found, rows)
        out += _symbols_to_check(doors["hold"])
    # ── everything counted on the sheet, held to the doors drawn on it ──
    # (the symbol a layered sheet gives a tag is a door when some of it is on the doors' layer: a window tag that has a door
    # mark's letters is given its window)
    door_ink = [d["rect"] for d in page.drawings if d.get("rect") and popen._symbol_kind(d.get("layer") or "") == "door"] if layered else []
    for r in counted_tags:
        if r.get("tag") and r.get("label_at"):
            sym = r.get("symbol_bbox") if layered else None
            if sym and not any(popen._touch(sym, b, 1.0) for b in door_ink):
                sym = None
            entries.append(pdl.entry(("mark", r["tag"]), r["label_at"], r.get("label_box"), sym,
                                     None if layered else r.get("look")))
    for it in out:
        if it["class"] == "number" and it["counted"]:
            for o in found or []:
                if o["tags"] and o["tags"][0]["text"] == it["subject"] and [round(v, 1) for v in o["box"]] in it.get("places", []):
                    t = o["tags"][0]
                    entries.append(pdl.entry(("mark", it["subject"]), (t["x"], t["y"]), t.get("box")))
        elif it["class"] == "untagged" and it["counted"]:
            entries += [pdl.entry(("untagged", it["leaves"], it["width_in"]), b[:2], b, words=f'{it["width_in"]:g}"')
                        for b in it["places"]]
    if found is not None:                   # (a tag is said to be counted when it is: its place is among the entries)
        at = [(e["row"][1] if e["row"][0] == "mark" else None, e["at"], e["box"]) for e in entries]
        out[unread_at:unread_at] = tags_of_unread_doors(found, records, sorted(closed), lambda t: any(
            (math.dist(p, (t["x"], t["y"])) <= pdl.SAME_TAG_PT or m and b and b[0] <= t["x"] <= b[2] and b[1] <= t["y"] <= b[3])
            and m in (None, t["text"]) for m, p, b in at))
    # WHAT A LINE OF THE SHEET TAKES FROM A NUMBER is taken here, once: the second mark of one door, a door to be removed,
    # a door counted by its width that a mark off the doors may name (that mark is read, and counts)
    less = []
    for it in out:
        for one in it.pop("less", None) or []:
            less.append({"rows": [("mark", one["mark"])] if "mark" in one else
                         [(kind, one["leaves"], one["width"]) for kind in ("untagged", "width")],
                         "places": it.get("places") or [], "count": int(one["count"]), "why": one["why"]})
    for t in missed or ():
        for e in entries if t.get("perhaps") else ():
            if e["row"] == ("mark", t["text"]) and math.dist(e["at"], (t["x"], t["y"])) <= 1.0:
                e["also"] = True
    again = drawn_again(page)
    for e in entries:
        if (title := again(e["at"])):
            e["view"] = title
        if e["row"][0] == "mark" and any(t.get("walled") and math.dist(e["at"], (t["x"], t["y"])) < pdl.SAME_TAG_PT for t in tags):
            e["walled"] = True
        if e["row"][0] == "mark" and pma.of_window(tags, str(e["row"][1]), e["at"]):
            e["window"] = True
        if hasattr(page, "beyond") and page.beyond(*e["at"][:2]):
            e["off"] = True                 # (drawn off both plans of a sheet that has one for each floor)
    printed = pma.places(page, sorted({*door_marks, *numbers} - {*unlisted_marks}))
    own = {(t["x"], t["y"]) for o in found or [] for t in o["tags"]}
    taken = pma.one_place_each(printed, entries, lambda e: any(math.dist(e["at"], p) <= 1.0 for p in own))
    # (a width tag at which no door could be read is a door of that width, or none: the row of its width is a minimum, but for a tag in
    # the open floor, where no wall is near that a door could stand in)
    by_width = {e["row"] for e in entries if e["row"][0] == "width"}
    for it in out:
        v = width_of(str(it["subject"])) if it["class"] == "tag_no_door" and not it["counted"] else None
        its = [row for row in (("width", 1, v), ("width", 2, v)) if row in by_width][:1]
        n = pma.near_a_wall(page, it.get("places") or [], doors.get("ppi")) if its else 0
        if n:
            less.append({"rows": its, "places": [], "count": 0, "why": pdl._why("no door at a width", n)})
    for it in pma.widths_left(page, out, found or [], doors.get("ppi"), tags):
        less.append({"rows": [it.pop("row")], "places": [], "count": 0, "why": pdl._why("named", it["count"])})
        out.append(it)
    pma.tie(page, entries, found or [], doors.get("ppi"))
    ledger = pdl.of_sheet(found, entries, read=clear, ppi=doors.get("ppi"),
                          not_doors=sorted(other_looks), hold=doors["hold"], sizes=_one_size(rows), less=less)
    # where every counted width tag stands (both of a pair's): the floor picture circles them, and a tap on one is a door counted
    by_width = {it["width_in"] for it in out if it["class"] in ("width", "sliding") and it["counted"]}
    ledger["widths"] = [{"x": round(x, 1), "y": round(y, 1), "text": printed_as[v],
                         **({"box": [round(b, 1) for b in outline[(x, y)]]} if outline.get((x, y)) else {})}
                        for v in sorted(widths) if v in by_width for x, y in widths[v]]
    if ledger["read"]:
        out += marks_in_two_widths(found, sorted({e["row"][1] for e in entries if e["row"][0] == "mark"}))
    # A DOOR WHOSE TAG IS COUNTED NOWHERE is named: its mark was not settled, and the door is drawn all the same
    has_line = {it["subject"] for it in out if not it["counted"]} | set(refused)
    held, loose = set(ledger.pop("doors")), set(ledger.pop("loose"))
    silent: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    sizes = _one_size(rows)
    kinds = {tuple(p) for it in out if it["class"] == "other_kind" for p in it.get("places") or []}     # named by its kind
    kinds |= {tuple(p) for it in out if it["class"] == "tag_unread_door" and not it.get("in_the_count") for p in it["places"]}
    for i, o in enumerate(found or []):
        if o["tags"] and (round(o["tags"][0]["x"], 1), round(o["tags"][0]["y"], 1)) in kinds:
            continue                                        # named already as a door that could not be read
        if tuple(_places([o])[0]) not in kinds and i not in held and i not in there and ledger["read"] and o["tags"] and not o.get("removal") \
                and (o["tags"][0]["text"] not in has_line or i in loose or o.get("kind") == "uneven"
                     or (w := sizes.get(o["tags"][0]["text"])) and doors["ppi"]
                     and (dl.other_size(o, w, doors["ppi"]) or _not_that_wide(o, w))):
            silent[o["tags"][0]["text"]].append(o)
    for text, os_ in sorted(silent.items()):
        n = len(os_)
        why = "no door schedule lists the mark" if text in unlisted_marks else "which type the mark is could not be settled"
        out.append({"subject": text, "class": "other_kind", "kind_of": "door", "count": n, "counted": False, "mark": None,
                    "places": _places(os_), **({"unlisted": True} if text in unlisted_marks else {}),
                    "detail": f"{text} ({n}): the door at {'this tag' if n == 1 else 'each of these tags'} is drawn, and {why}, "
                              f"so {'it is' if n == 1 else 'they are'} not in the count"})
    said = {(it["subject"], tuple(p)) for it in out for p in it.get("places") or [] if it["class"] == "tag_no_door"}
    out += [it for it in ledger.pop("items") if not all((it["subject"], tuple(p)) in said for p in it["places"])]
    # a number said to stand where no door could be read is not said, at that place, to have no door
    unsure = {(it["subject"], tuple(p)) for it in out for p in it.get("places") or [] if it["class"] == "number" and not it["counted"]}
    out = [it for it in out if it["class"] != "tag_no_door" or not it.get("places")
           or not all((it["subject"], tuple(p)) in unsure for p in it["places"])]
    out += pma.close(page, ledger, out, printed, taken, entries, tags, found or [], doors.get("ppi"), refused, others)
    pdl.unsettled(ledger, out, lambda mark: width_of(mark) is None, listed_marks)
    return with_places(out, page), ledger


def _not_that_wide(o: Dict[str, Any], w: float) -> bool:
    """The width printed at this door, or the one its sliding panels are drawn with, is not the width its mark's schedule
    row gives, nor are its leaves together."""
    v = o["width_in"] if o["width_in"] is not None else o["drawn_in"] if o["sliding"] else None
    return v is not None and min(abs(v - w), abs(o["n"] * v - w)) > dl.WIDTH_TOL_IN


#: the doors that are no plain single door and no pair of one width: what a width tag at one names
_NO_PLAIN_DOOR = {"folding": "a folding door", "uneven": "a pair of leaves of two widths", "pocket": "a pocket door",
                  "surface": "a door that slides along the face of the wall",
                  "two ways": "a pair that swings both ways", "same": "two leaves in one opening",
                  "end to end": "two panels end to end"}


def _printed_sizes(found: Optional[Sequence[Dict[str, Any]]], mark: str) -> str:
    """The widths printed at the doors of a mark no schedule lists."""
    by: Dict[Tuple[int, float], int] = defaultdict(int)
    for o in found or []:
        if o["tags"] and o["tags"][0]["text"] == mark and not o.get("removal"):
            w = o["width_in"] if o["width_in"] is not None else width_of((o.get("size_tag") or {}).get("text") or "")
            if w is not None:
                by[(o["n"], w)] += 1
    said = ", ".join(f"{k} at {_size_words(n, w)}" for (n, w), k in sorted(by.items()))
    full = pdw.printed([o for o in found or [] if o["tags"] and o["tags"][0]["text"] == mark and not o.get("removal")])
    return f" in a schedule; the plan prints widths: {said}" + (f", full size {full}" if full else "") if said else ""


def legend_item(page) -> List[Dict[str, Any]]:
    """The sample doors of a legend, which are left out (lib.plan_legend_samples): said once a sheet."""
    here = pls.samples(page)
    if not here:
        return []
    n = len(here)
    return [{"subject": "sample in a legend", "class": "legend", "kind_of": "door", "count": n, "counted": False,
             "mark": None, "places": [[round(v, 1) for v in b] for b in here],
             "detail": f"{n} drawing{'s' if n > 1 else ''} in a legend {'are samples' if n > 1 else 'is a sample'} and "
                       f"{'are' if n > 1 else 'is'} not counted as a door"}]


def _on_each(it: Dict[str, Any], levels: Sequence[str]) -> Dict[str, Any]:
    """A line that leaves something out of the count of a sheet drawn for several floors: it is left out on each."""
    k = len(levels)
    if not k and it.get("confirm_width_in"):               # (a Yes would add to no floor's number: lib.plan_width_questions._waiting)
        return dict(it, detail=re.sub(r"\(one answer settles [^)]*\)", "(which floor this sheet is for is not read, so it is not asked)", str(it["detail"])))
    if k < 2 or it.get("counted") or it.get("in_the_count") or not it.get("count") \
            or it["class"] not in ("untagged", "unread_door", "removal", "tag_no_door", "may_hold"):
        return it
    each = f"on each of {k} floors ({k * it['count']} in all)"
    text = str(it["detail"])
    said = re.sub(r"(no tag and (?:is|are) not in this count|and (?:is|are) not in this count)", rf"\1, {each}", text, count=1)
    return dict(it, detail=said if said != text else f"{text} This is {each}." if text.endswith(".") else f"{text}, {each}")


def _symbols_to_check(places: Sequence[Sequence[float]]) -> List[Dict[str, Any]]:
    """One item for a sheet's door symbols whose ink the doors read in them do not explain (ink_left)."""
    if not places:
        return []
    said = ("A door symbol at this place may hold another door. Check the plan." if len(places) == 1 else
            f"{len(places)} door symbols on this sheet may each hold another door. Check the plan.")
    return [{"subject": "may hold another door", "class": "may_hold", "kind_of": "door", "count": len(places),
             "counted": False, "mark": None, "places": list(places), "detail": said}]


#: true of every plan, and said once a set: what no reader of leaves and swings can see
NO_LEAF_NOTE = ("An opening with no tag, no door leaf and no swing drawn (a garage door, a pocket door, a cased opening) "
                "is not counted or named")


def _layerless_read(whole, page, families: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """What the tag-symbol path counts on a page with no tag layers: as lib.plan_openings.run_openings read it, when it is
    this very page, else read here."""
    kept = getattr(whole, "_openings_read", None)
    if kept is not None:
        return kept
    run = {n: f for n, f in families.items() if f.get("tags")}
    return popen.floor_records(page, popen.with_listed(run, families), None, "") if run else {}


def _unlisted_doors(got: Dict[str, Any], families: Dict[str, Dict[str, Any]]) -> Tuple[List[str], List[Dict[str, Any]]]:
    """(the marks no schedule lists that are drawn as this set's door tags are, a record for each place of theirs that is
    counted from the plans). Such a mark stands at its door like any other: no other number may hold that door. A mark
    whose letters are a window schedule's is a window's."""
    letters = lambda t: re.sub(r"[-\d].*$", "", str(t))                         # noqa: E731
    of_windows = {letters(t) for f in families.values() if f.get("kind") == "window" for t in f.get("tags") or []}
    of_doors = {letters(t) for f in families.values() if f.get("kind") == "door" for t in f.get("tags") or []}
    marks = {str(t["text"]) for t in got.get("orphans") or [] if t.get("text")}
    marks = sorted(m for m in marks if letters(m) in of_doors - of_windows and width_of(m) is None)
    places = [{"tag": m, "label_at": (x, y), "label_box": tuple(b)} for m in marks
              for u in [(got.get("unlisted") or {}).get(m)] if u and u.get("proven") and not u.get("why")
              for x, y, b in u.get("places") or []]
    return marks, places


def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any],
           schedules: Sequence[Dict[str, Any]], families: Dict[str, Dict[str, Any]], *,
           track: str = "filed") -> List[Dict[str, Any]]:
    """Set health items (kind KIND), one per tag per plan sheet. A sheet that cannot be read is said, never
    skipped in silence."""
    rows = door_rows(schedules)
    listed = {f.get("kind") for f in families.values() if f.get("tags") or f.get("numeric") or f.get("unproven")
              or f.get("ambiguous")}
    # DOORS WITH NO TAG are read on every plan, a door tag being known by any mark the schedules declare; on a plan
    # with door tag layers the doors the layer path already lists (`records`) are left to it
    doors_ = [f for f in families.values() if f.get("kind") == "door"]
    declared = sorted({str(t) for f in doors_ for t in list(f.get("tags") or []) + list(f.get("numeric") or [])
                       + [u[0] for u in f.get("unproven") or []] + list(f.get("widths") or {}) + list(f.get("ambiguous") or [])})
    door_marks = sorted({t for f in doors_ if f.get("widths")
                         for t in list(f.get("tags") or []) + [u[0] for u in f.get("unproven") or []]
                         if _MARK.match(t)})
    numbers: Dict[str, Dict[str, Any]] = {}
    for name, f in families.items():
        if f.get("kind") == "door":
            for t in {str(t) for t in [*(f.get("numeric") or []), *(f.get("widths") or {})] if psm.is_numeric(str(t))} \
                    - {str(t) for t in f.get("tags") or []}:
                numbers[t] = {"family": name, "width": (f.get("widths") or {}).get(t), "sheet": f.get("sheet")}
            # A MARK THE WINDOW SCHEDULE LISTS TOO is told as a bare number is: by the doors its tags stand at
            for t, others in (f.get("shared") or {}).items():
                if all((families.get(n) or {}).get("kind") == "window" for n in others):
                    numbers[t] = {"family": name, "width": (f.get("widths") or {}).get(t), "sheet": f.get("sheet"), "shared": True}
    drawn_in = {t: sh for f in doors_ for t, sh in (f.get("shapes") or {}).items()}
    out: List[Dict[str, Any]] = []
    differ: List[Dict[str, Any]] = []
    looked: List[Tuple[str, Dict[str, Any]]] = []       # the sheets read for doors with no tag
    listed_tags = {n: f for n, f in families.items() if f.get("kind") == "door" and f.get("tags")}
    ledgers: List[Dict[str, Any]] = []
    seen: set = set()
    for f in floors or []:
        p = f.get("arch_p") or {}
        sheet = str(p.get("sheet_number") or f.get("sheet") or f"p{p.get('page_number')}")
        # (one page once; two pages that carry one sheet number are two plans, and each is held to its own doors; so are the
        # two drawings of a sheet that has a plan for each floor)
        page_id = p.get("page_id")
        if (key := (str(page_id), str(p.get("viewport_bbox") or "")) if page_id is not None else sheet) in seen:
            continue
        seen.add(key)
        from lib.plan_glyph_pass import _own_levels
        from lib.plan_sheet_roles import more_floors, several_plans
        levels = [str(x) for x in p.get("typical_levels") or _own_levels(p)]
        of_page = {"track": track, "sheet": sheet, "page_id": page_id, "levels": levels}
        if any(more_floors(p.get(k)) for k in ("sheet_title", "printed_sheet_title")):
            of_page["floors"] = True                        # (every number of the sheet is a minimum: lib.plan_door_ledger)
        try:
            whole = open_page(p)
            if len(levels) > 1 and not p.get("typical_levels") and (
                    several_plans(p.get("sheet_title")) or _one_plan_each(whole)):
                levels = of_page["levels"] = []             # (which of its floors a door of it is on is not known)
            page = pls.without_samples(whole)
            records: List[Dict[str, Any]] = []
            if listed_tags and popen.is_layered(page):      # what the layer path stores for this sheet
                got = popen.floor_records(page, popen.with_listed(families, families), None, "")
                records = [r for n in listed_tags for r in got["records"].get(n) or []]
            else:
                got = _layerless_read(whole, page, families) if listed_tags else {}
            doors_of = {n: f for n, f in families.items() if f.get("kind") == "door"}
            tags_ = [dict(r, look=(families[n].get("shapes") or {}).get(r.get("tag"))) for n in doors_of
                     for r in (got.get("records") or {}).get(n) or [] if r.get("tag")]
            extra, places_ = _unlisted_doors(got, families)
            items, ledger = page_read(
                page, rows, listed, sorted({*declared, *extra}), records, drawn_in, numbers, tags_ + places_,
                sorted({str(t["text"]) for t in got.get("orphans") or [] if t.get("text")} - set(declared)),
                [str(c["tag"]) for c in got.get("count_refused") or [] if not any(r.get("tag") == c["tag"] for r in records)],
                [(str(r["tag"]), r["label_at"]) for n, f_ in families.items() if f_.get("kind") == "window"
                 for r in (got.get("records") or {}).get(n) or [] if r.get("tag") and r.get("label_at")])
            ledgers.append({**of_page, "read": False, "rows": [], **ledger})
            items += with_places(legend_item(whole), whole)
            if not f.get("ledger_only"):
                looked.append((sheet, p))
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("plan tags on %s not counted: %r", sheet, e)
            # (its tags keep their count, as "at least": nothing held them to the doors drawn there)
            ledgers.append({**of_page, "read": False, "rows": [], "failed": True})
            if f.get("ledger_only"):
                continue
            out.append({"kind": KIND, "sheet": sheet, "page_id": page_id, "subject": "(all)", "track": track, "class": "untagged",
                        "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": str(p.get("sheet_title") or ""),
                        "levels": levels, "error": type(e).__name__,
                        "detail": "doors with no tag were not counted here: the sheet prints doors that could not be read. "
                                  "Count this sheet's doors by hand"})
            continue
        if f.get("ledger_only"):        # whether this plan counts is asked: its tags are held, and nothing of it is added
            continue
        differ += [dict(it, sheet=sheet) for it in items if it["class"] == "schedule_plan"]
        for it in items:
            if it["class"] != "schedule_plan":
                out.append(dict(_on_each(it, levels), kind=KIND, sheet=sheet, page_id=page_id, track=track,
                                floor=str(p.get("sheet_title") or ""), levels=levels))
    out += disagreements(differ, track)
    had = {it["subject"] for it in out if it.get("class") in ("number", "tag_no_door")}
    for t, f in sorted(numbers.items(), key=lambda kv: (len(kv[0]), kv[0])) if looked else ():
        if t not in had and not f.get("shared"):
            out.append({"kind": KIND, "sheet": str(f["sheet"] or ""), "track": track, "subject": t, "class": "number",
                        "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "", "levels": [],
                        "family": f["family"],
                        "detail": f"{t} (DOOR SCHEDULE): in the schedule, but not counted - no plan prints it at a door that could be read"})
    if looked:
        names = ", ".join(sheet for sheet, _p in looked)
        out.append({"kind": KIND, "sheet": names, "track": track, "subject": "(all)", "class": "not_seen",
                    "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "", "levels": [],
                    "detail": NO_LEAF_NOTE,
                    "ledger": ledgers})
    elif any(led["rows"] or led.get("failed") or led.get("floors") for led in ledgers):
        out.append({"kind": KIND, "sheet": ", ".join(led["sheet"] for led in ledgers), "track": track, "subject": "(all)",
                    "class": "not_seen", "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "",
                    "levels": [], "detail": NO_LEAF_NOTE, "ledger": ledgers})
    if seen and not looked:                 # silence is an undercount nobody sees
        why = not_looked_reason(families, door_marks, numbers)
        out.append({"kind": KIND, "sheet": "(set)", "track": track, "subject": "(all)", "class": "untagged",
                    "kind_of": "door", "count": 0, "counted": False, "mark": None, "floor": "", "levels": [],
                    "detail": f"Doors with no tag were not looked for on this set: {why}"})
    return out
