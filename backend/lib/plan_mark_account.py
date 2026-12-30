"""EVERY PRINTED DOOR MARK IS ACCOUNTED FOR. The last look at a plan sheet, over its finished lists.

Each place the sheet's own words print a listed door mark ends in one state, and in one only:
  counted        an entry of the ledger is read from it, one entry to a place (`one_place_each`);
  another thing  a fact of the drawing says so (`_Page.is_another`): a table's row, a room's number, a word of a longer line, a
                 window's tag, a wall's bubble with its line to the wall, a grid line's bubble, a part of another tag;
  not settled    everything else. The mark's number is then "at least", and the place is named.
That a mark stands beside another door, or looks unlike the others, is no such fact.

The words are read from the page itself, and not from any list an earlier step has made: whatever step lost one, it is found
here."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_door_leaves as dl
from lib import plan_door_ledger as pdl
from lib import plan_door_sizes as pds
from lib import plan_openings as popen
from lib import plan_tag_symbols as pts
from lib.plan_text import SHEET_LEAD

#: the same text drawn twice (its fill and its stroke) stands within this (points)
ONE_PRINT_PT = 3.0
#: a word goes on from the one before it when the gap is no more than this part of its height, and both are as tall
WORD_GAP, AS_TALL = 0.75, 0.15
#: a drawing's number, printed under a detail's in one bubble: A-501, A301.00
_SHEET_NO = re.compile("^" + SHEET_LEAD + r"[A-Z]{1,3}-?\d{3}(?:\.\d+)?$")
#: a door tag with its hardware set and its size is no larger than this (points)
TAG_FRAME_PT = 72.0
#: a grid line: this many pieces, no gap wider than this (points), this long (inches), starting this near its bubble (points)
GRID_PIECES, GRID_GAP_PT, GRID_LONG_IN, GRID_START_PT = 6, 14.0, 120.0, 4.0
#: a mark that is a door's tag stands no further than this from its door, whatever the sheet's other tags do (inches)
FAR_IN = 36.0
#: what a plan writes in brackets beside a thing: existing, new, relocated
_STATUS = {"E", "N", "R"}


def places(page, marks: Sequence[str]) -> List[Dict[str, Any]]:
    """[{"text", "x", "y", "word"}]: every place the sheet prints one of `marks`, once each, at any turn, in a frame or in none."""
    boxes = pts.word_frame(page)[0] or []
    whole = {id(w) for w in boxes}
    out: List[Dict[str, Any]] = []
    for mark in sorted(set(marks)):
        mine: List[Dict[str, Any]] = []
        for w in pts._print_hits(boxes, mark):
            x, y = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2
            if not pts._is_a_place(page, w, mark) or any(math.dist((x, y), (p["x"], p["y"])) <= ONE_PRINT_PT for p in mine):
                continue
            if id(w) not in whole and not popen.outline_round(page, x, y, mark):
                continue                                    # (a letter and a number near each other, in no one outline, are two texts)
            mine.append({"text": mark, "x": x, "y": y, "word": w})
        out += mine
    return out


def _holds(box: Optional[Sequence[float]], p: Sequence[float], by: float = 0.0) -> bool:
    return bool(box) and box[0] - by <= p[0] <= box[2] + by and box[1] - by <= p[1] <= box[3] + by


def one_place_each(printed: Sequence[Dict[str, Any]], entries: Sequence[Dict[str, Any]], at_door) -> Dict[int, int]:
    """ONE PRINTED TEXT IS ONE TAG, however many outlines are read round it (a sink's, a cabinet's): {place in `printed`: the entry
    read from it}. An entry that has a text and is not in the answer is a second reading of one (`entry["again"]`). An entry
    with no text at it is a tag drawn as strokes, and is left alone. `at_door`: whether an entry's tag was given a door."""
    pairs = []
    for k, e in enumerate(entries):
        if e["row"][0] != "mark":
            continue
        b = e.get("box")
        size = (b[2] - b[0]) * (b[3] - b[1]) if b else 0.0
        for i, p in enumerate(printed):
            d = math.dist(e["at"], (p["x"], p["y"]))
            if p["text"] == str(e["row"][1]) and (d <= pdl.SAME_TAG_PT or _holds(b, (p["x"], p["y"]))):
                pairs.append((not at_door(e), size, d, k, i))
    # (as many entries as can have a text of their own have one: the entry with the fewest texts to choose from goes first)
    choice: Dict[int, int] = defaultdict(int)
    for x in pairs:
        choice[x[3]] += 1
    taken: Dict[int, int] = {}
    done: set = set()
    for _a, _s, _d, k, i in sorted(pairs, key=lambda x: (x[0], choice[x[3]], x[1], x[2])):
        if k not in done and i not in taken:
            taken[i] = k
            done.add(k)
    for k in choice:
        if k not in done:
            entries[k]["again"] = True
    return taken


