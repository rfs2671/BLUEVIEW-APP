"""LETTERING DRAWN AS STROKES, read by the shape of its strokes: the note beside a riser (1-1/2" DHW UP&DN), a size on a riser diagram.

A CAD drawing prints its simple stroke font as lines, not as text. The picture reader (OCR) sees the letters of such a note but takes the inch
mark for 17, 99 or 7J, so no size read that way was ever stored (lib.plan_stacks.stack_rows). Here each character's own strokes are held against
the strokes of the plain single-line alphabet such fonts are cut from (the Hershey simplex roman, in the public domain). A character is READ only
when one letter fits closely and every other letter fits clearly worse; otherwise it is "?" and whoever asked gets no size.

Pure numpy: strokes in, text out. Nothing here knows a project, a sheet or a pipe."""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

Poly = Sequence[Tuple[float, float]]

#: the alphabet: strokes as "x,y ..." on a 21-high cell, y up; strokes parted by |
_FONT = {
    "0": "9,21 6,20 4,17 3,12 3,9 4,4 6,1 9,0 11,0 14,1 16,4 17,9 17,12 16,17 14,20 11,21 9,21",
    "1": "6,17 8,18 11,21 11,0",
    "2": "4,16 4,17 5,19 6,20 8,21 12,21 14,20 15,19 16,17 16,15 15,13 13,10 3,0 17,0",
    "3": "5,21 16,21 10,13 13,13 15,12 16,11 17,8 17,6 16,3 14,1 11,0 8,0 5,1 4,2 3,4",
    "4": "13,21 3,7 18,7|13,21 13,0",
    "5": "15,21 5,21 4,12 5,13 8,14 11,14 14,13 16,11 17,8 17,6 16,3 14,1 11,0 8,0 5,1 4,2 3,4",
    "6": "16,18 15,20 12,21 10,21 7,20 5,17 4,12 4,7 5,3 7,1 10,0 11,0 14,1 16,3 17,6 17,7 16,10 14,12 11,13 10,13 7,12 5,10 4,7",
    "7": "17,21 7,0|3,21 17,21",
    "8": "8,21 5,20 4,18 4,16 5,14 7,13 11,12 14,11 16,9 17,7 17,4 16,2 15,1 12,0 8,0 5,1 4,2 3,4 3,7 4,9 6,11 9,12 13,13 15,14 16,16 16,18 15,20 12,21 8,21",
    "9": "16,14 15,11 13,9 10,8 9,8 6,9 4,11 3,14 3,15 4,18 6,20 9,21 10,21 13,20 15,18 16,14 16,9 15,4 13,1 10,0 8,0 5,1 4,3",
    "A": "9,21 1,0|9,21 17,0|4,7 14,7",
    "B": "4,21 4,0|4,21 13,21 16,20 17,19 18,17 18,15 17,13 16,12 13,11|4,11 13,11 16,10 17,9 18,7 18,4 17,2 16,1 13,0 4,0",
    "C": "18,16 17,18 15,20 13,21 9,21 7,20 5,18 4,16 3,13 3,8 4,5 5,3 7,1 9,0 13,0 15,1 17,3 18,5",
    "D": "4,21 4,0|4,21 11,21 14,20 16,18 17,16 18,13 18,8 17,5 16,3 14,1 11,0 4,0",
    "E": "4,21 4,0|4,21 17,21|4,11 12,11|4,0 17,0",
    "F": "4,21 4,0|4,21 17,21|4,11 12,11",
    "G": "18,16 17,18 15,20 13,21 9,21 7,20 5,18 4,16 3,13 3,8 4,5 5,3 7,1 9,0 13,0 15,1 17,3 18,5 18,8|13,8 18,8",
    "H": "4,21 4,0|18,21 18,0|4,11 18,11",
    "J": "12,21 12,5 11,2 10,1 8,0 6,0 4,1 3,2 2,5 2,7",
    "K": "4,21 4,0|18,21 4,7|9,12 18,0",
    "L": "4,21 4,0|4,0 16,0",
    "M": "4,21 4,0|4,21 12,0|20,21 12,0|20,21 20,0",
    "N": "4,21 4,0|4,21 18,0|18,21 18,0",
    "O": "9,21 7,20 5,18 4,16 3,13 3,8 4,5 5,3 7,1 9,0 13,0 15,1 17,3 18,5 19,8 19,13 18,16 17,18 15,20 13,21 9,21",
    "P": "4,21 4,0|4,21 13,21 16,20 17,19 18,17 18,14 17,12 16,11 13,10 4,10",
    "Q": "9,21 7,20 5,18 4,16 3,13 3,8 4,5 5,3 7,1 9,0 13,0 15,1 17,3 18,5 19,8 19,13 18,16 17,18 15,20 13,21 9,21|12,4 18,-2",
    "R": "4,21 4,0|4,21 13,21 16,20 17,19 18,17 18,15 17,13 16,12 13,11 4,11|11,11 18,0",
    "S": "17,18 15,20 12,21 8,21 5,20 3,18 3,16 4,14 5,13 7,12 13,10 15,9 16,8 17,6 17,3 15,1 12,0 8,0 5,1 3,3",
    "T": "8,21 8,0|1,21 15,21",
    "U": "4,21 4,6 5,3 7,1 10,0 12,0 15,1 17,3 18,6 18,21",
    "V": "1,21 9,0|17,21 9,0",
    "W": "2,21 7,0|12,21 7,0|12,21 17,0|22,21 17,0",
    "X": "3,21 17,0|17,21 3,0",
    "Y": "1,21 9,11 9,0|17,21 9,11",
    "Z": "17,21 3,0|3,21 17,21|3,0 17,0",
    "&": "23,12 23,13 22,14 21,14 20,13 19,11 17,6 15,3 13,1 11,0 7,0 5,1 4,2 3,4 3,6 4,8 5,9 12,13 13,14 14,16 14,18 13,20 11,21 9,20 8,18 8,16 9,13 "
         "11,10 16,3 18,1 20,0 22,0 23,1 23,2",
}
#: letters one shape apart that a stroke font draws the same: what stands beside decides (`_settle`)
_TWINS = {frozenset("0O"), frozenset("OQ"), frozenset("0Q"), frozenset("0D"), frozenset("OD")}

