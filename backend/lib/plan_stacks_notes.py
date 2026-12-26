"""WHICH WAY A PIPE GOES, from the note its round tag prints beside it (4" UP, 3" DN, 2" UP&DN), when that note is drawn as strokes and not as text.

Only the note of the tag ITSELF is taken:
    its side    the side its own line does not leave from (the line would run through the lettering); a line that leaves at the top or the bottom of
                the circle leaves both sides open
    its reach   from the rim outward, as long as the lettering goes on: the next tag's note stands past a gap
and it is read word by word: a drafter's UP is the same strokes every time, so a set of 40 sheets costs one read for each different word, not one
for each note. No size is taken from it: an inch mark drawn as strokes reads as a 7 or a 99.

A long word that could not be read stands as UNREAD, so that nobody takes the UP beside it for the whole note."""
from __future__ import annotations

import logging
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

#: gaps in text heights: between the words of a note, between the rim and its first letter, and the gap at which the note is over
WORD_GAP, RIM_GAP, OVER_GAP = 0.55, 2.0, 1.7
#: different words read in one pass at most, the most frequent first; a note with a word past that is not read
MOST_WORDS = 240
#: two words are the same strokes when every point agrees within this much of the lettering's height
SAME = 0.10
#: words of fewer or more letters than this say no direction (UP, DN ... UP&DOWN) and are not read
LETTERS = (2, 9)
#: a word nobody could read is a word that may change the meaning when it has this many letters or more
LONG_WORD = 4
UNREAD = "UNREAD"


def own_sides(tag: dict, leaders: Sequence[dict]) -> Tuple[str, ...]:
    """The sides of the tag its own note can stand on: ("left",), ("right",) or both."""
    taken = set()
    for ld in leaders:
        path = ld.get("path") or []
        if len(path) < 2:
            continue
        a, b = path[0], path[1]
        if abs(a[1] - tag["y"]) <= 0.35 * tag["r"]:                # it leaves level with the middle: through the lettering's place
            taken.add("right" if (a[0] if abs(a[0] - tag["x"]) > 0.5 * tag["r"] else b[0]) > tag["x"] else "left")
    free = tuple(s for s in ("left", "right") if s not in taken)
    return free or ("left", "right")


def _box(pl):
    xs, ys = [p[0] for p in pl], [p[1] for p in pl]
    return min(xs), min(ys), max(xs), max(ys)


def _lines(polys: Sequence[Sequence[Tuple[float, float]]]) -> List[Tuple[float, list]]:
    """[(text height, strokes)]: the lines of lettering, top to bottom."""
    box = [_box(p) for p in polys]
    tall = max(b[3] - b[1] for b in box)
    if tall <= 0:
        return []
    bands: List[List[float]] = []
    for y0, y1 in sorted((b[1], b[3]) for b in box if b[3] - b[1] >= 0.6 * tall):
        if bands and y0 < bands[-1][1] - 0.4 * tall:
            bands[-1][1] = max(bands[-1][1], y1)
        else:
            bands.append([y0, y1])
    out: List[list] = [[] for _b in bands]
    for p, b in zip(polys, box):
        mid = (b[1] + b[3]) / 2
        k = min(range(len(bands)), key=lambda i: max(bands[i][0] - mid, mid - bands[i][1], 0.0))
        out[k].append(p)
    return [(b[1] - b[0], ps) for b, ps in zip(bands, out)]


def words_of(polys: Sequence[Sequence[Tuple[float, float]]], tag: dict, side: str) -> List[List[list]]:
    """The note on one side of a tag, from its rim outward: [line][word] -> strokes, as a person reads them."""
    out = []
    polys = [p for p in polys if len(p) >= 2]
    if not polys:
        return []
    order = {id(p): i for i, p in enumerate(polys)}                # as the file draws them: a word is then the same strokes on either side of a tag
    for h, line in _lines(polys):
        sg = 1.0 if side == "right" else -1.0
        near = lambda p: min(sg * (v[0] - tag["x"]) for v in p)
        far = lambda p: max(sg * (v[0] - tag["x"]) for v in p)
        words: List[list] = []
        reached = None
        for p in sorted(line, key=near):
            if reached is None:
                if near(p) - tag["r"] > RIM_GAP * h + tag["r"] * 0.5:
                    break
                words.append([p])
            elif near(p) - reached > OVER_GAP * h:
                break
            elif near(p) - reached > WORD_GAP * h:
                words.append([p])
            else:
                words[-1].append(p)
            reached = max(far(p), reached if reached is not None else far(p))
        if words:
            words = [sorted(w, key=lambda p: order[id(p)]) for w in words]
            out.append(words if side == "right" else words[::-1])
    return out


class Words:
    """The different words of a set. A word printed twice differs by the rounding of the file, so points are compared, not a rounded picture."""

    def __init__(self):
        self.seen: Counter = Counter()
        self.strokes: Dict[int, list] = {}
        self._like: Dict[tuple, List[Tuple[int, List[Tuple[float, float]]]]] = {}

    def put(self, word: Sequence[Sequence[Tuple[float, float]]]) -> int:
        x0, y0, _x1, y1 = _box([p for pl in word for p in pl])
        near = SAME * max(y1 - y0, 1e-6)
        flat = [(x - x0, y - y0) for pl in word for x, y in pl]
        same = self._like.setdefault(tuple(len(pl) for pl in word), [])
        for k, other in same:
            if all(abs(a[0] - b[0]) <= near and abs(a[1] - b[1]) <= near for a, b in zip(flat, other)):
                break
        else:
            k = len(self.strokes)
            self.strokes[k] = list(word)
            same.append((k, flat))
        self.seen[k] += 1
        return k


def read_notes(tags: Sequence[dict], reader: Callable[[bytes], list], workers: int = 1) -> None:
    """Sets tag["note"] = {"left" | "right": text} on every tag with a drawn note (`note_polys`) whose line reached a pipe. `reader` is the memo reader the
    tags are read with: one read for each different word of the set."""
    from lib import plan_stacks as S
    noted, different, skip = [], Words(), set()
    for t in tags:
        polys = t.pop("note_polys", None) or {}
        if not any(ld.get("stack") for ld in t.get("leaders") or []) or t.get("note_lines"):
            continue
        got = {}
        for side in own_sides(t, t["leaders"]):
            rows = []
            for words in words_of(polys.get(side) or [], t, side):
                keys = []
                for w in words:
                    n, k = len(S.characters(w)), different.put(w)
                    if not LETTERS[0] <= n <= LETTERS[1]:
                        skip.add(k)
                    keys.append((k, n))
                rows.append(keys)
            if rows:
                got[side] = rows
        if got:
            noted.append((t, got))
    if not noted:
        return
    text: Dict[Any, str] = {}
    most = [k for k, _n in different.seen.most_common() if k not in skip][:MOST_WORDS]
    pics = {k: S.note_image(different.strokes[k])[0] for k in most}
    if workers > 1 and hasattr(reader, "prefill"):
        reader.prefill(list(pics.values()), workers)
    for k, png in pics.items():
        try:
            text[k] = " ".join(str(q[2]) for q in sorted(reader(png), key=lambda q: q[0])).strip()
        except Exception as e:                                     # one word nobody could read is an unread word, never a lost sheet
            logger.warning("a note's word could not be read: %r", e)
    for t, got in noted:
        said = {}
        for side, rows in got.items():
            say = lambda k, n: text.get(k) or (UNREAD if n >= LONG_WORD else "?")
            said[side] = " ".join(say(k, n) for keys in rows for k, n in keys)
        t["note"] = said


__all__ = ["own_sides", "words_of", "read_notes", "UNREAD"]
