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

Pure: openings and tags in, numbers and words out."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_door_leaves as dl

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
    return not (o["tags"] or o.get("removal") or o.get("elevator") or o.get("window") or o.get("either")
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


def of_sheet(found: Optional[Sequence[Dict[str, Any]]], entries: Sequence[Dict[str, Any]], *, read: bool,
             ppi: Optional[float], not_doors: Sequence[str] = (), hold: Sequence[Sequence[float]] = (),
             sizes: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """{"read", "rows": [{"row", "tags", "proven", "why": [...]}], "items": [...]}: the rows that are not sure, how many
    of their entries are proven, and the doubtful places no other line of the sheet names. `not_doors`: the outlines the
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
    held: Dict[Tuple[Any, ...], List[str]] = defaultdict(list)      # row -> why it is a minimum all the same
    items: List[Dict[str, Any]] = []

    def name(places: Sequence[Sequence[float]], subject: str, detail: str) -> None:
        items.append({"subject": subject, "class": "two_entries", "kind_of": "door", "count": len(places), "counted": False,
                      "mark": None, "places": [[round(v, 1) for v in p] for p in places], "detail": detail})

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
            if t["row"][0] != "mark" or door[m] is None or door[m] < 0 or door[m] == door[k]:
                continue
            mine, own = found[door[k]], found[door[m]]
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
            if door[k] is None and k not in doubt:
                doubt[k] = "no door"
        # ── a drawn door beside a tag, that nothing explains ──
        for i, o in enumerate(found):
            if i in taken or not _open(o):
                continue
            near = [(dl._reach(o, e["at"], ppi), k) for k, e in enumerate(entries) if e["row"][0] in ("mark", "width")]
            near = [x for x in near if x[0] <= dl.TAG_REACH_IN * ppi]
            for row in {entries[k]["row"] for _d, k in near if entries[k]["row"][0] == "mark"}:
                held[row].append("beside")
        # ── a door left out that may be one of a width that is counted ──
        wide = {e["row"] for e in entries if e["row"][0] in ("untagged", "width")}
        swung = any(_swings(o) for o in found)
        for i, ks in taken.items():                         # a mark's door with a width printed that is not the mark's own
            o, w = found[i], next((sizes[entries[k]["row"][1]] for k in ks if entries[k]["row"][0] == "mark"
                                   and (sizes or {}).get(entries[k]["row"][1])), None)
            row = ("untagged", o["n"], o["width_in"])
            if w and row in wide and row[2] is not None and o.get("kind") is None and (
                    any(doubt.get(k) == "kind" for k in ks) or min(abs(w - row[2]), abs(w - row[1] * row[2])) > dl.WIDTH_TOL_IN):
                held[row].append("marked")
        for i, o in enumerate(found):
            if i in taken or o.get("removal") or o["sliding"] or o.get("window") or o.get("elevator"):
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
        if not bad and not held.get(row):
            continue
        why = [_why(kind, n) for kind, n in sorted(bad.items())] + [
            _why(kind, n) for kind, n in sorted(Counter(held.get(row) or []).items())]
        rows.append({"row": list(row), "tags": counted[row], "proven": counted[row] - sum(bad.values()), "why": why})
    return {"read": bool(read), "rows": rows, "items": items, "doors": sorted(taken), "loose": loose}


def _why(kind: str, n: int) -> str:
    """The reason, to be followed by the sheet's number."""
    return {"no door": f"{n} more tag{_s(n, ' stands', 's stand')} where no door could be read",
            "twice": f"{n} more of the marks may be the second at one door",
            "shared": f"{n} more {_s(n, 'is', 'are')} at a door with another mark too",
            "beside": f"{n} more door{_s(n, ' is', 's are')} drawn beside these tags with no tag",
            "kind": f"{n} more {_s(n, 'is', 'are')} at a door drawn another way",
            "bare": f"{n} more {_s(n, 'has', 'have')} no swing and no doorway of this width",
            "mate": f"{n} more may be {_s(n, 'a pair', 'pairs')} of two widths",
            "form": f"{n} of them {_s(n, 'is at a door', 'are at doors')} that could not be read",
            "sized": f"{n} more door{_s(n, ' of this size has', 's of this size have')} another mark at {_s(n, 'it', 'them')}",
            "second": f"{n} more tag{_s(n, ' of this width stands', 's of this width stand')} at a door that has another",
            "stray": f"{n} more {_s(n, 'has a width', 'have widths')} printed that may be another door's",
            "swap": f"{n} more {_s(n, 'stands', 'stand')} beside a mark that may be {_s(n, 'its own', 'their own')}",
            "alike": f"{n} more {_s(n, 'door is', 'doors are')} drawn like these with another width printed",
            "named": f"{n} more {_s(n, 'door', 'doors')} of this width {_s(n, 'is', 'are')} not counted",
            "marked": f"{n} more door{_s(n, '', 's')} of this width {_s(n, 'has', 'have')} a mark that is not settled",
            "pocket": f"{n} more door{_s(n, '', 's')} of this width may be {_s(n, 'a pocket door', 'pocket doors')}",
            "joined": f"{n} more tag{_s(n, ' holds', 's hold')} this number with another figure",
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
        for k in marks:
            if k not in doubt and door[k] is None and min(dl._reach(o, entries[k]["at"], ppi) for o in found) > NOWHERE_IN * ppi:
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


# ── the gate ───────────────────────────────────────────────────────────────

#: a person settled the number from the drawing: it is the person's, and the reader does not take from it
_PERSON = "confirmed by a person from the drawing"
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


def _no_check(text: str) -> str:
    return text.replace(";", ",")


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
            for i, ln in enumerate(out):
                if ln is None or ln.trade != trade or ln.scope != floor or ln.set_label != label or _PERSON in str(ln.check) \
                        or sheet not in str(ln.sheets).split(", ") or not _is_row(ln, r["row"], type_name, is_door):
                    continue
                # (what an earlier rule took from the line is not taken a second time)
                n = min(float(ln.qty or 0), float(r["proven"]))
                said = [SHORT + _no_check(f"{w} on {sheet}") for w in r["why"]]
                held[key(ln)] += said
                out[i] = None if n <= 0 else ln._replace(
                    qty=int(n) if n.is_integer() else n, minimum=True,
                    check="; ".join(dict.fromkeys(x for x in [ln.check, *said] if x)))
            # a line with no number says how many of its doors are sure all the same ("D1: at least 4. ...")
            said_ = [(i, m) for i, ln in enumerate(refused) if ln.trade == trade and ln.set_label == label
                     and (m := _AT_LEAST.match(str(ln.reason or ""))) and _is_row(ln, r["row"], type_name, is_door)]
            off = 0                                         # (the building's line goes down by what its floor's does)
            for i, m in sorted(said_, key=lambda im: refused[im[0]].scope == building):
                n = int(m.group(2))
                if refused[i].scope != building:
                    if sheet not in str(refused[i].sheets).split(", "):
                        continue
                    off += max(0, n - r["proven"])
                    n = min(n, r["proven"])
                else:
                    n -= off
                refused[i] = refused[i]._replace(reason=(f"{m.group(1)}{n}. " if n > 0 else "") + refused[i].reason[m.end():])
    left: Dict[Tuple[str, str, str], float] = defaultdict(float)
    for ln in out:
        if ln is not None and ln.trade == trade and ln.scope == floor:
            left[key(ln)] += float(ln.qty or 0)
    for i, ln in enumerate(out):
        if ln is None or ln.scope != building or key(ln) not in held:
            continue
        n = min(float(ln.qty or 0), float(ln.qty or 0) - before[key(ln)] + left[key(ln)])
        out[i] = None if n <= 0 else ln._replace(
            qty=int(n) if n.is_integer() else n, minimum=True,
            check="; ".join(dict.fromkeys(x for x in [ln.check, *held[key(ln)]] if x)))
    out[:] = [ln for ln in out if ln is not None]
    agree(out, refused, trade=trade, kind_of=kind_of)


_AT_LEAST = re.compile(r"(\S+: at least )(\d+)\. ")
#: a sentence that says a mark is not counted at all
_NOT = re.compile(r"so (?:it is|they are) not (?:counted|in the count)\b|in the schedule, but not counted|is not in the (?:door|window|door or "
                  r"window) schedule|no \S+ (?:door|window) tag was (?:found|read)")
_PLAN_LINES = re.compile(r"^(?:Door tags|Door symbols|Doors that|Doors with|Doors on|Samples|Openings|Elevator|Sliding)")


def _mark(tag: str) -> str:
    """The mark a line is about: "type C (18 x 84 in)" and "C" are one."""
    return re.sub(r"^type ", "", re.sub(r" \([^()]*\)$", "", str(tag or "").strip()))


def agree(out: List[Any], refused: List[Any], *, trade: str, kind_of: Callable[[str], str]) -> None:
    """THE LINES READ AGAINST EACH OTHER. A mark that has a number and is also said, by another line, not to be counted
    or not to be listed: the number is a minimum and the other sentence goes; what it knew (the sheets) is said on the
    line. (A refusal of the same item and mark is a part of that line's own total, and stays. A door's mark says nothing of
    the window that has the same one.) `kind_of`: "door", "window" or "" of a line's item."""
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
        there = {s for i in mine for s in str(out[i].sheets).split(", ")}
        more = [s for s in str(ln.sheets or "").split(", ") if s and s not in there]
        said = SHORT + ("1 more or several may be on " + ", ".join(more or sorted(there)) + " and not counted")
        for i in mine:
            if not out[i].minimum:
                out[i] = out[i]._replace(minimum=True, check=_and(out[i].check, said))
    refused[:] = keep