#: a character's strokes lie this near the letter's (share of its height, mean of both ways) to be that letter, and every other letter at least
#: APART times as far
NEAR, APART = 0.055, 1.35
#: characters of one line are parted by a gap; strokes nearer than this share of the lettering height sideways are one character
JOIN = 0.035
#: an inch or foot mark hangs from the top and is no taller than this share of the lettering; a dash stands in its middle band
MARK_TALL, LINE_APART = 0.5, 0.35


def _sample(polys: Sequence[Poly], step: float) -> np.ndarray:
    out: List[Tuple[float, float]] = []
    for pl in polys:
        for (x0, y0), (x1, y1) in zip(pl, pl[1:]):
            n = max(1, int(math.dist((x0, y0), (x1, y1)) / step))
            out += [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n + 1)]
        if len(pl) == 1:
            out.append(tuple(pl[0]))
    return np.array(out, dtype=float).reshape(-1, 2)


def box(polys: Sequence[Poly]) -> Tuple[float, float, float, float]:
    xs, ys = [p[0] for pl in polys for p in pl], [p[1] for pl in polys for p in pl]
    return min(xs), min(ys), max(xs), max(ys)


def _unit(polys: Sequence[Poly]) -> Tuple[np.ndarray, float]:
    """(the strokes sampled in a cell 1 high and 0.7 wide, width over height)."""
    x0, y0, x1, y1 = box(polys)
    h, w = max(y1 - y0, 1e-6), max(x1 - x0, 1e-6)
    p = _sample([[((x - x0) / w * 0.7, (y - y0) / h) for x, y in pl] for pl in polys], 0.04)
    return p, w / h


@lru_cache(maxsize=1)
def _letters() -> Dict[str, Tuple[np.ndarray, float]]:
    out = {}
    for ch, s in _FONT.items():
        polys = [[(float(a), 21.0 - float(b)) for a, b in (q.split(",") for q in st.split())] for st in s.split("|")]
        out[ch] = _unit(polys)
    return out