def one_outline_each(page, tags: Sequence[Dict[str, Any]], marks: Sequence[str]) -> List[Dict[str, Any]]:
    """`tags` with one tag to a printed text: of two outlines read round one mark (its own, and a sink's), the one that is drawn as
    more of the sheet's tags are, and then the smaller."""
    by: Dict[int, List[int]] = defaultdict(list)
    printed = None
    for text in {t["text"] for t in tags} & set(marks):
        its = [k for k, t in enumerate(tags) if t["text"] == text and t.get("box")]
        if not any(_holds(tags[a]["box"], (tags[b]["x"], tags[b]["y"])) for a in its for b in its if a != b):
            continue
        printed = places(page, marks) if printed is None else printed
        for k in its:
            inside = [i for i, p in enumerate(printed) if p["text"] == text and _holds(tags[k]["box"], (p["x"], p["y"]))]
            if len(inside) == 1:
                by[inside[0]].append(k)
    size = [(round(t["box"][2] - t["box"][0]), round(t["box"][3] - t["box"][1])) if t.get("box") else None for t in tags]

    def alike(k: int) -> int:
        w, h = size[k]
        return sum(s is not None and t.get("shape") == tags[k].get("shape") and min(abs(s[0] - w) + abs(s[1] - h), abs(s[0] - h) + abs(s[1] - w)) <= 2
                   for s, t in zip(size, tags))
    drop = set()
    for ks in by.values():
        if len(ks) > 1:
            best = min(ks, key=lambda k: (-alike(k), size[k][0] * size[k][1]))
            drop |= {k for k in ks if k != best}
    return [t for k, t in enumerate(tags) if k not in drop] if drop else list(tags)


def of_window(tags: Sequence[Dict[str, Any]], mark: str, at: Sequence[float]) -> bool:
    """The tag of `mark` at `at` is on the layer of the windows' tags, and most of the mark's tags are on the doors'. (A layer proves
    nothing alone: exterior doors have their tags on the windows' layer in some offices.)"""
    its = [t for t in tags if t["text"] == mark]
    return any(t.get("layer_kind") == "window" and math.dist(at[:2], (t["x"], t["y"])) < pdl.SAME_TAG_PT for t in its) \
        and 2 * sum(t.get("layer_kind") == "door" for t in its) > len(its)


