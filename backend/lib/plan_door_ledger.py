"""THE DOOR LEDGER: ONE DRAWN DOOR, ONE COUNTED ENTRY. Every door number passes here last, whatever path made it.

    of_sheet(found, entries, ...)  -> what one plan sheet can prove of the door numbers counted on it
    gate(out, refused, ...)        -> the takeoff's door lines, held to it, and held against each other

An ENTRY is one thing a path counted: a mark's tag, a tag that holds a width, a mark no schedule lists, a door with no
tag counted by the width printed at it, a sliding door. The leaf reader says which doors are drawn
(lib.plan_plan_tags.read_doors); the ledger matches the two, one to one.

ON A SHEET WHOSE DOORS ARE READ an entry is proven when it has a drawn door of its own and nothing else is counted at
that door. A row with an entry that is not proven, or with a drawn door beside one of its tags that nothing explains, is
"at least" the doors that are proven, and each doubtful place is named once with what is true of it.

ON A SHEET WHOSE DOORS COULD NOT BE READ the tags keep their count (their placement is not proven, and the sheet says
so). But a tag where nothing at all is drawn like a door, a second outline round the letters of one schedule, and two
entries within one doorway are never confirmed.

Then the finished lines are read against each other (`agree`): no mark is both counted and said not to be.

    hold(books, records)           -> the counts of the marks that every answer is read from, held to the ledgers

The takeoff's lines and an answer in the chat are made from the same held counts, so neither can state a number the
other has taken back. A door sheet with counted tags and no ledger is not a sure one: it was not checked.

Pure: openings and tags in, numbers and words out."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_door_leaves as dl
from lib import plan_schedule_marks as psm
from lib import plan_sources as psrc

#: a tag of a door and the entry read from it are one place within this (points)
SAME_TAG_PT = 12.0
#: two tags nearer than this stand in one doorway (inches), or, where the scale is not known, in outline heights
ONE_DOORWAY_IN, ONE_DOORWAY_TAGS = 24.0, 1.6
#: further than this from anything drawn like a door, no door can be a tag's (inches)
NOWHERE_IN = 2 * dl.TAG_REACH_IN
#: an outline is not the doors' when less than this part of its tags stand at a door and another outline's do
AT_DOORS = 0.6

#: words before a reason a counted line is a minimum (lib.plan_takeoff_plain._at_least_why reads them)
SHORT = "at least this many: "


#: a door is nearer to a mark than another by more than this, and a mark this near a doorway stands in it (inches)
NEARER_IN, IN_DOORWAY_IN = 3.0, 6.0


#: a door further from a mark than this is its own only by its line, or where the tag of the nearer door may be that door's (inches)
FAR_DOOR_IN = 36.0


def _other_half(found: Sequence[Dict[str, Any]], taken: Dict[int, List[int]], i: int, ppi: float) -> List[Tuple[int, Any]]:
    """The marks of the other half of folding door `i`, each with the doorway the two hang in: they are one door."""
    o = found[i]
    if o.get("kind") != "folding":
        return []
    ends = [p for lf in o["leaves"] for p in (lf["a"], lf["b"])]

    def hangs_in(v) -> bool:
        """At one end of the doorway, and between its ends."""
        n, (a, b) = math.dist(*v) or 1.0, v
        along = ((o["centre"][0] - a[0]) * (b[0] - a[0]) + (o["centre"][1] - a[1]) * (b[1] - a[1])) / n
        return 0.0 <= along <= n and any(math.dist(p, q) <= dl.SAME_PLACE_IN * ppi for p in ends for q in v)
    return [(m, v) for k, ms in taken.items() if k != i and found[k].get("kind") == "folding" for v in found[k].get("doorways") or []
            if hangs_in(v) or any(dl._same_doorway(w, v, ppi) for w in o.get("doorways") or []) for m in ms]


def stands_like_the_others(found: Sequence[Dict[str, Any]], at: Sequence[float], far: float, others: Sequence[Sequence[float]], ppi: float) -> bool:
    """`far` (points) is how the sheet sets its tags off their doors: at least three of the other marks, and half of them, have a door
    as far as that."""
    its = [any(abs(dl._reach(o, p, ppi) - far) <= 1.5 * ppi for o in found) for p in others if math.dist(p, at) > SAME_TAG_PT]
    return sum(its) >= max(3, 0.5 * len(its))


def entry(row: Tuple[Any, ...], at: Sequence[float], box: Optional[Sequence[float]] = None,
          symbol: Optional[Sequence[float]] = None, look: Optional[str] = None, words: str = "") -> Dict[str, Any]:
    """One counted thing. `row`: ("mark", text) | ("width", leaves, inches) | ("sliding", name) | ("untagged", leaves,
    inches); `symbol`: the door the layer path gave the tag; `look`: the outline it is drawn in."""
    return {"row": row, "at": (float(at[0]), float(at[1])), "box": box, "symbol": symbol, "look": look,
            "words": words or str(row[1])}


def _touch(a, b, pad: float) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def _tag_of(o: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [*o["tags"], *([o["size_tag"]] if o.get("size_tag") else [])]


def _door_of(e: Dict[str, Any], found: Sequence[Dict[str, Any]], boxes: Dict[Tuple[float, ...], int]) -> Optional[int]:
    """The drawn door an entry is counted for, or None."""
    if e["row"][0] == "untagged":
        return boxes.get(tuple(round(v, 1) for v in e["box"]))
    x, y = e["at"]
    best = None
    for i, o in enumerate(found):
        for t in o["tags"]:
            b = t.get("box")
            d = math.hypot(t["x"] - x, t["y"] - y)
            if d <= SAME_TAG_PT and (best is None or d < best[0]) \
                    or b and b[0] <= x <= b[2] and b[1] <= y <= b[3] and best is None:
                best = (d, i)
    return best[1] if best else None


def _by_symbol(e: Dict[str, Any], found: Sequence[Dict[str, Any]], taken: Dict[int, List[int]]) -> Optional[int]:
    """The door drawn in the symbol the layer path gave this tag, when no other entry has it. -1: its symbol is on the
    doors' own layer and no door is read in it."""
    b = e["symbol"]
    if not b:
        return None
    here = [i for i, o in enumerate(found) if _touch(o["box"], b, 1.0) and not o.get("removal")]
    if not here:
        return -1
    free = [i for i in here if i not in taken and not found[i]["tags"]]
    mid = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    return min(free, key=lambda i: math.dist(found[i]["centre"], mid)) if free else None


def _covers(a: Sequence[float], b: Sequence[float], by: float) -> bool:
    """Box `a` holds box `b`, but for `by` points."""
    return a[0] - by <= b[0] and a[1] - by <= b[1] and a[2] + by >= b[2] and a[3] + by >= b[3]


def _swings(o: Dict[str, Any]) -> bool:
    """A swing is drawn at the door."""
    return bool(o.get("arcs")) or any(lf.get("hinge") for lf in o["leaves"])


def _open(o: Dict[str, Any]) -> bool:
    """A drawn door that has no line of its own and could be one of a mark: it closes a doorway, and nothing says what
    it is."""
    return not (o["tags"] or o.get("text_marks") or o.get("removal") or o.get("elevator") or o.get("window") or o.get("either")
                or o.get("by_text") or o["width_in"] is not None or o.get("elsewhere")) \
        and bool(o.get("in_wall") if o.get("unread") else o["gaps"] or o["on_layer"])


def doors_outlines(tags: Sequence[Dict[str, Any]], at_door: Callable[[Dict[str, Any]], bool]) -> set:
    """The outlines ({"shape"}) that are NOT the doors', of the tags that read like a door's mark: the same letters in
    another outline are a wall type's or a keynote's. An outline is the doors' when its tags stand at doors, as those of
    the outline that does so best."""
    by: Dict[str, List[bool]] = defaultdict(list)
    for t in tags:
        if t.get("shape"):
            by[t["shape"]].append(bool(at_door(t)))
    if len(by) < 2:
        return set()
    share = {z: sum(v) / len(v) for z, v in by.items()}
    best = max(by, key=lambda z: (sum(by[z]) * share[z], share[z]))
    if share[best] < AT_DOORS:
        return set()
    return {z for z in by if z != best and share[z] < min(AT_DOORS + 0.2, share[best])}


#: a width with more text run on to it: another tag's
_RUN_ON = re.compile(r'\d["”]\s*[A-Z0-9(]|(?<![\d/])\d{3,}["”]')