def _far(a: np.ndarray, b: np.ndarray) -> float:
    d = np.hypot(a[:, None, 0] - b[None, :, 0], a[:, None, 1] - b[None, :, 1])
    return float((d.min(1).mean() + d.min(0).mean()) / 2)


def _far_all(p: np.ndarray, near: Sequence[Tuple[str, np.ndarray]]) -> Dict[str, float]:
    """_far of one character to each of these letters, in one go."""
    q = np.concatenate([x for _ch, x in near])
    n = np.array([len(x) for _ch, x in near])
    at = np.concatenate([[0], np.cumsum(n)[:-1]])
    d = np.hypot(p[:, None, 0] - q[None, :, 0], p[:, None, 1] - q[None, :, 1])
    there, back = np.minimum.reduceat(d, at, axis=1).mean(0), np.add.reduceat(d.min(0), at) / n
    return {ch: float((a + b) / 2) for (ch, _x), a, b in zip(near, there, back)}


@lru_cache(maxsize=256)
def _points(letters: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The strokes of these letters one after another, in short numbers: (their points, where each begins, how many each has)."""
    q = [_letters()[ch][0] for ch in letters]
    n = np.array([len(x) for x in q])
    return np.concatenate(q).astype(np.float32).T, np.concatenate([[0], np.cumsum(n)[:-1]]), n


def _about(p: np.ndarray, letters: str) -> List[float]:
    """_far_all to within ROUGH, at a tenth of the work: squares in short numbers, and a root only of the least of them."""
    (qx, qy), at, n = _points(letters)
    there, back = [], np.full(len(qx), np.inf, dtype=np.float32)
    for k in range(0, len(p), 12):                      # a dozen points at a time stay in the processor's cache
        x, y = p[k:k + 12].astype(np.float32).T
        dx, dy = x[:, None] - qx, y[:, None] - qy
        dx *= dx
        dy *= dy
        dx += dy
        there.append(np.minimum.reduceat(dx, at, axis=1))
        np.minimum(back, dx.min(0), out=back)
    there = np.sqrt(np.concatenate(there)).mean(0, dtype=float)
    return ((there + np.add.reduceat(np.sqrt(back).astype(float), at) / n) / 2).tolist()


#: what _about may be off: both drawings lie in a cell 1 high, where short numbers are good to a millionth
ROUGH = 1e-5


def _told(far: Dict[str, float]) -> Tuple[bool, Optional[str]]:
    """(whether _about's distances are enough to say what `letter` says, what it says)."""
    best = min(far, key=far.get)
    d = far[best]
    if d > NEAR + ROUGH:
        return True, None
    if sum(v <= d + 2 * ROUGH for v in far.values()) > 1:       # which of them is nearest is not told
        return False, None
    sure, limit = d <= NEAR - ROUGH, APART * d + 0.004
    for ch, v in far.items():
        if ch == best:
            continue
        if v < limit + 3 * ROUGH and frozenset((ch, best)) not in _TWINS:
            if sure and v < limit - 3 * ROUGH:
                return True, None
            sure = False
    return sure, best if sure else None


def letter(polys: Sequence[Poly], only: Optional[str] = None) -> Tuple[Optional[str], Dict[str, float]]:
    """(the letter, {letter: how far, to ROUGH}) for one full-height character; None when none fits, or two fit alike."""
    x0, y0, x1, y1 = box(polys)
    h, w = y1 - y0, x1 - x0
    if h <= 0:
        return None, {}
    if w <= 0.12 * h:                                   # one upright: a 1 or an I, which the word around it settles
        return "1", {"1": 0.0}
    p, ratio = _unit(polys)
    near = [(ch, q) for ch, (q, r) in _letters().items() if not (only and ch not in only or not 0.5 <= ratio / r <= 1.75)]
    if not near:
        return None, {}
    far = dict(zip([ch for ch, _q in near], _about(p, "".join(ch for ch, _q in near))))
    told, says = _told(far)
    if told:
        return says, far
    far = _far_all(p, near)                             # too near a limit for short numbers
    best = min(far, key=far.get)
    if far[best] > NEAR:
        return None, far
    for ch, d in far.items():
        if ch != best and d < APART * far[best] + 0.004 and frozenset((ch, best)) not in _TWINS:
            return None, far
    return best, far


def joined(polys: Sequence[Poly], touch: float = 0.12) -> List[List[Poly]]:
    """The strokes as connected pieces: a drawing may keep a letter as one line or as a dozen, end to end. Strokes whose ends meet, or whose end
    stands on the other's line, are one piece."""
    n = len(polys)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    bx = [box([pl]) for pl in polys]
    order = sorted(range(n), key=lambda i: bx[i][0])
    for k, i in enumerate(order):
        for j in order[k + 1:]:
            if bx[j][0] > bx[i][2] + touch:
                break
            if bx[j][1] > bx[i][3] + touch or bx[i][1] > bx[j][3] + touch or find(i) == find(j):
                continue
            if any(_seg_far(e, polys[b]) <= touch for a, b in ((i, j), (j, i)) for e in (polys[a][0], polys[a][-1])):
                parent[find(i)] = find(j)
    out: Dict[int, List[Poly]] = {}
    for i in range(n):
        out.setdefault(find(i), []).append(polys[i])
    return list(out.values())


def _seg_far(p, pl: Poly) -> float:
    best = math.inf
    for (x0, y0), (x1, y1) in zip(pl, pl[1:]) if len(pl) > 1 else [(pl[0], pl[0])]:
        dx, dy = x1 - x0, y1 - y0
        t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - x0) * dx + (p[1] - y0) * dy) / (dx * dx + dy * dy)))
        best = min(best, math.hypot(x0 + t * dx - p[0], y0 + t * dy - p[1]))
    return best