class _Page:
    """What the drawing says of the texts printed on it."""

    def __init__(self, page, printed: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]],
                 ppi: Optional[float], others: Sequence[Tuple[str, Sequence[float]]] = ()):
        self.page, self.printed, self.found, self.ppi = page, printed, found, ppi
        self.boxes = pts.word_frame(page)[0] or []
        self.regions = pts.proven_schedule_regions(page)
        self.tags, self.others = tags, others
        self.grid = [s for s in popen.tag_symbols_of(page)["symbols"] if s.get("grid")]
        self._outline: Dict[Tuple[float, float], Any] = {}
        self._walls: Optional[set] = None
        self._far: Optional[float] = None
        self._strokes: Optional[List[Tuple[float, ...]]] = None
        if ppi and found:
            dl.learn_weight(page, found, ppi)
        self.theirs: set = set()                            # the outlines of the doors' tags (`of_doors`)
        self.counted: Sequence[int] = ()
        self.led: set = set()

    def outline(self, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        key = (p["x"], p["y"])
        if key not in self._outline:
            self._outline[key] = popen.outline_round(self.page, p["x"], p["y"], p["text"]) or self._with_its_line(p)
        return self._outline[key]

    def _with_its_line(self, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """An outline drawn in one stroke with the line that leaves it: the drawing is larger than a tag, and its loop is one. Or one
        that is large for its text (a flat diamond round a small figure), and holds no other word."""
        w = p["word"]
        big = popen._round_word(popen._closed_outlines(self.page), p["x"], p["y"], 1.5 * (w[3] - w[1]), 1.5 * (w[4] - w[2]))
        if big and max(big["w"], big["h"]) <= TAG_FRAME_PT / 2 and all(x is w for x in popen.words_inside(self.boxes, big)):
            return big
        for layer in sorted({str(d.get("layer") or "") for d in self.page.drawings
                             if d.get("rect") and not d.get("filled") and 4 <= len(d.get("items") or ()) <= 12 and _holds(d["rect"], (p["x"], p["y"]))}):
            o = popen._round_word(popen._stroke_outlines_on(self.page, layer), p["x"], p["y"], w[3] - w[1], w[4] - w[2])
            if o:
                return o
        return None

    def as_tag(self, p: Dict[str, Any]) -> Dict[str, Any]:
        o, w = self.outline(p), p["word"]
        b = tuple(o["rect"]) if o else (w[1], w[2], w[3], w[4])
        return {"text": p["text"], "x": (b[0] + b[2]) / 2, "y": (b[1] + b[3]) / 2, "box": b}

    def _in_a_line(self, p: Dict[str, Any]) -> Optional[str]:
        """A word of a longer line ("HOUSE TYPE B"): the next word goes on from it, as tall and on the same line."""
        w = p["word"]
        up = pts.turned(w[5])
        lo, hi, a, b = (2, 4, 1, 3) if up else (1, 3, 2, 4)     # (along the line, across it)
        tall = w[b] - w[a]
        for o in self.boxes:
            if o is w or tall <= 0 or pts.turned(o[5]) != up or not re.search(r"[A-Za-z0-9]", str(o[0])):
                continue
            # (a line on the slant comes as pieces, each in a level box: the next one's stands across this one's corner)
            off = [abs((o[k] + o[k + 2]) - (w[k] + w[k + 2])) / 2 for k in (1, 2)]
            if re.fullmatch(r"[A-Z]+", str(o[0])) and abs((o[b] - o[a]) - tall) <= AS_TALL * tall and min(off) >= 0.2 * tall \
                    and all(d < (o[k + 2] - o[k] + w[k + 2] - w[k]) / 2 for d, k in zip(off, (1, 2))):
                return str(o[0])
            if abs(o[a] - w[a]) <= AS_TALL * tall and abs(o[b] - w[b]) <= AS_TALL * tall \
                    and -0.1 * tall <= max(o[lo] - w[hi], w[lo] - o[hi]) <= WORD_GAP * tall:
                return str(o[0])
        return None

    def _of_a_length(self, p: Dict[str, Any]) -> bool:
        """The foot of a fraction (19'-0 1/2"): a digit whose box lies partly in that of the feet and inches it ends."""
        w = p["word"]
        return bool(re.fullmatch(r"\d{1,2}", p["text"])) and any(
            o is not w and pts.turned(o[5]) == pts.turned(w[5]) and re.fullmatch(r"\d{1,3}'-?\d{1,4}\"?", str(o[0]).replace(" ", ""))
            and min(o[3], w[3]) > max(o[1], w[1]) and min(o[4], w[4]) > max(o[2], w[2]) for o in self.boxes)

    def _explained(self, i: int) -> bool:
        """The row of a legend that says what a door's tag looks like: right beside the text, DOOR TAG is written."""
        w = self.printed[i]["word"]
        tall = w[4] - w[2]
        row = sorted((o for o in self.boxes if o is not w and 0 <= o[1] - w[3] <= 12 * tall
                      and abs((o[2] + o[4]) - (w[2] + w[4])) <= tall), key=lambda o: o[1])
        said = " ".join(str(o[0]).upper() for o in row[:2])
        return bool(re.match(r"DOORS? (?:TAGS?|TYPES?|MARKS?|NUMBERS?|NOS?\.?|SYMBOLS?|DESIGNATIONS?)\b", said))

    def _of_walls(self) -> set:
        """The places with a line that ends in a wall or runs through it."""
        if self._walls is None:
            its = [i for i, p in enumerate(self.printed) if self.outline(p)] if self.ppi else []
            odd = [i for i in its if self.look(i) not in self.theirs]
            self._walls = {some[j] for some, beside in ((its, False), (odd, True)) if some
                           for j in dl.led_to_a_wall(self.page, self.found, [self.as_tag(self.printed[i]) for i in some], self.ppi, beside)}
            for look in {self.look(i) for i in self._walls} - self.theirs:      # (and the rest of an outline most of which is the walls')
                its = [i for i in odd if self.look(i) == look]
                if (n := sum(i in self._walls for i in its)) >= 3 and 2 * n >= len(its):
                    self._walls |= set(its) - self.led      # (but not one whose line runs to a door)
        return self._walls

    def of_doors(self, counted: Sequence[int], led: Sequence[int] = ()) -> set:
        """The outlines the doors' tags are drawn in: those of the `counted` places, and one that stands on doors, or runs lines to
        them (`led`), two or more times and as often as not."""
        self.led = set(led)
        self.theirs = {self.look(i) for i in counted}
        every = range(len(self.printed))
        for look in {self.look(i) for i in every} - self.theirs:
            its = [i for i in every if self.look(i) == look]
            n = sum(i in led or bool(self.ppi) and any(dl.on_the_door(o, self.at(i), self.ppi) for o in self.found) for i in its)
            if n >= 2 and 2 * n >= len(its):
                self.theirs.add(look)
        return self.theirs

    def at(self, i: int) -> Tuple[float, float]:
        return self.printed[i]["x"], self.printed[i]["y"]

    def _in_the_tag_of(self, i: int) -> Optional[str]:
        """The counted mark in whose own frame this text stands: a hardware set under a door's mark."""
        for o in popen._closed_outlines(self.page):
            r = o["rect"]
            if max(r[2] - r[0], r[3] - r[1]) > TAG_FRAME_PT or not _holds(r, self.at(i)):
                continue
            its = [j for j in self.counted if j != i and _holds(r, self.at(j))]
            if len(its) == 1:
                return self.printed[its[0]]["text"]
        return None

    def _on_a_grid_line(self, i: int) -> bool:
        """A line of many short pieces (a grid line's dashes) starts at the outline, points at its middle, and runs on far."""
        o = self.outline(self.printed[i])
        if not o or not self.ppi:
            return False
        if self._strokes is None:
            self._strokes = [(a[0], a[1], b[0], b[1]) for a, b in dl._segments([d for d in self.page.drawings if not d.get("filled")])]
        r = o["rect"]
        c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        for a in self._strokes:
            for p, q in ((a[:2], a[2:]), (a[2:], a[:2])):
                n = math.dist(p, q)
                if n < 1.0 or not _holds(r, p, GRID_START_PT) or _holds(r, q) or math.dist(q, c) <= math.dist(p, c):
                    continue
                u = ((q[0] - p[0]) / n, (q[1] - p[1]) / n)
                if abs((c[0] - p[0]) * u[1] - (c[1] - p[1]) * u[0]) > 1.0:
                    continue
                on = []
                for s in self._strokes:
                    if all(abs((s[k] - p[0]) * u[1] - (s[k + 1] - p[1]) * u[0]) <= 0.7 for k in (0, 2)):
                        t = sorted((s[k] - p[0]) * u[0] + (s[k + 1] - p[1]) * u[1] for k in (0, 2))
                        if t[1] > 0:
                            on.append(t)
                end, pieces = n, 1
                for lo, hi in sorted(on):
                    if lo > end + GRID_GAP_PT:
                        break
                    if hi > end:
                        pieces, end = pieces + (lo > end + 0.5), hi
                if pieces >= GRID_PIECES and end >= GRID_LONG_IN * self.ppi:
                    return True
        return False

    def _off(self, i: int) -> float:
        """How far the text at place `i` stands from the nearest thing drawn like a door (inches)."""
        return self._off_at(self.at(i))

    def _off_at(self, p: Sequence[float]) -> float:
        return min(dl._reach(o, (p[0], p[1]), self.ppi) for o in self.found) / self.ppi

    def _nowhere_near(self, i: int) -> bool:
        """Three facts, and not one: in an outline (or in none) that no door's tag has, further from every thing drawn like a door than
        the sheet's own door tags stand from theirs, and so is the end of every line that leaves it."""
        if not (self.ppi and self.found and self.theirs) or self.look(i) in self.theirs:
            return False
        if self._far is None:
            its = [d for d in map(self._off, self.counted) if d <= dl.TAG_REACH_IN]
            self._far = min(dl.TAG_REACH_IN, max(FAR_IN, 1.5 * max(its, default=dl.TAG_REACH_IN)))
        return self._off(i) > self._far and all(self._off_at(p) > self._far for p in dl.line_ends(self.page, self.as_tag(self.printed[i]), self.ppi))

    def is_another(self, i: int) -> Optional[str]:
        """The fact that makes the text at place `i` another thing's, or None."""
        p = self.printed[i]
        at, w, own = (p["x"], p["y"]), p["word"], self.outline(p)
        if pts.in_proven_region(w, self.regions):
            return "a table's row"
        odd = bool(self.theirs) and self.look(i) not in self.theirs
        if any(pds.named_there(self.boxes, b, entry=odd) for b in (w[1:5], *([own["rect"]] if own and odd else []))):
            return "a room's number"
        if not own and (more := self._in_a_line(p)):
            return f"a word of a line ({more})"
        if not own and self._of_a_length(p):
            return "a part of a length"
        if not own and p["text"] in _STATUS and re.fullmatch(r"[(\[]\s*\w\s*[)\]]", str(w[0]).strip()) \
                and any(q["text"] == p["text"] and str(q["word"][0]).strip() == q["text"] for q in self.printed):
            return "existing, new or relocated"
        if self._explained(i):
            return "a legend's sample"
        if self._other_leaf(i):
            return "the second leaf of a door that is counted"
        if of_window(self.tags, p["text"], at) or any(math.dist(at, q[:2]) <= pdl.SAME_TAG_PT for _m, q in self.others):
            return "another thing's tag"
        if any(_holds(s["box"], at) for s in self.grid) or self._on_a_grid_line(i):
            return "a grid line's bubble"
        if own:
            inside = [str(x[0]).strip().upper() for x in popen.words_inside(self.boxes, own) if x is not w]
            if any(_SHEET_NO.match(x) for x in inside):
                return "a detail's number"
        if i in self._of_walls():
            return "a wall's type"
        if (mark := self._in_the_tag_of(i)):
            return f"a part of the tag {mark}"
        if self._nowhere_near(i):
            return "in no door tag's outline, and at no door"
        return None

    def _other_leaf(self, i: int) -> bool:
        """A double door with its mark written over each leaf is one door: the reader gave it both texts, and the other is counted."""
        def its(k: int, o: Dict[str, Any]) -> bool:
            q = self.printed[k]
            return any(t["text"] == q["text"] and math.dist((t["x"], t["y"]), (q["x"], q["y"])) < pdl.SAME_TAG_PT for t in o["tags"])
        mark = self.printed[i]["text"]
        return any(o.get("n") == 2 and len(o["tags"]) == 2 and len(o["leaves"]) == 2 and all(lf.get("hinge") for lf in o["leaves"])
                   and its(i, o) and any(self.printed[k]["text"] == mark and its(k, o) for k in self.counted if k != i)
                   for o in self.found)

    def look(self, i: int) -> int:
        """The outline round place `i`, one number to one shape and size; -1 with none."""
        if not hasattr(self, "_looks"):
            shapes: List[Any] = []
            self._looks: List[int] = []
            for p in self.printed:
                z = self.outline(p)
                k = next((k for k, s in enumerate(shapes) if z and popen.same_shape(z["shape"], s)), None)
                if z and k is None:
                    shapes.append(z["shape"])
                    k = len(shapes) - 1
                self._looks.append(-1 if k is None else k)
        return self._looks[i]


def at_untagged_doors(page, doors_: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], marks: Sequence[str],
                      tags: Sequence[Dict[str, Any]], used: Sequence[Sequence[float]], ppi: float,
                      others: Sequence[Tuple[str, Sequence[float]]] = ()) -> List[Dict[str, Any]]:
    """A DOOR SAID TO HAVE NO TAG, WITH A LISTED MARK AT IT, has a tag that was not read: sets "text_marks" of each of `doors_` where
    a printed place that is in no tag that was read (`used`), and is no other thing's, stands on it, runs a leader to it, or stands
    nearest to it in the outline of the doors' tags with no wall between. The doors it was set at."""
    rest = [o for o in doors_ if not (o["tags"] or o.get("text_marks"))]
    printed = places(page, marks) if rest and marks else []
    if not printed:
        return []
    on = _Page(page, printed, tags, found, ppi, others)
    free = [i for i, p in enumerate(printed) if not any(math.dist((p["x"], p["y"]), u) < pdl.SAME_TAG_PT for u in used)]
    led = {free[j]: found[k] for j, k in dl.led(page, found, [on.as_tag(printed[i]) for i in free], ppi)}
    on.counted = [i for i in range(len(printed)) if i not in free]
    theirs = on.of_doors(on.counted, list(led))
    free = [i for i in free if not on.is_another(i)]
    walls = dl._walls_of(page, ppi)
    got = []

    def give(o: Dict[str, Any], i: int, sure: bool) -> None:
        o["text_marks"] = list(dict.fromkeys([*(o.get("text_marks") or ()), printed[i]["text"]]))
        if sure:
            o["mark_on_it"] = True
        if not any(o is q for q in got):
            got.append(o)
    for i in free:
        p, at = printed[i], (printed[i]["x"], printed[i]["y"])
        if i in led:
            if any(led[i] is o for o in rest):
                give(led[i], i, True)
            continue
        # (a plain number in an outline that is not the doors' may be a wall's, a window's or a note's)
        odd = on.look(i) >= 0 and on.look(i) not in theirs and not re.search(r"[A-Z]", p["text"])
        here = min(((dl._reach(o, at, ppi), k) for k, o in enumerate(rest) if dl.on_the_door(o, at, ppi)), default=None)
        if here and not odd:
            give(rest[here[1]], i, True)
            continue
        d, k = min((dl._reach(o, at, ppi), k) for k, o in enumerate(found))
        if d > dl.TAG_REACH_IN * ppi or not any(found[k] is o for o in rest) or dl.wall_between(at, found[k], walls, another=True):
            continue
        if on.look(i) in theirs and on.look(i) >= 0:
            give(found[k], i, False)
        else:                                               # (it may be this door's: the door is no sure door with no tag)
            found[k].setdefault("beside_mark", p["text"])
    return got


def tie(page, entries: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], ppi: Optional[float]) -> None:
    """What the line that leaves a counted mark says of it: "led", the doors it runs to; "to_wall", it ends in a wall, though a door stands
    right beside the place, and the mark is then no door's for sure."""
    its = [e for e in entries if e["row"][0] == "mark"]
    if not (its and found and ppi):
        return
    texts = [{"text": str(e["row"][1]), "x": e["at"][0], "y": e["at"][1], "box": e["box"]} for e in its]
    for j, i in dl.led(page, found, texts, ppi):
        its[j].setdefault("led", set()).add(i)
    for j in dl.led_to_a_wall(page, found, texts, ppi, beside=True):
        # (a tag drawn over a door has the door's own lines at it, and a fixture's; where no other mark stands on that door it is the door's)
        on = [o for o in found if dl.on_the_door(o, its[j]["at"], ppi)]
        lines = len(dl._leaves_tag(page, texts[j], ppi))
        if lines > 1:                                       # (one of its lines runs to a door, or a fixture's line crosses the door's own tag)
            d, i = min((dl._reach(o, its[j]["at"], ppi), i) for i, o in enumerate(found))
            if its[j].get("led") or all(e is its[j] or dl._reach(found[i], e["at"], ppi) > d for e in its) \
                    and pdl.stands_like_the_others(found, its[j]["at"], d, [e["at"] for e in its if e["row"] == its[j]["row"]], ppi):
                continue
        if not on or lines == 1 and all(
                any(e is not its[j] and dl.on_the_door(o, e["at"], ppi) for e in its) for o in on):
            its[j]["to_wall"] = True