def _s(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def door_of_mark(o: Dict[str, Any], mark: str, sizes: Optional[Dict[str, float]], ppi: Optional[float]) -> bool:
    """The door may be of the mark printed at it: it is not drawn another size than the schedule gives that mark."""
    w = (sizes or {}).get(mark)
    return not w or o.get("unread") or not o["gaps"] or not ppi or bool(dl.drawn_as(o, w))


def of_sheet(found: Optional[Sequence[Dict[str, Any]]], entries: Sequence[Dict[str, Any]], *, read: bool,
             ppi: Optional[float], not_doors: Sequence[str] = (), hold: Sequence[Sequence[float]] = (),
             sizes: Optional[Dict[str, float]] = None, less: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """{"read", "rows": [{"row", "tags", "proven", "drop", "why": [...]}], "items": [...]}: the rows that are not sure, how
    many of their entries are proven (`drop`: where the others stand), and the doubtful places no other line of the sheet
    names. `less`: what the sheet's own lines take from a row ({"row", "places", "count", "why"}). `not_doors`: the outlines the
    drawn doors say are another thing's (`doors_outlines`); `hold`: the door symbols with more ink than their doors have;
    `sizes`: {mark: the width its schedule gives it}."""
    found = list(found or [])
    boxes = {tuple(round(v, 1) for v in o["box"]): i for i, o in enumerate(found)}
    taken: Dict[int, List[int]] = defaultdict(list)
    door: List[Optional[int]] = [None] * len(entries)
    for k, e in enumerate(entries):
        i = _door_of(e, found, boxes)
        if i is not None:
            door[k] = i
            taken[i].append(k)
    for k, e in enumerate(entries):
        if door[k] is None and (i := _by_symbol(e, found, taken)) is not None:
            door[k] = i
            if i >= 0:
                taken[i].append(k)
    doubt: Dict[int, str] = {}                              # entry -> why it is not proven
    # ── one printed text is one tag: a second outline round it (a fixture's, a cabinet's) is no second tag ──
    in_ = lambda p, b: b[0] <= p[0] <= b[2] and b[1] <= p[1] <= b[3]       # noqa: E731
    for k, e in enumerate(entries):
        for m, f in enumerate(entries[:k]):
            if e["row"] == f["row"] and e["row"][0] == "mark" and e["box"] and f["box"] and m not in doubt \
                    and in_(e["at"], f["box"]) and in_(f["at"], e["box"]):
                # (the outline that is as large as the text needs is the tag's)
                last = max((k, m), key=lambda j: (entries[j]["box"][2] - entries[j]["box"][0]) * (entries[j]["box"][3] - entries[j]["box"][1]))
                doubt[last] = "twice"
                if door[last] is not None and door[last] >= 0:
                    taken[door[last]] = [j for j in taken[door[last]] if j != last]
                    if not taken[door[last]]:
                        del taken[door[last]]               # (its door is a door with no tag again)
                break
    for k, e in enumerate(entries):                         # (read twice from one print: lib.plan_mark_account.one_place_each)
        if e.get("again") and k not in doubt:
            doubt[k] = "again"
            if door[k] is not None and door[k] >= 0:
                taken[door[k]] = [j for j in taken[door[k]] if j != k]
                if not taken[door[k]]:
                    del taken[door[k]]
    held: Dict[Tuple[Any, ...], List[str]] = defaultdict(list)      # row -> why it is a minimum all the same
    items: List[Dict[str, Any]] = []

    def name(places: Sequence[Sequence[float]], subject: str, detail: str) -> None:
        items.append({"subject": subject, "class": "two_entries", "kind_of": "door", "count": len(places), "counted": False,
                      "mark": None, "places": [[round(v, 1) for v in p] for p in places], "detail": detail})

    # ── what a line of the sheet has said already: the second mark of one door, a mark at a door to be removed ──
    told: Dict[Tuple[Any, ...], List[str]] = defaultdict(list)
    also: Dict[Tuple[Any, ...], int] = defaultdict(int)     # of a row, with no place of its own among the entries
    for x in less:
        row = next((r for r in x["rows"] if any(e["row"] == r for e in entries)), None)
        if row is None:
            continue
        ks = [k for k, e in enumerate(entries) if e["row"] == row and k not in doubt and x["count"] and any(
            math.dist(e["at"], p[:2]) <= 1.0 or len(p) == 4 and (door[k] or 0) >= 0 and door[k] is not None
            and math.dist(found[door[k]]["box"][:2], p[:2]) <= 1.0 for p in x["places"])][:x["count"]]
        doubt.update(dict.fromkeys(ks, "said"))
        for k in ks:                                        # (it holds no door against another tag)
            if door[k] is not None and door[k] >= 0 and len(taken[door[k]]) > 1:
                taken[door[k]].remove(k)
        also[row] += x["count"] - len(ks)
        told[row].append(x["why"])
    # ── a door of the floor drawn a second time, in an enlarged plan or a part plan on the same sheet ──
    views: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e.get("view") and k not in doubt:
            doubt[k] = "view"
            views[(e["words"], e["view"])].append(k)
    for (words, title), ks in sorted(views.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this one stands', 'these stand')} in the plan titled {title}, which draws a part of the floor "
             f"again, so {_s(n, 'it is', 'they are')} not counted a second time. Check that the floor plan shows {_s(n, 'it', 'them')} too")
    # ── a door off every plan of a sheet that has a plan for each floor: each floor reads it ──
    off_: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e.get("off") and k not in doubt:
            doubt[k] = "off"
            off_[e["words"]].append(k)
    for words, ks in sorted(off_.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this one stands', 'these stand')} outside the plans of this sheet's floors, and which floor "
             f"{_s(n, 'it is', 'they are')} on is not shown, so {_s(n, 'it is', 'they are')} in no sure number")
    # ── a mark at the end of a leader that runs to a wall: the wall's type, in the letters of the doors ──
    walls_: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e.get("walled") and k not in doubt:
            doubt[k] = "walled"
            walls_[e["words"]].append(k)
            if door[k] is not None and door[k] >= 0:        # (it holds no door against its own tag)
                taken[door[k]].remove(k)
                if not taken[door[k]]:
                    del taken[door[k]]
    for words, ks in sorted(walls_.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this mark is', 'these marks are')} drawn as the wall types of this sheet are, with a line to a wall, so "
             f"{_s(n, 'it is', 'they are')} not in the count of the doors")
    # ── a mark on the layer of the windows' tags, where its others are on the doors' ──
    panes: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e.get("window") and k not in doubt:
            doubt[k] = "window"
            panes[e["words"]].append(k)
            if door[k] is not None and door[k] >= 0:        # (it holds no door against its own tag)
                taken[door[k]].remove(k)
                if not taken[door[k]]:
                    del taken[door[k]]
    for words, ks in sorted(panes.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this mark stands', 'these marks stand')} on the layer of the window tags, so "
             f"{_s(n, 'it is', 'they are')} not in the count of the doors")
    # ── a mark with a line of its own that ends in a wall: a wall's type, or a tag whose door is not shown ──
    freed: set = set()                                      # the doors such a mark was given, each named with the mark
    lines_: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e.get("to_wall") and k not in doubt:
            doubt[k] = "to a wall"
            lines_[e["words"]].append(k)
            if door[k] is not None and door[k] >= 0:        # (it holds no door against its own tag)
                taken[door[k]].remove(k)
                if not taken[door[k]]:
                    del taken[door[k]]
                    freed.add(door[k])
    for words, ks in sorted(lines_.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): the line drawn from {_s(n, 'this mark ends', 'each of these marks ends')} in a wall, so whether "
             f"{_s(n, 'it is a door tag or a wall type', 'they are door tags or wall types')} is not shown and "
             f"{_s(n, 'it is', 'they are')} in no sure number")
    # ── ONE MARK, ONE DOOR: a mark is tied to the door it stands nearest to, or that its own line runs to. Where that door has another
    # tag, the next door in reach is not this mark's for that alone ──
    astray: Dict[str, List[int]] = defaultdict(list)
    # (marks that were given one another's doors in a ring, each with a door that it alone stands nearest to: each has its own)
    near_ = {k: min((dl._reach(o, e["at"], ppi), i) for i, o in enumerate(found) if not o.get("removal") or i == door[k])[1]
             for k, e in enumerate(entries if ppi else ()) if e["row"][0] == "mark" and k not in doubt and door[k] is not None and door[k] >= 0}
    alone = {k for k, i in near_.items() if list(near_.values()).count(i) == 1}
    for k in sorted(alone):
        ring = [k]
        while near_[ring[-1]] != door[k] and len(ring) <= len(alone):
            its = taken.get(near_[ring[-1]], ())
            if len(its) != 1 or its[0] not in alone or its[0] in ring:
                break
            ring.append(its[0])
        if len(ring) > 1 and near_[ring[-1]] == door[k]:
            for m in ring:
                door[m], taken[near_[m]] = near_[m], [m]
    for k, e in enumerate(entries if ppi else ()):
        if e["row"][0] != "mark" or k in doubt or door[k] is None or door[k] < 0 or e["symbol"] and _touch(found[door[k]]["box"], e["symbol"], 1.0):
            continue
        # (one half of a door whose tag stands in the doorway is no door for a mark that stands outside)
        halves = _other_half(found, taken, door[k], ppi)
        half = any(dl._seg_dist(entries[m]["at"], *v) <= IN_DOORWAY_IN * ppi < dl._seg_dist(e["at"], *v) for m, v in halves)
        led = set() if half else e.get("led") or ()
        if door[k] in led:
            continue
        d, i = min(((0.0 if i in led else dl._reach(o, e["at"], ppi), i) for i, o in enumerate(found) if not (half and i == door[k])
                    and (not o.get("removal") or i == door[k])), default=(0.0, door[k]))
        far = dl._reach(found[door[k]], e["at"], ppi)
        if i == door[k] or not half and far - d <= NEARER_IN * ppi:
            continue
        marks_ = [m["at"] for m in entries if m["row"][0] == "mark"]
        if not half and i in taken and stands_like_the_others(found, e["at"], far, marks_, ppi) \
                and not stands_like_the_others(found, e["at"], d, marks_, ppi):
            continue                                        # (it is set off its own door as the others are off theirs)
        if not half and i in taken and not halves:
            # (each of the two has a door, whichever is whose: the tag at the nearer one stands as well at this mark's)
            other = min(dl._reach(found[door[k]], entries[m]["at"], ppi) for m in taken[i])
            if other < far and (other <= FAR_DOOR_IN * ppi or dl._at_door(found[i], e["at"], ppi) > IN_DOORWAY_IN * ppi) \
                    or far <= FAR_DOOR_IN * ppi and dl._at_door(found[i], e["at"], ppi) > IN_DOORWAY_IN * ppi:
                continue
        taken[door[k]].remove(k)
        if not taken[door[k]]:
            del taken[door[k]]
            freed.add(door[k])
        if i not in taken and d <= FAR_DOOR_IN * ppi:       # (what held it is no door's tag: the door is this mark's)
            door[k] = i
            taken[i].append(k)
            continue
        doubt[k] = "astray"
        astray[e["words"]].append(k)
        for m in taken.get(i, ()):                          # (and which of the two marks at that door it has is not shown)
            if entries[m]["row"] != e["row"] and m not in doubt and dl._at_door(found[i], e["at"], ppi) <= IN_DOORWAY_IN * ppi:
                doubt[m] = "shared"
                name([entries[m]["at"]], entries[m]["words"],
                     f"{entries[m]['words']} (1): the mark {e['words']} stands at the same door, so which of the two the door has is not "
                     f"shown and it is in no sure number")
    for words, ks in sorted(astray.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): the door nearest to {_s(n, 'this mark has', 'each of these marks has')} another tag, so which door "
             f"{_s(n, 'it names', 'they name')} is not shown and {_s(n, 'it is', 'they are')} in no sure number")
    freed -= set(taken)
    # ── two entries at one drawn door ──
    twice: Dict[Tuple[Any, ...], List[int]] = defaultdict(list)
    mixed: Dict[Tuple[str, ...], List[int]] = defaultdict(list)
    for i, ks in sorted(taken.items()):
        rows = {entries[k]["row"] for k in ks}
        if len(ks) < 2:
            continue
        if len(rows) == 1:
            for k in ks[1:]:
                doubt[k] = "twice"
                twice[entries[k]["row"]].append(k)
        else:
            mixed[tuple(sorted({entries[k]["words"] for k in ks}))].append(i)
            for k in ks:
                doubt[k] = "shared"
    for words, doors_ in sorted(mixed.items()):
        n = len(doors_)
        name([found[i]["box"] for i in doors_], " and ".join(words),
             f"{_s(n, '1 door is', f'{n} doors are')} marked both {' and '.join(words)}: which of them "
             f"{_s(n, 'it is', 'each is')} is not shown, so {_s(n, 'it is', 'they are')} in no sure number")
    for row, ks in sorted(twice.items(), key=lambda kv: str(kv[0])):
        n = len(ks)
        name([entries[k]["at"] for k in ks], entries[ks[0]]["words"],
             f"{entries[ks[0]]['words']} ({n}): {_s(n, 'this mark is', 'these marks are')} the second at one door. "
             f"{_s(n, 'The door is', 'Each door is')} counted once.")
    _other_kinds(found, entries, door, doubt, ppi, name, hold)
    # ── a mark at a door of another kind and size than its row says ──
    odd: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        w = (sizes or {}).get(e["row"][1]) if e["row"][0] == "mark" else None
        if w and ppi and k not in doubt and door[k] is not None and door[k] >= 0 and dl.other_size(found[door[k]], w, ppi):
            doubt[k] = "kind"
            odd[e["words"]].append(k)
    for words, ks in sorted(odd.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f'{words} ({n}): the door at {_s(n, "this tag", "each of these tags")} is a folding door, a pocket door or a pair '
             f'of two widths, and the schedule gives {words} as {sizes[words]:g}" wide, so {_s(n, "it is", "they are")} in no sure number')
    # ── a mark whose door is drawn far from the size its schedule gives, and whose other doors are not drawn so ──
    # (the mark was read and counts; the door beside it may be another door, with the mark's own not read)
    for row in {e["row"] for e in entries if e["row"][0] == "mark" and (sizes or {}).get(e["row"][1])} if read and ppi else ():
        w = sizes[row[1]]
        at = [door[k] for k, e in enumerate(entries) if e["row"] == row and k not in doubt and door[k] is not None and door[k] >= 0
              and found[door[k]].get("kind") is None and not found[door[k]].get("unread") and not found[door[k]]["sliding"]]
        far = [i for i in at if found[i]["gaps"] and min(abs(v - w) for g in (found[i]["drawn_in"], *found[i]["gaps"])
                                                       for v in (g, found[i]["n"] * g)) > dl.OTHER_SIZE_IN]
        same = max((sum(abs(found[i]["drawn_in"] - found[j]["drawn_in"]) <= dl.AGREE_IN for j in far) for i in far), default=0)
        if far and same < 2:                                # (two drawn alike are doors of the mark in another width: named)
            held[row] += ["far"] * len(far)
    # ── a mark of single doors at a pair of that leaf, and what is left of a mark that mostly stands at no door ──
    away: Dict[str, List[int]] = defaultdict(list)
    for row in {e["row"] for e in entries if e["row"][0] == "mark" and (sizes or {}).get(e["row"][1])} if read else ():
        w = sizes[row[1]]
        its = [k for k, e in enumerate(entries) if e["row"] == row and k not in doubt]
        at = [k for k in its if door[k] is not None and door[k] >= 0 and found[door[k]].get("kind") is None
              and not found[door[k]].get("unread") and not found[door[k]]["sliding"] and found[door[k]]["gaps"]]
        size = {k: min(abs(g - w) for g in found[door[k]]["gaps"]) for k in at}
        single = [k for k in at if found[door[k]]["n"] == 1 and size[k] <= dl.WIDTH_TOL_IN]
        for k in at:
            if found[door[k]]["n"] == 2 and size[k] <= dl.WIDTH_TOL_IN and len(single) >= 2 * sum(found[door[m]]["n"] == 2 for m in at) \
                    or 2 * sum(door[m] is None for m in its) > len(its) and size[k] >= 1.5 and found[door[k]]["n"] == 1:
                doubt[k] = "kind"
                away[entries[k]["words"]].append(k)
    for words, ks in sorted(away.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f'{words} ({n}): the door at {_s(n, "this tag", "each of these tags")} is not drawn like the door the schedule gives '
             f'{words}, so {_s(n, "it is", "they are")} in no sure number')
    # ── a leaf with no swing, and no doorway of its size at it: it may be the wide leaf of a pair ──
    bare: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        o = found[door[k]] if door[k] is not None and door[k] >= 0 else None
        if e["row"][:2] == ("untagged", 1) and k not in doubt and o and not o["gaps"] and not _swings(o):
            doubt[k] = "bare"
            bare[e["words"]].append(k)
    for words, ks in sorted(bare.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this door has', 'these doors have')} no swing drawn, and no doorway of this width was found "
             f"at {_s(n, 'it', 'them')}, so {_s(n, 'it is', 'they are')} in no sure number")
    # ── a leaf with another of another width at the other end of one doorway ──
    mates: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e["row"][0] in ("untagged", "width") and e["row"][1] == 1 and k not in doubt and door[k] is not None \
                and door[k] >= 0 and found[door[k]].get("mate"):
            doubt[k] = "mate"
            mates[e["words"]].append(k)
    for words, ks in sorted(mates.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): a leaf of another width is drawn in the same doorway, so {_s(n, 'this door', 'each of these doors')} "
             f"may be a pair of two widths and {_s(n, 'it is', 'they are')} in no sure number")
    # ── a mark between a plain door counted by its width and a door of another kind: which of them it names is not shown ──
    swap: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries if ppi else ()):
        if e["row"][0] != "untagged" or k in doubt or door[k] is None or door[k] < 0:
            continue
        for m, t in enumerate(entries):
            if t["row"][0] != "mark" or door[m] == door[k]:
                continue
            mine = found[door[k]]
            # (a width printed inside a mark's own outline is that mark's size, and the mark is counted already)
            if t["box"] and mine.get("prints_at") and all(in_(p, t["box"]) for p in mine["prints_at"]):
                doubt[k] = "swap"
                swap[e["words"]].append(k)
                break
            if door[m] is None or door[m] < 0:
                continue
            own = found[door[m]]
            # (the mark's own symbol is drawn round this door)
            if t["symbol"] and _covers(t["symbol"], mine["box"], 3.0) and not _covers(t["symbol"], own["box"], 3.0) or (own["kind"], own["n"]) != (mine["kind"], mine["n"]) \
                    and dl._reach(mine, t["at"], ppi) <= min(dl.TAG_REACH_IN * ppi, dl._reach(own, t["at"], ppi) + 6.0 * ppi):
                doubt[k] = "swap"
                swap[e["words"]].append(k)
                break
    for words, ks in sorted(swap.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): a mark stands between {_s(n, 'this door', 'each of these doors')} and another door, and "
             f"which of the two it names is not shown, so {_s(n, 'it is', 'they are')} in no sure number")
    # ── a pair whose leaves stand apart when they are shut, by more than a frame: a post may stand there, and two doors ──
    apart: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries if ppi else ()):
        o = found[door[k]] if door[k] is not None and door[k] >= 0 else None
        if e["row"][:2] in (("untagged", 2), ("width", 2)) and k not in doubt and o and o["n"] == 2 and not o.get("unread") \
                and o.get("hinges") and (math.dist(*o["hinges"]) - sum(lf["len"] for lf in o["leaves"])) / ppi > dl.PAIR_APART_IN:
            doubt[k] = "half"
            apart[e["words"]].append(k)
            held[(e["row"][0], 1, e["row"][2])].append("half")
    for words, ks in sorted(apart.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this door is', 'these doors are')} drawn with two leaves that stand apart when they are shut, so "
             f"the two may be two doors and they are in no sure number")
    # ── a pair with a line across its doorway between the leaves, and a mark over each: one door of two leaves, or two at a mullion ──
    lined: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries if ppi else ()):
        o = found[door[k]] if door[k] is not None and door[k] >= 0 else None
        if o and o.get("line") and o["n"] == 2 and k not in doubt and e["row"][0] in ("untagged", "width", "mark"):
            at = [(t["x"], t["y"]) for t in o["tags"]] or list(o.get("prints_at") or ())
            if dl.over_each_leaf(o, at, ppi)[0] < 2:
                continue
            if e["row"][0] == "mark":                       # (one door at the least has it)
                held[e["row"]].append("half")
                continue
            doubt[k] = "half"
            lined[e["words"]].append(k)
            held[(e["row"][0], 3 - e["row"][1], e["row"][2])].append("half")
    for words, ks in sorted(lined.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this door is', 'these doors are')} drawn with a line between the two leaves and a mark over each, so "
             f"the two may be two doors and they are in no sure number")
    # ── a door counted by its width with a mark beside it that no door was read at: it may be that mark's door ──
    lone: Dict[str, List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        if e["row"][0] == "untagged" and k not in doubt and door[k] is not None and door[k] >= 0 and found[door[k]].get("beside_mark"):
            doubt[k] = "swap"
            lone[e["words"]].append(k)
    for words, ks in sorted(lone.items()):
        n = len(ks)
        marks = ", ".join(sorted({str(found[door[k]]["beside_mark"]) for k in ks}))
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): a mark that no door was read at ({marks}) stands beside {_s(n, 'this door', 'each of these doors')}, so "
             f"{_s(n, 'it may be the door of that mark and is', 'they may be the doors of those marks and are')} in no sure number")
    # ── two leaves of one doorway read as two doors, with nothing but a line between them ──
    split: Dict[str, List[int]] = defaultdict(list)
    halves = [i for i, o in enumerate(found) if o.get("half")]
    for k, e in enumerate(entries):
        if e["row"][:2] in (("untagged", 1), ("width", 1)) and k not in doubt and door[k] in halves:
            doubt[k] = "half"
            split[e["words"]].append(k)
    for row in {e["row"] for e in entries if e["row"][:2] in (("untagged", 2), ("width", 2))}:
        n = sum(abs(o["drawn_in"] - row[2]) <= dl.AGREE_IN for i, o in enumerate(found) if i in halves or o.get("facing"))
        held[row] += ["half"] * (n // 2)
    for words, ks in sorted(split.items()):
        n = len(ks)
        name([found[door[k]]["box"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this door stands', 'these doors stand')} in one doorway with another as wide, so the two may "
             f"be a pair and {_s(n, 'it is', 'they are')} in no sure number")
    # ── doors drawn alike with two widths printed at them: one of the widths is another door's ──
    alike: Dict[Tuple[float, float], List[int]] = defaultdict(list)
    for k, e in enumerate(entries):
        o = found[door[k]] if door[k] is not None and door[k] >= 0 else None
        if e["row"][:2] == ("untagged", 1) and k not in doubt and o and o["gaps"]:
            alike[(round(4 * o["drawn_in"]) / 4, round(4 * max(o["gaps"])) / 4)].append(k)
    for ks in alike.values():
        by = Counter(entries[k]["row"] for k in ks)
        if len(by) < 2:
            continue
        most = max(by.values())
        lead = [r for r in by if by[r] == most]
        few = [k for k in ks if len(lead) > 1 or entries[k]["row"] != lead[0]]
        for row in lead[:1] if len(lead) == 1 else ():
            held[row] += ["alike"] * len(few)
        for words in sorted({entries[k]["words"] for k in few}):
            its = [k for k in few if entries[k]["words"] == words]
            doubt.update(dict.fromkeys(its, "alike"))
            n = len(its)
            name([found[door[k]]["box"] for k in its], words,
                 f"{words} ({n}): {_s(n, 'this door is', 'these doors are')} drawn the same as doors of another printed width, so "
                 f"the width may be another door's and {_s(n, 'it is', 'they are')} in no sure number")
    # ── a sheet draws all its doors one way: one whose printed width stands off its leaf by more than theirs has another's ──
    # (by its leaf and by its doorway: a leaf alone is drawn a little short or long on many plans)
    off = {k: (round(e["row"][2] - found[door[k]]["drawn_in"], 1), round(e["row"][2] - max(found[door[k]]["gaps"]), 1)) for k, e in enumerate(entries)
           if e["row"][:2] == ("untagged", 1) and k not in doubt and door[k] is not None and door[k] >= 0
           and found[door[k]]["gaps"] and not found[door[k]].get("unread")}
    if len(off) >= 5:
        usual, _n = Counter(off.values()).most_common(1)[0]
        strays = [k for k, v in off.items() if min(abs(v[0] - usual[0]), abs(v[1] - usual[1])) >= 1.5]
        if sum(max(abs(v[0] - usual[0]), abs(v[1] - usual[1])) < 0.5 for v in off.values()) >= max(5, 4 * len(strays)) and strays:
            for words in sorted({entries[k]["words"] for k in strays}):
                its = [k for k in strays if entries[k]["words"] == words]
                doubt.update(dict.fromkeys(its, "stray"))
                n = len(its)
                name([found[door[k]]["box"] for k in its], words,
                     f"{words} ({n}): the width printed at {_s(n, 'this door', 'these doors')} is not the width drawn, as it is at the "
                     f"sheet's other doors, so it may be another door's and {_s(n, 'it is', 'they are')} in no sure number")
    # ── a mark left with no door beside a door that has another mark, and the door is of its size and not of the other's ──
    for k, e in enumerate(entries if read and ppi and sizes else ()):
        mine = sizes.get(e["row"][1]) if e["row"][0] == "mark" and door[k] is None else None
        for i, ks in taken.items() if mine else ():
            o, m = found[i], ks[0]
            its = sizes.get(entries[m]["row"][1]) if len(ks) == 1 and entries[m]["row"][0] == "mark" else None
            if its and entries[m]["row"] != e["row"] and m not in doubt and o.get("kind") is None and not o["sliding"] and o["gaps"] \
                    and dl._reach(o, e["at"], ppi) <= dl.TAG_REACH_IN * ppi and min(abs(g - mine) for g in o["gaps"]) <= 0.5 \
                    and min(abs(g - its) for g in o["gaps"]) >= 1.5:
                doubt[m] = "shared"
                both = sorted({e["words"], entries[m]["words"]})
                name([o["box"]], " and ".join(both),
                     f"1 door is marked both {' and '.join(both)}: which of them it is is not shown, so it is in no sure number")
                break
    loose: List[int] = []
    if read:
        _outlines(entries, [k for k, e in enumerate(entries) if door[k] is None and e["look"] in set(not_doors)], doubt, name,
                  "a wall's or a note's")
        for k, e in enumerate(entries):
            if door[k] is None and k not in doubt and e.get("also"):
                held[e["row"]].append("also")               # (a read tag counts: it is the width's number that gives way)
            elif door[k] is None and k not in doubt:
                doubt[k] = "no door"
        def another(o: Dict[str, Any], row: Tuple[Any, ...]) -> bool:
            """The door is drawn as none of the mark's own doors are (three or more of them): another number of leaves, or a
            leaf of quite another length. Or its doorway is far from the size the schedule gives the mark."""
            if o.get("unread") or o.get("kind") or o["sliding"]:
                return False
            own = [found[door[k]] for k, e in enumerate(entries) if e["row"] == row and k not in doubt and door[k] is not None
                   and door[k] >= 0 and found[door[k]]["gaps"] and not found[door[k]].get("unread")]
            w = (sizes or {}).get(row[1])
            return len(own) >= 3 and all((p["n"] != o["n"] and bool(o["gaps"]) or abs(p["drawn_in"] - o["drawn_in"]) > dl.OTHER_SIZE_IN)
                                         and not p.get("kind") and not p["sliding"] for p in own) \
                or bool(w and o["gaps"]) and min(abs(v - w) for g in (o["drawn_in"], *o["gaps"]) for v in (g, o["n"] * g)) > dl.OTHER_SIZE_IN
        # ── a drawn door beside a tag, that nothing explains ──
        for i, o in enumerate(found):
            if i in taken or not _open(o):
                continue
            near = [(dl._reach(o, e["at"], ppi), k) for k, e in enumerate(entries) if e["row"][0] in ("mark", "width")]
            near = [x for x in near if x[0] <= dl.TAG_REACH_IN * ppi]
            for row in {entries[k]["row"] for _d, k in near if entries[k]["row"][0] == "mark"}:
                if not another(o, row):
                    held[row].append("beside")
        for o in found:                                     # (named with "may be the door the tag X names")
            if not o["tags"] and (row := ("mark", o.get("may_be"))) in {e["row"] for e in entries} and "beside" not in held[row]:
                held[row].append("beside")
        # ── a door left out that may be one of a width that is counted ──
        wide = {e["row"] for e in entries if e["row"][0] in ("untagged", "width")}
        swung = any(_swings(o) for o in found)
        for i, ks in taken.items():                         # a mark's door with a width printed that is not the mark's own
            o, w = found[i], next((sizes[entries[k]["row"][1]] for k in ks if entries[k]["row"][0] == "mark"
                                   and (sizes or {}).get(entries[k]["row"][1])), None)
            row = ("untagged", o["n"], o["width_in"])
            # (a mark that is settled and in the count holds no other row: the door is in that mark's number)
            if w and row in wide and row[2] is not None and o.get("kind") is None and (
                    any(doubt.get(k) == "kind" for k in ks) or any(psm.is_numeric(str(entries[k]["row"][1])) for k in ks)
                    and min(abs(w - row[2]), abs(w - row[1] * row[2])) > dl.WIDTH_TOL_IN):
                held[row].append("marked")
        for i, o in enumerate(found):
            if i in taken or o.get("removal") or o["sliding"] or o.get("window") and not o.get("prints") or o.get("elevator"):
                continue
            if o["width_in"] is not None and o.get("kind") is None and ("untagged", o["n"], o["width_in"]) in wide:
                held[("untagged", o["n"], o["width_in"])].append("marked" if o["tags"] else "named")
                loose += [i] if o["tags"] else []
            elif o.get("kind") in ("two ways", "same") and o["width_in"] is None:
                for row in wide:
                    if row[:2] == ("untagged", 2) and abs(row[2] - o["drawn_in"]) <= dl.WIDTH_TOL_IN:
                        held[row].append("named")
            elif o.get("kind") == "pocket" and not swung and not o.get("by_text"):
                for row in wide:
                    if row[1] == 1 and abs(row[2] - o["drawn_in"]) <= dl.WIDTH_TOL_IN:
                        held[row].append("pocket")
    else:
        _unread_doubts(found, entries, door, doubt, ppi, name, set(not_doors))
        broad: Dict[str, List[int]] = defaultdict(list)     # drawn as wide as two leaves of the width at it
        for k, e in enumerate(entries):
            o = found[door[k]] if door[k] is not None and door[k] >= 0 else None
            if e["row"][:2] == ("width", 1) and k not in doubt and o and o.get("unread") and o.get("drawn_in") \
                    and not _swings(o) and o["drawn_in"] >= 1.5 * e["row"][2]:
                doubt[k] = "kind"
                broad[e["words"]].append(k)
        for words, ks in sorted(broad.items()):
            n = len(ks)
            name([entries[k]["at"] for k in ks], words,
                 f"{words} ({n}): the door at {_s(n, 'this tag', 'each of these tags')} is drawn wider than a single door of this "
                 f"width, so {_s(n, 'it is', 'they are')} in no sure number")
        for k, e in enumerate(entries):                     # (the count of the tags stands; what kind of doors they are does not)
            if e["row"][0] == "width" and k not in doubt and door[k] is not None and door[k] >= 0 \
                    and found[door[k]].get("unread") and not _swings(found[door[k]]):       # (a swing of that width is a single door's)
                held[e["row"]].append("form")
    # ── a door that has the mark printed at it and is in no number: its text was not read as a tag ──
    # (the tags that were read of it are then no more than some of its doors; where none of them stands at a door, they are
    # the same letters of another thing, a wall type's or a wheelchair circle's)
    unread_at: Dict[Tuple[Any, ...], List[List[float]]] = defaultdict(list)
    marks_ = {e["row"][1]: e["row"] for e in entries if e["row"][0] == "mark"}
    own = {entries[k]["row"] for i, ks in taken.items() for k in ks if k not in doubt}
    absent: Counter = Counter()                             # (of the marks that are in no number of this sheet)
    for i, o in enumerate(found):
        for mark in ([o["tags"][0]["text"]] if o["tags"] else o.get("text_marks") or ()) if i not in taken and i not in freed and not o.get("removal") else ():
            row = marks_.get(mark)
            if row is not None and (o.get("mark_on_it") or door_of_mark(o, row[1], sizes, ppi)):
                held[row].append("unread tag")
                unread_at[row].append(list(o["box"]))
                loose += [i]
            elif row is None and not o["tags"] and (o.get("mark_on_it") or door_of_mark(o, mark, sizes, ppi)):
                absent[mark] += 1
        # (no word in it can be read: it may be any of the sheet's own that it is not drawn unlike)
        if o.get("tag_frame") and i not in taken:
            for row in {e["row"] for e in entries}:
                if row[0] == "mark" and door_of_mark(o, row[1], sizes, ppi) or row[0] == "width" and row[1] == o["n"] and dl.drawn_as(o, row[2]):
                    held[row].append("frame")
    for row, why in list(held.items()):
        ks = [k for k, e in enumerate(entries) if e["row"] == row and door[k] is None and k not in doubt]
        if "unread tag" in why and row not in own and ks:
            _outlines(entries, ks, doubt, name, "another thing's")
    # ── a tag that is no listed mark, with listed marks in it or at it: two tags read as one, and the door may be of each ──
    within: Counter = Counter()
    for i, o in enumerate(found):
        for mark in o.get("marks_at") or () if i not in taken else ():
            if mark in marks_:
                held[marks_[mark]].append("within")
            else:
                within[mark] += 1
    # ── a listed number run together with another ──
    rows_ = {e["row"][1]: e["row"] for e in entries if e["row"][0] == "mark" and str(e["row"][1]).isdigit()}
    for i, o in enumerate(found if read else ()):
        text = str(o["tags"][0]["text"]) if o["tags"] and i not in taken else ""
        for mark, row in rows_.items():
            if text.isdigit() and len(text) > len(mark) and (text.endswith(mark) or text.startswith(mark)) and (
                    len(mark) >= 2 or (w := (sizes or {}).get(mark)) and dl.drawn_as(o, w)):
                held[row].append("joined")
    for i, o in enumerate(found if read else ()):           # two width tags read as one text
        text = str(o["tags"][0]["text"]) if o["tags"] and i not in taken else ""
        for v in set(re.findall(r'\d{2}(?=["”])', text)) if _RUN_ON.search(text) else ():
            if ("width", o["n"], float(v)) in {e["row"] for e in entries}:
                held[("width", o["n"], float(v))].append("joined")
    # ── a door left out because it is not of its mark's size, and is of another's that is counted ──
    listed = {e["row"][1]: e["row"] for e in entries if e["row"][0] == "mark" and (sizes or {}).get(e["row"][1])}
    for i, o in enumerate(found if read else ()):
        its = (sizes or {}).get(o["tags"][0]["text"]) if o["tags"] and i not in taken else None
        if its and o.get("kind") is None and not o.get("unread") and not o["sliding"] and not o.get("removal") and o["gaps"] \
                and not dl.drawn_as(o, its):
            off_by = {m: min(abs(g - sizes[m]) for g in o["gaps"]) for m in listed if dl.drawn_as(o, sizes[m])}
            for m in (m for m in off_by if off_by[m] == min(off_by.values())):
                held[listed[m]].append("sized")
    for i, o in enumerate(found if read else ()):           # a second width tag at a door that is counted by neither
        for t in o["tags"][1:] if i not in taken else ():
            if ("width", 1, v := dl.tag_width(t)) in {e["row"] for e in entries}:
                held[("width", 1, v)].append("second")
    rows = []
    counted = Counter(e["row"] for e in entries)
    for row in sorted(counted, key=str):
        bad = Counter(doubt[k] for k, e in enumerate(entries) if e["row"] == row and k in doubt)
        if not bad and not held.get(row) and not told.get(row):
            continue
        why = list(dict.fromkeys(told.get(row) or [])) + [_why(kind, n) for kind, n in sorted(bad.items()) if kind != "said"] + [
            _why(kind, n) for kind, n in sorted(Counter(held.get(row) or []).items())]
        rows.append({"row": list(row), "tags": counted[row], "proven": max(0, counted[row] - sum(bad.values()) - also[row]),
                     "drop": [[round(v, 1) for v in e["at"]] for k, e in enumerate(entries) if e["row"] == row and k in doubt],
                     "why": why, **({"unread_at": [[round(v, 1) for v in b] for b in unread_at[row]]} if unread_at.get(row) else {})})
    rows += [{"row": ["mark", mark], "tags": 0, "proven": 0, "drop": [], "doubt": True, "why": [_why("unread tag", n)]}
             for mark, n in sorted(absent.items())]
    rows += [{"row": ["mark", mark], "tags": 0, "proven": 0, "drop": [], "doubt": True, "why": [_why("within", n)]}
             for mark, n in sorted(within.items())]
    return {"read": bool(read), "rows": rows, "items": items, "doors": sorted({*taken, *freed}), "loose": loose}


def answered(records: Sequence[Dict[str, Any]], *, page_id: Any, sheet: str, track: str, mark: str,
             places: Sequence[Sequence[float]]) -> List[Dict[str, Any]]:
    """The records once a person said at each of `places` (points) that the mark printed there is a door's tag: the doors
    those marks stand at are counted now. The line that left them out goes, and so does the reason in the ledger. A door
    that no answer stands at stays as it was said."""
    def met(boxes: Sequence[Sequence[float]]) -> bool:
        left = [tuple(p[:2]) for p in places]
        for b in boxes:
            b = [*b, *b][:4]
            far = lambda p: math.hypot(max(b[0] - p[0], 0.0, p[0] - b[2]), max(b[1] - p[1], 0.0, p[1] - b[3]))   # noqa: E731
            near = min(left, key=far, default=None)
            if near is None or far(near) > max(b[2] - b[0], b[3] - b[1], SAME_TAG_PT):
                return False
            left.remove(near)
        return bool(boxes)
    out: List[Dict[str, Any]] = []
    symbols: List[Any] = []                                 # (the drawn symbols the dropped lines spoke for)
    for x in records:
        if x.get("record_type") != "set_health" or str(x.get("track") or "filed") != track:
            out.append(x)
            continue
        if str(x.get("sheet")) == sheet and str(x.get("subject")) == mark and not x.get("counted") and not x.get("in_the_count") \
                and x.get("class") in ("other_kind", "tag_unread_door", "tag_no_door", "number") and met(x.get("places") or []):
            symbols += x.get("symbols") or []
            continue
        if x.get("ledger"):
            leds = []
            for led in x["ledger"]:
                if str(led.get("page_id")) == str(page_id) and str(led.get("sheet") or "") == sheet:
                    rows = []
                    for r in led.get("rows") or []:
                        if r["row"] == ["mark", mark] and (r.get("doubt") or met(r.get("unread_at") or [])):
                            r = dict(r, why=[w for w in r["why"] if not re.search(r"not read as a tag$|is not settled$|are not settled$", w)])
                            if not r["why"] and r["proven"] == r["tags"]:
                                continue
                        rows.append(r)
                    led = dict(led, rows=rows)
                leds.append(led)
            x = dict(x, ledger=leds)
        out.append(x)
    for i, x in enumerate(out if symbols else ()):
        if x.get("ledger") and str(x.get("track") or "filed") == track:
            out[i] = dict(x, symbols=[*(x.get("symbols") or []), *symbols])
            break
    return out


def words_of(text: str, marks: Sequence[str]) -> List[str]:
    """The listed marks among the words of a tag that is no listed mark itself: "1/A3/4/A3" holds 1 and 4."""
    return [] if text in marks else [m for m in dict.fromkeys(re.split(r"[\s/,;|&+()\[\]]+", text)) if m and m in marks]


def unsettled(ledger: Dict[str, Any], items: Sequence[Dict[str, Any]], is_mark: Callable[[str], bool], marks: Sequence[str] = ()) -> None:
    """A MARK THAT A LINE OF THE SHEET LEAVES IN DOUBT IS SURE NOWHERE: the ledger gets a row (`doubt`) that takes nothing
    away and makes every number of that mark a minimum, on this sheet and for the building. Two tags that touch are read as one:
    a door at such a text may be of every listed mark (`marks`) among its words."""
    rows = {r["row"][1]: r for r in ledger["rows"] if r["row"][0] == "mark"}
    open_: Dict[str, int] = defaultdict(int)
    for it in items:
        mark = str(it.get("subject") or "")
        if it.get("counted") or it.get("in_the_count") or it.get("less") or it.get("unlisted") or not it.get("count") or not is_mark(mark) \
                or it.get("class") not in ("number", "tag_no_door", "tag_unread_door", "other_kind"):
            continue
        row = rows.get(mark)
        if row is not None and (it["class"] == "other_kind" or row.get("doubt")):
            continue                                        # (its reasons are the row's own)
        gone = (row or {}).get("drop") or []
        open_[mark] += sum(not any(math.dist(p[:2], g[:2]) <= 2.0 for g in gone) for p in it.get("places") or [[0, 0]] * it["count"])
    within: Dict[str, int] = defaultdict(int)
    told = {str(r["row"][1]) for r in ledger["rows"] if r["row"][0] == "mark" and r["why"]}
    for it in items:
        if it.get("class") == "other_kind" and not it.get("counted") and " or " not in str(it.get("subject")):
            for mark in words_of(str(it.get("subject") or ""), marks):
                within[mark] += it["count"] if mark not in told else 0
    ledger["rows"] += [{"row": ["mark", mark], "tags": 0, "proven": 0, "drop": [], "doubt": True, "why": [_why("within", n)]}
                       for mark, n in sorted(within.items()) if n]
    for mark, n in sorted(open_.items()):
        if n:
            ledger["rows"].append({"row": ["mark", mark], "tags": 0, "proven": 0, "drop": [], "doubt": True,
                                   "why": [f"{n} more place{_s(n, '', 's')} with this mark {_s(n, 'is', 'are')} not settled"]})


def _why(kind: str, n: int) -> str:
    """The reason, to be followed by the sheet's number."""
    return {"no door": f"{n} more tag{_s(n, ' stands', 's stand')} where no door could be read",
            "view": f"{n} more {_s(n, 'is', 'are')} in a plan that draws a part of the floor again",
            "off": f"{n} more {_s(n, 'stands', 'stand')} outside the plans of this sheet's floors",
            "twice": f"{n} more of the marks may be the second at one door",
            "again": f"{n} more {_s(n, 'was', 'were')} read from a mark that is counted already",
            "window": f"{n} more {_s(n, 'is', 'are')} on the layer of the window tags",
            "shared": f"{n} more {_s(n, 'is', 'are')} at a door with another mark too",
            "unread tag": f"{n} more {_s(n, 'door has', 'doors have')} this mark printed in a way that is not read as a tag",
            "frame": f"{n} more {_s(n, 'door has a tag', 'doors have tags')} that could not be read",
            "also": f"{n} of them may be counted by the width printed at the door too",
            "beside": f"{n} more door{_s(n, ' is', 's are')} drawn beside these tags with no tag",
            "kind": f"{n} more {_s(n, 'is', 'are')} at a door drawn another way",
            "far": f"{n} of them {_s(n, 'stands', 'stand')} at a door drawn another width than the schedule gives",
            "half": f"{n} more may be {_s(n, 'a leaf or a pair', 'leaves or pairs')} in a doorway of two leaves",
            "bare": f"{n} more {_s(n, 'has', 'have')} no swing and no doorway of this width",
            "mate": f"{n} more may be {_s(n, 'a pair', 'pairs')} of two widths",
            "form": f"{n} of them {_s(n, 'is at a door', 'are at doors')} that could not be read",
            "sized": f"{n} more door{_s(n, ' of this size has', 's of this size have')} another mark at {_s(n, 'it', 'them')}",
            "second": f"{n} more tag{_s(n, ' of this width stands', 's of this width stand')} at a door that has another",
            "stray": f"{n} more {_s(n, 'has a width', 'have widths')} printed that may be another door's",
            "swap": f"{n} more {_s(n, 'stands', 'stand')} beside a mark that may be {_s(n, 'its own', 'their own')}",
            "alike": f"{n} more {_s(n, 'door is', 'doors are')} drawn like these with another width printed",
            "no door at a width": f"{n} more {_s(n, 'tag', 'tags')} of this width {_s(n, 'stands', 'stand')} where no door could be read",
            "named": f"{n} more {_s(n, 'door', 'doors')} of this width {_s(n, 'is', 'are')} not counted",
            "marked": f"{n} more door{_s(n, '', 's')} of this width {_s(n, 'has', 'have')} a mark that is not settled",
            "pocket": f"{n} more door{_s(n, '', 's')} of this width may be {_s(n, 'a pocket door', 'pocket doors')}",
            "joined": f"{n} more tag{_s(n, ' holds', 's hold')} this number with another figure",
            "within": f"{n} more door{_s(n, ' has', 's have')} a tag with this mark and other words, read as one",
            "to a wall": f"{n} more {_s(n, 'has', 'have')} a line that ends in a wall",
            "astray": f"{n} more {_s(n, 'stands', 'stand')} at a door that has another tag",
            "walled": f"{n} more {_s(n, 'is a wall type', 'are wall types')} in the same letters",
            "outline": f"{n} more {_s(n, 'is', 'are')} in an outline that may not be a door's",
            "nowhere": f"{n} more tag{_s(n, ' stands', 's stand')} where nothing is drawn like a door",
            "crowded": f"{n} more {_s(n, 'stands', 'stand')} in one doorway with another tag"}[kind]


def _outlines(entries, odd: Sequence[int], doubt: Dict[int, str], name, whose: str) -> None:
    """The marks drawn in another outline than the doors' are named, and are in no number."""
    by: Dict[str, List[int]] = defaultdict(list)
    for k in odd:
        doubt[k] = "outline"
        by[entries[k]["words"]].append(k)
    for words, ks in sorted(by.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): {_s(n, 'this mark is', 'these marks are')} drawn in another outline than the door marks on this "
             f"sheet, so {_s(n, 'it', 'they')} may be {whose} and {_s(n, 'is', 'are')} not in the count")


def _other_kinds(found, entries, door, doubt: Dict[int, str], ppi: Optional[float], name,
                 hold: Sequence[Sequence[float]]) -> None:
    """A WIDTH TAG AT A DOOR WHOSE LEAF WAS NOT MEASURED is a single door's (or a pair's) of that width when the swings drawn
    there are. Swings of another number or width, or none where the sheet's doors have them, are another kind of door's."""
    at = [k for k, e in enumerate(entries) if e["row"][0] == "width" and k not in doubt and (door[k] or 0) >= 0
          and door[k] is not None]
    if not (ppi and any(map(_swings, found))):
        return
    by = defaultdict(list)
    for k in at:
        o, (_w, n, width) = found[door[k]], entries[k]["row"]
        if not o.get("unread") or o.get("by_text"):
            continue
        arcs = o.get("arcs") or []
        if not arcs or any(_touch(o["box"], h, 0.0) for h in hold) or len({round(r / ppi / dl.WIDTH_TOL_IN) for _h, r, _e in arcs}) > 1 and n == 1 \
                or n == 1 and len(arcs) == 1 and not -2 * dl.FRAME_IN - 0.5 <= arcs[0][1] / ppi - width <= dl.WIDTH_TOL_IN:
            doubt[k] = "kind"
            by[entries[k]["words"]].append(k)
    for words, ks in sorted(by.items()):
        n = len(ks)
        name([entries[k]["at"] for k in ks], words,
             f"{words} ({n}): the door at {_s(n, 'this tag', 'each of these tags')} is not drawn like a single door of this "
             f"width, so {_s(n, 'it is', 'they are')} in no sure number")


def _unread_doubts(found, entries, door, doubt: Dict[int, str], ppi: Optional[float], name, not_doors: set = frozenset()) -> None:
    """What is never confirmed even where the doors are not read."""
    marks = [k for k, e in enumerate(entries) if e["row"][0] == "mark" and k not in doubt]
    # ── two outlines round the letters of one schedule: the one with fewer tags is not shown to be the doors' ──
    # (where the swings show which outline stands at doors, that outline is the doors', and not the one with more tags)
    _outlines(entries, [k for k in marks if entries[k]["look"] in not_doors and door[k] is None], doubt, name, "another thing's")
    marks = [k for k in marks if k not in doubt]
    looks = Counter(entries[k]["look"] for k in marks if entries[k]["look"])
    if len(looks) > 1:
        top = looks.most_common(2)
        keep = top[0][0] if top[0][1] > top[1][1] else None
        _outlines(entries, [k for k in marks if entries[k]["look"] and entries[k]["look"] != keep], doubt, name,
                  "another thing's")
    # ── nothing drawn like a door anywhere near ──
    if ppi and found:
        by = defaultdict(list)
        bare = [k for k in marks if k not in doubt and door[k] is None
                and min(dl._reach(o, entries[k]["at"], ppi) for o in found) > NOWHERE_IN * ppi]
        # (a sheet where most marks have nothing at them draws its doors in a way we do not read: that says nothing of a mark)
        for k in bare if 2 * len(bare) <= len(marks) else ():
            doubt[k] = "nowhere"
            by[entries[k]["words"]].append(k)
        for words, ks in sorted(by.items()):
            n = len(ks)
            name([entries[k]["at"] for k in ks], words,
                 f"{words} ({n}): nothing is drawn like a door near {_s(n, 'this mark', 'these marks')}, so "
                 f"{_s(n, 'it is', 'they are')} not in a sure number")
    # ── two tags in one doorway, with no symbol of their own ──
    loose = [k for k, e in enumerate(entries) if e["row"][0] in ("mark", "width") and k not in doubt and door[k] is None]
    seen: set = set()
    for a, k in enumerate(loose):
        for m in loose[a + 1:]:
            e, f = entries[k], entries[m]
            tall = min((min(b[2] - b[0], b[3] - b[1]) for b in (e["box"], f["box"]) if b), default=10.0)
            if math.dist(e["at"], f["at"]) <= max(ONE_DOORWAY_IN * (ppi or 0.0), ONE_DOORWAY_TAGS * tall) and not {k, m} & seen:
                seen |= {k, m}
                both = sorted({e["words"], f["words"]})
                for j in ((m,) if e["row"] == f["row"] else (k, m)):
                    doubt[j] = "crowded"
                name([[(e["at"][0] + f["at"][0]) / 2, (e["at"][1] + f["at"][1]) / 2]], " and ".join(both),
                     f"{' and '.join(both) if len(both) > 1 else f'two tags {both[0]}'} stand in one doorway: whether they are one "
                     f"door or two is not shown, so {'they are' if len(both) > 1 else 'the second is'} in no sure number")


# ── the counts every answer is read from ──────────────────────────────────

#: a door drawn with no tag, as lib.plan_openings stores it: an unread row of every door schedule
_UNTAGGED = "a door symbol no tag names"
#: what is said of a door sheet that has counted tags and no ledger
NOT_CHECKED = "the doors on {} were not checked against the drawing"


#: the one item the health step leaves when it fails (lib.plan_set_health.SET_HEALTH_UNAVAILABLE)
NO_HEALTH = "set_health_unavailable"


def ledgers_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The ledgers of the set, as lib.plan_plan_tags.census writes them. WHERE THE STEP THAT WRITES THEM FAILED, every
    page a tag was read on has the ledger of a sheet that could not be checked: its tags count, as "at least"."""
    out = [dict(led, track=led.get("track") or h.get("track")) for h in records or ()
           if h.get("record_type") == "set_health" for led in h.get("ledger") or []]
    if out or not any(h.get("record_type") == "set_health" and h.get("kind") == NO_HEALTH for h in records or ()):
        return out
    pages = {(str(p.get("track") or "filed"), r.get("page_id"), str(r.get("sheet_number") or "")) for r in records or ()
             if r.get("glyph_status") == "resolved" and r.get("label") and (p := r.get("payload") or {}).get("kind") == "opening"}
    return [{"track": t, "page_id": page, "sheet": sheet, "levels": [], "read": False, "rows": [], "failed": True}
            for t, page, sheet in sorted(pages, key=str)]


def held_rows(rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], set]:
    """(the pass's own rows without the tags their sheets do not prove, {(track, mark)} whose number is a minimum), for every
    text that counts the rows itself: it says the number the takeoff says."""
    leds = [dict(led, track=str(led.get("track") or h.get("track") or "filed")) for h in health or () for led in h.get("ledger") or []]
    gone, least = set(), set()
    for led in leds:
        for row in led.get("rows") or []:
            if row["row"][0] != "mark":
                continue
            mark = str(row["row"][1])
            least.add((led["track"], mark))
            its = [r for r in rows if str(r.get("label")) == mark and r.get("glyph_status") == "resolved" and _is_of(led, r)
                   and str((r.get("payload") or {}).get("track") or "filed") == led["track"]]
            for p in row.get("drop") or []:
                near = [(math.dist(at, p), i) for i, r in enumerate(its) if (at := (r.get("payload") or {}).get("label_at")) and id(r) not in gone]
                if near and min(near)[0] <= 2.0:
                    gone.add(id(its[min(near)[1]]))
    return [r for r in rows if id(r) not in gone], least


def _view(sheet: Any) -> str:
    """The drawing of a sheet that has a plan for each floor ("A-1 [level 2]"), "" for a sheet read whole."""
    m = re.search(r"\[level [^\]]*\]", str(sheet or ""))
    return m.group(0) if m else ""


def _is_of(led: Dict[str, Any], r: Dict[str, Any]) -> bool:
    """The ledger is that of the page, and of the drawing on it, this stored tag was read on."""
    page = led.get("page_id")
    return str(page) == str(r.get("page_id")) and _view(led.get("sheet")) == _view(r.get("sheet_number")) \
        if page is not None else str(led.get("sheet") or "") == str(r.get("sheet_number") or "")


def hold(books: Any, records: Sequence[Dict[str, Any]], kind_of: Callable[[str], str]) -> Any:
    """The books of door marks (lib.plan_search.opening_books) held to the ledgers of their sheets: a tag its sheet does
    not prove is no longer in the book, and the tags that are left say why they are a minimum (payload `open`,
    `open_any`, as every "at least" is said; `held` and `held_any`: the reasons). On a sheet whose doors are read, a door
    drawn with no tag is named on a line of its own and takes no mark's number away. A set with no ledger is as it was."""
    ledgers = ledgers_of(records)
    if not ledgers:
        return books
    tracks = {}
    for t, book in books.tracks.items():
        mine = [led for led in ledgers if str(led.get("track") or "filed") == str(t or "filed")]
        tracks[t] = book if not mine else book._replace(families={
            name: _held_family(fam, mine, kind_of(name) == "door") for name, fam in book.families.items()})
    return books._replace(tracks=tracks)


#: a sheet whose title gives its plan to more floors than were read from it (lib.plan_sheet_roles.more_floors)
MORE_FLOORS = "the {}s on {} may be on other floors too, which its title does not name in full"


def _held_family(fam: Any, ledgers: Sequence[Dict[str, Any]], doors: bool = True) -> Any:
    if not doors:                       # (a window's tags are held to no door: only to the floors their sheet is for)
        ledgers = [{**led, "rows": [], "failed": False, "read": False} for led in ledgers if led.get("floors")]
        if not ledgers:
            return fam
    here: Dict[Tuple[Any, str], List[str]] = defaultdict(list)      # (page, mark) -> why it is a minimum there

    def of_page(r: Dict[str, Any]) -> Tuple[str, str]:
        return str(r.get("page_id")), _view(r.get("sheet_number"))
    gone: set = set()
    counted = [r for r in fam.rows if r.get("glyph_status") == "resolved" and not (r.get("payload") or {}).get("person_group")]
    pages: Dict[Tuple[str, str], Optional[Dict[str, Any]]] = {}
    for r in fam.rows:
        page = of_page(r)
        if page not in pages:
            pages[page] = next((led for led in ledgers if _is_of(led, r)), None)
    for r in fam.rows:
        led = pages[of_page(r)]
        why = str((r.get("payload") or {}).get("reason") or (r.get("payload") or {}).get("how") or "")
        if led is not None and led.get("read") and r.get("glyph_status") != "resolved" and why.startswith(_UNTAGGED):
            gone.add(id(r))
    for page, led in pages.items():
        on = [r for r in counted if of_page(r) == page]
        if on and led is not None and led.get("floors"):
            for mark in {str(r.get("label")) for r in on}:
                here[(page, mark)].append(SHORT + MORE_FLOORS.format("door" if doors else "window", led.get("sheet")))
        if on and doors and (led is None or led.get("failed")):
            for mark in {str(r.get("label")) for r in on}:
                here[(page, mark)].append(SHORT + NOT_CHECKED.format(on[0].get("sheet_number") or "this sheet"))
        for row in (led or {}).get("rows") or []:
            its = [r for r in on if row["row"][0] == "mark" and str(r.get("label")) == str(row["row"][1])]
            if not its and not row.get("doubt"):
                continue
            for p in row.get("drop") or []:
                near = [(math.dist(at, p), i) for i, r in enumerate(its)
                        if (at := (r.get("payload") or {}).get("label_at")) and id(r) not in gone]
                if near and min(near)[0] <= 2.0:
                    gone.add(id(its[min(near)[1]]))
            here[(page, str(row["row"][1]))] += [SHORT + _no_check(f"{w} on {led.get('sheet')}") for w in row["why"]]
    if not here and not gone:
        return fam
    every: Dict[str, List[str]] = defaultdict(list)
    for (_page, mark), said in here.items():
        every[mark] += said
    rows = []
    for r in fam.rows:
        if id(r) in gone:
            continue
        mark = str(r.get("label"))
        if mark in every and r.get("glyph_status") == "resolved":
            px, said = dict(r.get("payload") or {}), here.get((of_page(r), mark))
            if said and not px.get("person_group"):
                px.update(open=True, held=list(dict.fromkeys(said)))
            r = dict(r, payload=dict(px, open_any=True, held_any=list(dict.fromkeys(every[mark]))))
        rows.append(r)
    return fam._replace(rows=rows)


def held_words(rows: Sequence[Dict[str, Any]], key: str) -> str:
    """Why a held count is a minimum: `key` "held" (a floor's) or "held_any" (the building's). "" when no ledger holds it."""
    return "; ".join(dict.fromkeys(w for r in rows for w in (r.get("payload") or {}).get(key) or []))


# ── the gate ───────────────────────────────────────────────────────────────

#: a person settled the number from the drawing: those doors are the person's, and the reader does not take them away
_PERSON = "confirmed by a person from the drawing"
#: how a line says that some of its doors are a person's (lib.plan_width_questions, lib.plan_spot_questions)
_PERSONS = re.compile(r"(\d+) (?:of them: no width is printed|added by a person)")
_BY_WIDTH = {"width": "Door tags by width", "untagged": "Doors with no tag, by width"}


def _is_row(ln: Any, row: Sequence[Any], type_name: Callable[[str], str], doors_only: Callable[[str], bool]) -> bool:
    """The takeoff line is the ledger row's."""
    if row[0] in _BY_WIDTH:
        n, w = row[1], row[2]
        return ln.item == _BY_WIDTH[row[0]] and ln.tag == (f'pair of {w:g}" doors' if n == 2 else f'{w:g}" doors')
    if row[0] == "sliding":
        return ln.item == "Sliding doors" and ln.tag == row[1]
    shown = type_name(str(row[1]))
    return (ln.tag == shown and doors_only(ln.item)) or ln.item.startswith("Doors left out") and ln.tag.startswith(f"{shown} (") \
        or ln.item == "Door tags with no readable schedule" and ln.tag == row[1]


def _and(a: str, b: str) -> str:
    return "; ".join(x for x in (a, b) if x)


def _persons(ln: Any) -> float:
    """How many doors of the line a person counted: the rest of it is the reader's, and is held to the ledger."""
    some = sum(int(n) for n in _PERSONS.findall(str(ln.check)))
    return some or (float(ln.qty or 0) if _PERSON in str(ln.check) else 0.0)


def _no_check(text: str) -> str:
    return text.replace(";", ",")


def _join(check: str, said: Sequence[str]) -> str:
    """The line's check with the reasons it does not give yet."""
    return "; ".join([x for x in (check,) if x] + [s for s in dict.fromkeys(said) if s not in (check or "")])


def sheets_of(ln: Any) -> List[str]:
    """The sheet numbers of a line. (A number the office gave a page is followed by words that hold a comma.)"""
    return [x.strip() for x in psrc.without_tags(getattr(ln, "sheets", "")).split(",") if x.strip()]


def as_minimum(ln: Any, qty: float, check: str) -> Any:
    """The line with a number that is a minimum: its quantity, its reasons and its own sentence all say the same."""
    n, was = int(qty) if float(qty).is_integer() else qty, float(ln.qty or 0)
    text = str(ln.sentence or "")
    if text and not re.search(r"\bat least \d", text):
        old = re.escape(f"{was:g}")
        m = re.search(rf"\b(?:has|is|are) ({old})\b", text) or re.search(rf"(?<![\w.])({old})(?![\w.])", text)
        text = f"{text[:m.start(1)]}at least {n}{text[m.end(1):]}" if m else text
    elif text:
        text = re.sub(r"\bat least \d+(?:\.\d+)?", f"at least {n}", text, count=1)
    return ln._replace(qty=n, minimum=True, check=check, sentence=text)


def gate(out: List[Any], refused: List[Any], ledgers: Sequence[Dict[str, Any]], *, label_of: Callable[[Any], str],
         type_name: Callable[[str], str], kind_of: Callable[[str], str], trade: str, floor: str, building: str) -> None:
    """Hold every door line of the takeoff to the ledger, in place. `ledgers`: [{"track", "sheet", "levels", "read",
    "rows"}]. A floor line keeps no more than its sheet proves; a building line is the sum of its floors."""
    before: Dict[Tuple[str, str, str], float] = defaultdict(float)

    def is_door(item: str) -> bool:
        return kind_of(item) == "door"

    def key(ln) -> Tuple[str, str, str]:
        return ln.set_label, ln.item, ln.tag
    for ln in out:
        if ln.trade == trade and ln.scope == floor:
            before[key(ln)] += float(ln.qty or 0)
    held: Dict[Tuple[str, str, str], List[str]] = defaultdict(list)
    for led in ledgers:
        label, sheet = label_of(led.get("track")), str(led.get("sheet") or "")
        for r in led.get("rows") or []:
            said, met = [SHORT + _no_check(f"{w} on {sheet}") for w in r["why"]], False
            its = [i for i, ln in enumerate(out) if ln is not None and ln.trade == trade and ln.set_label == label
                   and _is_row(ln, r["row"], type_name, is_door)]
            for i in its:
                ln = out[i]
                if ln.scope != floor or sheet not in sheets_of(ln):
                    continue
                if (mine := _persons(ln)) >= float(ln.qty or 0):
                    continue                                # (all of it is a person's)
                met = True
                # (what an earlier rule took from the line is not taken a second time)
                n = float(ln.qty or 0) if r.get("doubt") else min(float(ln.qty or 0), float(r["proven"]) + mine)
                held[key(ln)] += said
                out[i] = None if n <= 0 else as_minimum(ln, n, _join(ln.check, said))
            # A SHEET'S DOUBT THAT FINDS NO LINE OF ITS SHEET is not passed over: the numbers of that mark that may hold the
            # sheet's doors (a line that names it, or that names no sheet) are a minimum without them
            for i in its if not met else ():
                ln = out[i]
                if ln is None or _persons(ln) >= float(ln.qty or 0) or said and all(s in str(ln.check) for s in said) \
                        or sheets_of(ln) and sheet not in sheets_of(ln) and not (r.get("doubt") and ln.scope == building):
                    continue
                n = float(ln.qty or 0) - (r["tags"] - r["proven"]) * max(1, len(led.get("levels") or []) if ln.scope == building else 1)
                out[i] = None if n <= 0 else as_minimum(ln, n, _join(ln.check, said))
            # a line with no number says how many of its doors are sure all the same ("D1: at least 4. ...")
            said_ = [] if r.get("doubt") else [(i, m) for i, ln in enumerate(refused) if ln.trade == trade and ln.set_label == label
                     and (m := _AT_LEAST.match(str(ln.reason or ""))) and _is_row(ln, r["row"], type_name, is_door)]
            off = 0                                         # (the building's line goes down by what its floor's does)
            for i, m in sorted(said_, key=lambda im: refused[im[0]].scope == building):
                n = int(m.group(2))
                if refused[i].scope != building:
                    if sheet not in sheets_of(refused[i]):
                        continue
                    off += max(0, n - r["proven"])
                    n = min(n, r["proven"])
                else:
                    n -= off
                refused[i] = refused[i]._replace(reason=(f"{m.group(1)}{n}. " if n > 0 else "") + refused[i].reason[m.end():])
        # (a sheet whose title gives its plan to more floors than were read has no sure number at all)
        for i, ln in enumerate(out) if led.get("floors") else ():
            if ln is None or ln.trade != trade or ln.set_label != label or ln.scope != floor or sheet not in sheets_of(ln) or not ln.qty:
                continue
            said = [SHORT + MORE_FLOORS.format("window" if kind_of(ln.item) == "window" else "door", sheet)]
            held[key(ln)] += said
            out[i] = as_minimum(ln, float(ln.qty), _join(ln.check, said))
    left: Dict[Tuple[str, str, str], float] = defaultdict(float)
    for ln in out:
        if ln is not None and ln.trade == trade and ln.scope == floor:
            left[key(ln)] += float(ln.qty or 0)
    for i, ln in enumerate(out):
        if ln is None or ln.scope != building or key(ln) not in held:
            continue
        n = min(float(ln.qty or 0), float(ln.qty or 0) - before[key(ln)] + left[key(ln)])
        out[i] = None if n <= 0 else as_minimum(ln, n, _join(ln.check, held[key(ln)]))
    out[:] = [ln for ln in out if ln is not None]
    agree(out, refused, trade=trade, kind_of=kind_of)


_AT_LEAST = re.compile(r"(\S+: at least )(\d+)\. ")
#: a sentence that says a mark is not counted at all
_NOT = re.compile(r"so (?:it is|they are) not (?:counted|in the count)\b|in the schedule, but not counted|is not in the (?:door|window|door or "
                  r"window) schedule|no \S+ (?:door|window) tag was (?:found|read)")
#: a sentence that says a mark is on no plan, and the lines that name the doors it is printed at
_UNSEEN = re.compile(r"in the schedule, but not counted - (?:no plan prints it|it is printed on a plan as text)|is in the (?:door|door or window) schedule, but no \S.* door tag was found")
_AT_DOORS = re.compile(r"^Door tags (?:at another kind of door|whose door could not be read|with no door drawn|with a number)")
_PLAN_LINES = re.compile(r"^(?:Door tags|Door symbols|Doors that|Doors with|Doors on|Samples|Openings|Elevator|Sliding)")


def _mark(tag: str) -> str:
    """The mark a line is about: "type C (18 x 84 in)" and "C" are one."""
    return re.sub(r"^type ", "", re.sub(r" \([^()]*\)$", "", str(tag or "").strip()))


def agree(out: List[Any], refused: List[Any], *, trade: str, kind_of: Callable[[str], str]) -> None:
    """THE LINES READ AGAINST EACH OTHER. A mark that has a number and is also said, by another line, not to be counted
    or not to be listed: the number is a minimum and the other sentence goes; what it knew (the sheets) is said on the
    line. (A refusal of the same item and mark is a part of that line's own total, and stays. A door's mark says nothing of
    the window that has the same one.) `kind_of`: "door", "window" or "" of a line's item."""
    # (a mark whose doors are named one by one on a plan is not also "drawn on no plan")
    seen = {(ln.set_label, _mark(ln.tag)) for ln in refused if ln.trade == trade and _AT_DOORS.match(str(ln.item)) and not ln.qty}
    refused[:] = [ln for ln in refused if not (
        ln.trade == trade and kind_of(ln.item) != "window" and not _PLAN_LINES.match(str(ln.item)) and _UNSEEN.search(str(ln.reason))
        and (ln.set_label, _mark(ln.tag)) in seen)]
    have: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    for i, ln in enumerate(out):
        if ln.trade == trade and ln.qty:
            have[(ln.set_label, _mark(ln.tag))].append(i)
    keep = []
    for ln in refused:
        mine = have.get((ln.set_label, _mark(ln.tag))) if ln.trade == trade and not _PLAN_LINES.match(str(ln.item)) else None
        mine = [i for i in mine or [] if "" in (a := kind_of(ln.item), b := kind_of(out[i].item)) or a == b]
        if not mine or getattr(ln, "counted", False) or not _NOT.search(str(ln.reason)) \
                or any(out[i].item == ln.item and out[i].tag == ln.tag for i in mine):
            keep.append(ln)
            continue
        there = {s for i in mine for s in sheets_of(out[i])}
        more = [s for s in sheets_of(ln) if s not in there]
        said = SHORT + ("1 more or several may be on " + ", ".join(more or sorted(there)) + " and not counted")
        for i in mine:
            if not out[i].minimum:
                out[i] = as_minimum(out[i], out[i].qty, _and(out[i].check, said))
    refused[:] = keep