def lines(polys: Sequence[Poly]) -> List[List[List[Poly]]]:
    """The strokes of a block of lettering as its lines, top to bottom, each a list of connected pieces. The lettering is as high as most of its
    larger pieces."""
    pieces = joined([pl for pl in polys if pl])
    if not pieces:
        return []
    bx = [box(p) for p in pieces]
    h = float(np.percentile([b[3] - b[1] for b in bx], 75)) or 1.0
    rows: List[List[Tuple[float, float]]] = []
    for b in sorted((b for b in bx if 0.7 * h <= b[3] - b[1] <= 1.6 * h), key=lambda b: b[1] + b[3]):
        if rows and (b[1] + b[3]) / 2 - sum(rows[-1][-1]) / 2 <= LINE_APART * h:
            rows[-1].append((b[1], b[3]))
        else:
            rows.append([(b[1], b[3])])
    mids = [sum(a + b for a, b in r) / 2 / len(r) for r in rows]
    if not mids:
        return [pieces]
    out: List[List[List[Poly]]] = [[] for _ in mids]
    full = [[b for b in bx if 0.7 * h <= b[3] - b[1] <= 1.6 * h and min(range(len(mids)), key=lambda i: abs(mids[i] - (b[1] + b[3]) / 2)) == k] for k in range(len(mids))]
    for b, p in zip(bx, pieces):
        c = (b[1] + b[3]) / 2
        k = min(range(len(mids)), key=lambda i: abs(mids[i] - c))
        if b[3] - b[1] < 0.7 * h and len(mids) > 1:
            # a mark (an inch sign, a dash) between two lines is of the line whose lettering it stands beside, not of one that begins farther on
            can = [i for i in range(len(mids)) if abs(mids[i] - c) <= 0.85 * h]
            gap = {i: min((max(q[0] - b[2], b[0] - q[2], 0.0) for q in full[i]), default=9e9) for i in can}
            near = [i for i in can if gap[i] <= min(gap.values()) + h]
            k = min(near, key=lambda i: abs(mids[i] - c)) if near else k
        if abs(mids[k] - c) <= 0.85 * h:
            out[k].append(p)
    return [r for r in out if r]


def _apart(pieces: Sequence[Sequence[Poly]], gap: float) -> List[List[List[Poly]]]:
    """Pieces that stand over each other, or closer sideways than `gap`, together; left to right."""
    items = sorted(pieces, key=lambda p: box(p)[0])
    out: List[List[List[Poly]]] = []
    hi = None
    for p in items:
        x0, _y0, x1, _y1 = box(p)
        if out and x0 <= hi + gap:
            out[-1].append(list(p))
            hi = max(hi, x1)
        else:
            out.append([list(p)])
            hi = x1
    return out