def _overlap(a: Sequence[float], b: Sequence[float]) -> bool:
    """Two boxes that have a part in common."""
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


#: a door's tag stands no further from the wall its door is in than this (inches)
WALL_NEAR_IN = 60.0


def near_a_wall(page, places: Sequence[Sequence[float]], ppi: Optional[float]) -> int:
    """How many of `places` have a wall near them. All of them where the scale is not known."""
    if not ppi:
        return len(places)
    walls, r = dl._walls_of(page, ppi), WALL_NEAR_IN * ppi
    heavy = getattr(walls, "leaf_weight", 0.0)
    return sum(any(n >= 12.0 * ppi and (w == math.inf or w >= heavy) and dl._seg_dist(p, a, b) <= r for a, b, w, n in walls.near(p, r))
               for p in places)


def _strokes(page) -> List[Tuple[Tuple[float, float], Tuple[float, float], bool]]:
    """Every line the page draws, whatever its pen, but for text, dimensions and what is white: (from, to, it is a part of a curve)."""
    out = []
    for d in page.drawings:
        if dl.plw.is_no_leaf(d.get("layer")) or not dl._coloured(d.get("colour")):
            continue
        out += [(a, b, False) for a, b in dl._segments([d])]
        for it in d.get("items") or []:
            if it[0] == "c":
                p = [(float(q[0]), float(q[1])) for q in it[1:]]
                out += [(a, b, True) for a, b in zip(p, p[1:])]
    return out