def _straight(pl: Poly) -> bool:
    return len(pl) >= 2 and max(_seg_far(p, (pl[0], pl[-1])) for p in pl) <= 0.02 * max(math.dist(pl[0], pl[-1]), 1e-6)


def _flat(pieces: Sequence[Sequence[Poly]]) -> List[Poly]:
    return [pl for p in pieces for pl in p]


def read_line(pieces: Sequence[Sequence[Poly]]) -> str:
    """One line of stroke lettering as text: letters, digits, ", -, / and & ; "?" for a character that is not read; a space for a wide gap. A
    fraction drawn one figure over the other is given as " 1/2"."""
    if not pieces:
        return ""
    top, bot = _band(pieces)
    h = bot - top
    if h <= 0:
        return ""
    chars = _apart(pieces, JOIN * h)
    out: List[str] = []
    prev = None
    k = 0
    while k < len(chars):
        parts = chars[k]
        ch = _flat(parts)
        x0, y0, x1, y1 = box(ch)
        if prev is not None and x0 - prev > 0.55 * h:
            out.append(" ")
        got = None
        tall, wide = y1 - y0, x1 - x0
        if tall <= MARK_TALL * h and y1 <= top + 0.62 * h and wide <= 0.6 * h and tall >= 0.08 * h and y0 <= top + 0.25 * h:
            # small and hung from the top: an inch mark is two of them (one box when they touch sideways), a foot mark one
            if len(parts) == 1 and k + 1 < len(chars):
                nx = box(_flat(chars[k + 1]))
                if nx[3] - nx[1] <= MARK_TALL * h and nx[1] <= top + 0.25 * h and nx[0] - x1 <= 0.35 * h:
                    got, x1, k = '"', nx[2], k + 1
            if got is None:
                got = '"' if len(parts) == 2 else "'" if len(parts) == 1 else "?"
        elif tall <= 0.06 * h and wide >= 0.15 * h:
            got = "-" if top + 0.3 * h <= (y0 + y1) / 2 <= top + 0.75 * h else "?"
        elif tall <= 0.22 * h and y0 >= top + 0.75 * h:
            got = "." if wide <= 0.2 * h else "?"
        elif len(parts) == 1 and _slash(ch) and tall >= 0.75 * h:
            got = "/"
        elif tall >= 0.5 * h and _crossed_o(ch):
            got = "Ø"
        elif tall >= 0.7 * h:
            got = _stacked(parts, h) or letter(ch)[0] or "?"
        elif 0.4 * h <= tall and y1 >= bot - 0.12 * h and letter(ch)[0] == "X":
            got = "x"                                       # the small x between two figures: 16"x8"
        else:
            got = "?"
        out.append(got)
        prev = x1
        k += 1
    return _settle("".join(out))


def _slash(p: Sequence[Poly]) -> bool:
    """One slanted stroke rising to the right: the bar of a fraction, which may stand taller than the figures."""
    if len(p) != 1 or not _straight(p[0]):
        return False
    (ax, ay), (bx, by) = p[0][0], p[0][-1]
    return (bx - ax) * (by - ay) < 0 and abs(by - ay) > 0.8 * abs(bx - ax) > 0.15 * abs(by - ay)


def _crossed_o(p: Sequence[Poly]) -> bool:
    """The diameter sign: a ring with one slanted stroke through its middle, at least as long as the ring is high."""
    for k, pl in enumerate(p):
        rest = [q for i, q in enumerate(p) if i != k]
        if not rest or not _slash([pl]):
            continue
        a, b = box(rest), box([pl])
        w, h = a[2] - a[0], a[3] - a[1]
        if h > 0 and w >= 0.5 * h and b[3] - b[1] >= 0.95 * h and abs(a[0] + a[2] - b[0] - b[2]) <= 0.3 * w and abs(a[1] + a[3] - b[1] - b[3]) <= 0.3 * h and letter(rest)[0] in ("O", "0", "Q", "D"):
            return letter(rest, "OD0")[0] != "D"
    return False