def _drawn_in(strokes: Sequence[Tuple[Any, Any, bool]], e: Sequence[float], f: Sequence[float], ppi: float) -> bool:
    """Something is drawn in the opening from `e` to `f`: a line in the thickness of the wall between its ends; or a line about as long as
    the opening is wide, or a curve, that starts at one of its ends and stands off the wall; or a part of a swing about an end. An opening with nothing in it is no door."""
    wide, ends = math.dist(e, f), dl.SAME_PLACE_IN * ppi
    on: Dict[Any, int] = defaultdict(int)
    for a, b, curve in strokes:
        if min(math.dist(a, e), math.dist(a, f), math.dist(b, e), math.dist(b, f)) > 1.5 * wide + math.dist(a, b):
            continue
        k = int(math.dist(a, b) / (2.0 * ppi)) + 1
        its = [dl._along((a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k), e, f) for i in range(k + 1)]
        if any(0.1 * wide <= s <= 0.9 * wide and abs(off) <= dl.WALL_THICK_IN * ppi for s, off in its):
            return True
        if (curve or abs(math.dist(a, b) - wide) <= 0.15 * wide) and min(math.dist(p, q) for p in (a, b) for q in (e, f)) <= ends \
                and any(0.02 * wide <= s <= 0.98 * wide and abs(off) >= 2.0 * ppi for s, off in its):
            return True
        for q in (e, f):                                    # (a part of a swing about one of its ends: one curve, or some short lines)
            if all(abs(math.dist(p, q) - wide) <= (0.12 if curve else 0.06) * wide for p in (a, b)):
                on[q] += 4 if curve else 1
    return any(n >= 4 for n in on.values())


def widths_left(page, items: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], ppi: Optional[float],
                tags: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """THE SAME ACCOUNT FOR THE DOORS THAT ARE COUNTED BY THE WIDTH PRINTED AT THEM. For each such width of `items`, a line for the places
    that are left: a door's size printed as it is at those doors, that no opening that was read has; and a single leaf of that width that
    hangs at the end of a wall, where no opening was read. [{the line, "row": (leaves, width)}]"""
    rows = [(it["leaves"], it["width_in"]) for it in items if it.get("class") == "untagged" and it.get("counted")]
    if not (rows and ppi):
        return []
    sizes = pds.sheet_sizes(page, pts.word_frame(page)[0] or [])[0]
    at_doors = {tuple(p) for o in found for p in o.get("prints_at") or ()}
    counted = {tuple(p) for o in found if o.get("width_in") is not None for p in o.get("prints_at") or ()}

    def form(t: Dict[str, Any]) -> Tuple[str, int]:
        b = t["box"]
        return re.sub(r"\d", "9", t["text"].upper().replace(" ", "")), round(min(b[2] - b[0], b[3] - b[1]))
    # (feet and inches are a dimension's as well, and say nothing where no door is drawn)
    forms = {form(t) for t in sizes if tuple(t["at"]) in counted and (t["sure"] or re.search(r"\d{4}", t["text"]))}
    regions = pts.proven_schedule_regions(page)
    # (a door that was read, with no width settled, has a line of its own: the size at it is that door's)
    named = [o for o in found if o.get("width_in") is None and not o["tags"]]

    def of_named(t: Dict[str, Any]) -> bool:
        """It stands on such a door, or no door is nearer than one that is drawn as wide as it says."""
        near = min(found, key=lambda o: dl._at_door(o, t["at"], ppi))
        return any(dl.on_the_door(o, t["at"], ppi) for o in named) or any(o is near for o in named) and near.get("kind") is None \
            and dl._at_door(near, t["at"], ppi) <= 24.0 * ppi and abs(near["drawn_in"] - t["width"]) <= dl.AGREE_IN
    # (the same words printed over themselves are one print)
    over = [t for t in sizes if tuple(t["at"]) in at_doors]
    left = [t for t in sizes if tuple(t["at"]) not in at_doors and not t.get("room")
            and not any(u["text"] == t["text"] and _overlap(u["box"], t["box"]) for u in over) and not (named and of_named(t))
            and any(math.dist(f, form(t)[1:]) <= 1 and g == form(t)[0] for g, *f in forms)
            and not any(_holds(u.get("box"), t["at"], 2.0) for u in tags) and not pts.in_proven_region(("", *t["box"], "ltr"), regions)]
    walls = dl._walls_of(page, ppi)
    leaves_ = [*getattr(walls, "loose", ()), *(lf for o in found for lf in o["leaves"])]        # (a leaf's own lines are no wall)
    shut = [w for o in found for w in [*(o.get("doorways") or ()), o.get("hinges"), *map(dl._closed_line, o["leaves"])] if w]
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in shut]
    heavy = getattr(walls, "leaf_weight", 0.0)
    strokes = _strokes(page) if left or getattr(walls, "loose", ()) else []

    def opening(p: Sequence[float], wide: float, reach: float) -> bool:
        """Two wall ends as far apart as a door `wide` inches wide needs, one of them within `reach` inches of `p`, no wall from one to
        the other, something drawn between them, and no door that was read there."""
        far = (wide + reach + 8.0) * ppi
        near = [lf for lf in leaves_ if math.dist(lf["a"], p) <= far + 2 * lf["len"]]
        runs = [(a, b) for a, b, w, n in walls.near(p, far) if n >= 12.0 * ppi and (w == math.inf or w >= heavy)
                and not any(max(dl._seg_dist(a, lf["a"], lf["b"]), dl._seg_dist(b, lf["a"], lf["b"])) <= 2.2 * ppi for lf in near)]
        its = [e for s in runs for e in s if math.dist(p, e) <= far]
        return any(-2.0 <= math.dist(e, f) / ppi - wide <= 8.0
                   and not any(math.dist(m, ((e[0] + f[0]) / 2, (e[1] + f[1]) / 2)) <= 0.5 * wide * ppi for m in mids)
                   and not any(dl._seg_dist(e, *s) <= 1.0 * ppi and dl._seg_dist(f, *s) <= 1.0 * ppi for s in runs) and _drawn_in(strokes, e, f, ppi)
                   for e in its if math.dist(p, e) <= reach * ppi for f in its)
    bare = [lf for lf in getattr(walls, "loose", ()) if min(dl._opening_dist(o, ((lf["a"][0] + lf["b"][0]) / 2, (lf["a"][1] + lf["b"][1]) / 2))
                                                                  for o in found) > 12.0 * ppi] if found else []
    out = []
    for leaves, wide in rows:
        own = [t["at"] for t in left if ((t["n"] or 1, t["width"]) == (leaves, wide) or leaves == 2 and t["n"] is None and t["width"] == 2 * wide)
               and opening(t["at"], leaves * wide, leaves * wide + 24.0)]
        for lf in bare if leaves == 1 else ():
            if abs(wide - lf["len"] / ppi) <= dl.AGREE_IN and any(opening(p, wide, 7.0) for p in (lf["a"], lf["b"])) \
                    and not any(dl._seg_dist(t["at"], lf["a"], lf["b"]) <= dl.TEXT_REACH * lf["len"] for t in left):
                own.append(((lf["a"][0] + lf["b"][0]) / 2, (lf["a"][1] + lf["b"][1]) / 2))
        if own:
            n = len(own)
            out.append({"subject": "at a printed width", "class": "unread_door", "kind_of": "door", "count": n, "counted": False, "mark": None,
                        "places": [[round(p[0], 1), round(p[1], 1)] for p in own], "row": ("untagged", leaves, wide),
                        "detail": f"{n} door{'s have' if n > 1 else ' has'} no tag and {'are' if n > 1 else 'is'} not in this count: a door {wide:g}\" wide "
                                  f"is printed or drawn {'at each of these places' if n > 1 else 'at this place'}, and no opening with a door could be read there"})
    return out