def _band(pieces: Sequence[Sequence[Poly]]) -> Tuple[float, float]:
    """The top and the foot of the line's full-height characters."""
    bx = [box(p) for p in pieces if not _slash(p)] or [box(p) for p in pieces]
    h = max(b[3] - b[1] for b in bx)
    tall = [b for b in bx if b[3] - b[1] >= 0.75 * h]
    return float(np.median([b[1] for b in tall])), float(np.median([b[3] for b in tall]))


def _stacked(parts: Sequence[Sequence[Poly]], h: float) -> Optional[str]:
    """ " 1/2" for a fraction drawn as a small figure, a stroke, and a small figure (set over each other or on a slant); else None."""
    bars = [p for p in parts if len(p) == 1 and _straight(p[0]) and abs(p[0][0][0] - p[0][-1][0]) >= 0.25 * h]
    for bar in bars:
        rest = [pl for p in parts if p is not bar for pl in p]
        (ax, ay), (bx, by) = sorted((bar[0][0], bar[0][-1]))
        if bx - ax <= 0:
            continue

        def over(pl):
            x, y = np.mean([p[0] for p in pl]), np.mean([p[1] for p in pl])
            return y < ay + (by - ay) * (x - ax) / (bx - ax)
        up, dn = [pl for pl in rest if over(pl)], [pl for pl in rest if not over(pl)]
        if not up or not dn:
            continue
        hu, hd = box(up)[3] - box(up)[1], box(dn)[3] - box(dn)[1]
        if not (0.25 * h <= hu <= 0.75 * h and 0.25 * h <= hd <= 0.75 * h):
            continue
        a, b = letter(up, "123456789")[0], letter(dn, "123456789")[0]
        if a and b and int(a) < int(b):
            return f" {a}/{b}"
    return None


def _settle(text: str) -> str:
    """1 and I, 0 and O: figures among figures and before an inch mark, letters among letters."""
    s = list(text)
    for i, c in enumerate(s):
        near = [x for x in (s[i - 1] if i else " ", s[i + 1] if i + 1 < len(s) else " ") if x != " "]
        letters = any(x.isalpha() for x in near) and not any(x.isdigit() or x in "\"/-" for x in near)
        if c == "1" and letters:
            s[i] = "I"
        elif c in "OQ" and near and all(x.isdigit() or x in "\"/-" for x in near):
            s[i] = "0"
        elif c == "0" and letters:
            s[i] = "O"
    return "".join(s)


#: lettering farther apart sideways than this (of its height) is another note
BLOCK_GAP = 1.7


def blocks(polys: Sequence[Poly]) -> List[Tuple[Tuple[float, float, float, float], List[str]]]:
    """[(box, its lines)], left to right: the lettering cut into blocks that stand clear of each other sideways. A block in which nothing is read
    (a leader's dash, a piece of a symbol, letters cut off by the edge) is left out."""
    rows = lines(polys)
    tall = [b[3] - b[1] for r in rows for b in map(box, r)]
    if not tall:
        return []
    h = float(np.percentile(tall, 75)) or 1.0
    cols: List[List[float]] = []
    for x0, x1 in sorted((box(p)[0], box(p)[2]) for r in rows for p in r):
        if cols and x0 <= cols[-1][1] + BLOCK_GAP * h:
            cols[-1][1] = max(cols[-1][1], x1)
        else:
            cols.append([x0, x1])
    out = []
    for c0, c1 in cols:
        # the lines again from this block's own strokes: a neighbour's lettering, a little higher or lower, bent them
        mine = lines([pl for pl in polys if c0 <= box([pl])[0] and box([pl])[2] <= c1])
        text = [t for t in (read_line(r).strip() for r in mine) if t]
        if sum(ch.isalnum() for t in text for ch in t) >= 2:
            out.append((box([pl for r in mine for p in r for pl in p]), text))
    return out


def read_block(polys: Sequence[Poly]) -> List[str]:
    """Every line of a block of stroke lettering, top to bottom."""
    return [t for t in (read_line(r).strip() for r in lines(polys)) if t]


__all__ = ["letter", "lines", "read_line", "read_block", "blocks", "box"]