def _named(printed: Sequence[Dict[str, Any]], open_: Sequence[int], items: Sequence[Dict[str, Any]], reach: float) -> set:
    """The places of `open_` that a line of the sheet names already. A line gives the place of the mark, or of the door it stands
    at (within `reach`); each place of a line speaks for one printed place, the nearest."""
    pairs, n = [], 0
    for it in items:
        words = {str(it.get("subject"))} | set(re.split(r" (?:or|and) |[\s/,]+", str(it.get("subject"))))
        for q in (it.get("places") or []) if not it.get("counted") else ():
            b, n = [float(v) for v in [*q, *q][:4]], n + 1
            for i in open_:
                p = printed[i]
                d = math.hypot(max(b[0] - p["x"], 0.0, p["x"] - b[2]), max(b[1] - p["y"], 0.0, p["y"] - b[3]))
                if p["text"] in words and d <= reach:
                    pairs.append((d, i, n))
    named, spoken = set(), set()
    for _d, i, k in sorted(pairs):
        if i not in named and k not in spoken:
            named.add(i)
            spoken.add(k)
    return named


def close(page, ledger: Dict[str, Any], items: List[Dict[str, Any]], printed: Sequence[Dict[str, Any]], taken: Dict[int, int],
          entries: Sequence[Dict[str, Any]], tags: Sequence[Dict[str, Any]], found: Sequence[Dict[str, Any]], ppi: Optional[float],
          refused: Sequence[str] = (), others: Sequence[Tuple[str, Sequence[float]]] = ()) -> List[Dict[str, Any]]:
    """The places that are in no state yet: each is named, and its mark's number on this sheet is a minimum. `taken`: the places
    that are counted (`one_place_each`); `refused`: the marks a line of their own says no number is given for."""
    counted = {str(e["row"][1]) for e in entries if e["row"][0] == "mark"}
    open_ = [i for i in range(len(printed)) if i not in taken and not (printed[i]["text"] in set(refused) - counted)]
    if not open_:
        return []
    named = _named(printed, open_, items, dl.TAG_REACH_IN * ppi if ppi else 40.0)
    on = _Page(page, printed, tags, found, ppi, others)
    led = [open_[j] for j, _k in dl.led(page, found, [on.as_tag(printed[i]) for i in open_], ppi)] if ppi else []
    on.counted = sorted(taken)
    on.of_doors(on.counted, led)
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for i in open_:
        if i not in named and not on.is_another(i):
            by[printed[i]["text"]].append(printed[i])
    out = []
    for mark, ps in sorted(by.items(), key=lambda kv: (len(kv[0]), kv[0])):
        n = len(ps)
        out.append({"subject": mark, "class": "tag_no_door", "kind_of": "door", "count": n, "counted": False, "mark": None,
                    "places": [[round(p["x"], 1), round(p["y"], 1)] for p in ps],
                    "detail": f"{mark} ({n}): {'this mark is' if n == 1 else 'these marks are'} printed on the plan, and whether "
                              f"{'it is a door tag' if n == 1 else 'they are door tags'} could not be settled, so "
                              f"{'it is' if n == 1 else 'they are'} not in the count. Check the plan there."})
    return out
