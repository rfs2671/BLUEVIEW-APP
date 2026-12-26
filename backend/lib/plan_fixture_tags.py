"""WHAT A PLUMBING SHEET LETTERS AT ITS FIXTURES: the tags (WC-1, LAV, BT) and the drain size its notes give for a tag.

    read(drawings, word_boxes) -> {"tags": [...], "sizes": [...], "hung": [...]}

A sheet prints its lettering as text, or draws it in strokes, letter by letter: both are read (lib.plan_stroke_text for the strokes). The vocabulary is
closed: a word that is not in it is no tag, and a size counts only when the note says SAN DROP, WASTE or the like right behind it and names the tag."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_fixture_shapes as F

#: the letters of a tag -> what it is
KINDS = {"WC": "toilet", "BT": "tub", "TUB": "tub", "SH": "shower", "SHR": "shower", "SHWR": "shower", "FD": "floor drain", "LAV": "lavatory", "LV": "lavatory", "KS": "sink", "SK": "sink", "SS": "sink",
         "MS": "sink", "LS": "sink", "LT": "sink", "UR": "urinal", "WM": "washer", "WD": "washer", "WMB": "washer"}
_TAG = re.compile(r"(W\.?C\.?|BT|TUB|SHWR|SHR|SH|F\.?D\.?|LAV|LV|KS|SK|SS|MS|LS|LT|UR|WMB|WM|W/?D)(?:-?(\d{1,2}[A-Z]?|\?))?-?")
#: a size and the word that makes it the drain's
_SIZE = re.compile(r"(\d{1,2}(?:[ \-]\d/\d)?|\d/\d)\s*(?:\"|”|''|INCH(?:ES)?|IN\.?)\s*(?:SANITARY|SAN\.?|SOIL|WASTE|DRAIN)\s*(?:DROP|WASTE|SOIL|DRAIN|OUTLET|BRANCH|PIPE|LINE|CONNECTION)?\b")
#: "3 SAN DROP", its inch mark not read
_BARE = re.compile(r"(?<![\d./-])(\d{1,2}|\d-\d/\d)\s*\??\s*(?:SANITARY|SAN\.?|SOIL|WASTE)\s*DROP\b")
_NAMED = re.compile(r"(?<![A-Z0-9])(WC|BT|SHWR|SHR|SH|FD|LAV|LV|KS|SK|SS|MS|LS|LT|UR|WMB|WM)-?(\d{1,2}[A-Z]?)?(?![A-Z0-9])")
#: a fixture by its name in a note
_BY_NAME = ((re.compile(r"\bWATER CLOSETS?\b|\bTOILETS?\b"), "toilet"), (re.compile(r"\bBATH ?TUBS?\b|\bTUBS?\b"), "tub"), (re.compile(r"\bSHOWERS?\b"), "shower"), (re.compile(r"\bFLOOR DRAINS?\b"), "floor drain"),
            (re.compile(r"\bLAVATOR(?:Y|IES)\b"), "lavatory"), (re.compile(r"\b(?:KITCHEN|SERVICE|SLOP|MOP|BAR|LAUNDRY) SINKS?\b"), "sink"))
_HUNG = re.compile(r"(?:WALL[ \-]?(?:HUNG|MOUNTED)|OFF[ \-]THE[ \-]FLOOR)[^.;]{0,60}?(?:WATER ?CLOSET|TOILET|\bW\.?C\.?\b)|(?:WATER ?CLOSETS?|TOILETS?|\bW\.?C\.?\b)[^.;]{0,60}?(?:WALL[ \-]?(?:HUNG|MOUNTED)|OFF[ \-]THE[ \-]FLOOR)")

#: lettering is drawn this high (points), and no word of it is longer
HIGH, LONG = (3.4, 13.0), 62.0
#: strokes of one word are no further apart than this (points)
GAP = 2.2
MOST_STROKES = 44

Word = Tuple[str, float, float, float, float]


def tag_of(text: str) -> Optional[Tuple[str, str, Optional[str]]]:
    """(what the fixture is, its letters, its number) of a word that is a fixture's tag; None for any other word. "?": a number that was not read."""
    m = _TAG.fullmatch(str(text or "").strip().upper().strip("()"))
    if not m:
        return None
    letters = re.sub(r"[./]", "", m.group(1))
    return KINDS[letters], letters, m.group(2)


@lru_cache(maxsize=20000)
def _said(shape: Tuple[Tuple[Tuple[float, float], ...], ...]) -> str:
    from lib import plan_stroke_text as T
    ls = T.lines([list(p) for p in shape])
    return T.read_line(ls[0]) if len(ls) == 1 else ""


def stroke_words(drawings: Sequence[dict]) -> List[Tuple[str, float, float, float, float, bool]]:
    """The words a sheet draws in strokes: [(text, x0, y0, x1, y1, whether it runs up the sheet)]. A character that is not read is "?"."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
    lines, pens = F.polylines(drawings, HIGH[1] + 1.0)
    if len(lines) < 2:
        return []
    lo, hi, pen = np.array([a.min(0) for a in lines]), np.array([a.max(0) for a in lines]), np.array(pens)
    pr = cKDTree((lo + hi) / 2).query_pairs(HIGH[1] + 1.0 + GAP, output_type="ndarray").reshape(-1, 2)
    a, b = pr[:, 0], pr[:, 1]
    ok = (pen[a] == pen[b]) & ((lo[a] - GAP <= hi[b]) & (lo[b] - GAP <= hi[a])).all(1)
    a, b, n = a[ok], b[ok], len(lines)
    k, lab = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n)), directed=False)
    order = np.argsort(lab, kind="stable")
    out = []
    for g in np.split(order, np.flatnonzero(np.diff(lab[order])) + 1):
        if not 2 <= len(g) <= MOST_STROKES:
            continue
        p0, p1 = lo[g].min(0), hi[g].max(0)
        w, h = (p1 - p0).tolist()
        if not HIGH[0] <= min(w, h) <= HIGH[1] or max(w, h) > LONG:
            continue
        for turned in ((False,) if w >= h else (True, False)):
            shape = tuple(tuple((round(float(x - p0[0]), 2), round(float(y - p0[1]), 2)) if not turned else (round(float(p1[1] - y), 2), round(float(x - p0[0]), 2)) for x, y in lines[i]) for i in g)
            t = _said(shape)
            if t and t.count("?") < len(t.replace(" ", "")) / 2:
                out.append((t, float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]), turned))
                break
    return out


def tags(words: Sequence[tuple]) -> List[Dict[str, Any]]:
    """The fixture tags among words (text, x0, y0, x1, y1, ...): one printed twice at one place is one."""
    out: List[Dict[str, Any]] = []
    for w in words:
        t = tag_of(w[0])
        if not t or not t[0]:
            continue
        at = [(w[1] + w[3]) / 2, (w[2] + w[4]) / 2]
        if any(o["letters"] == t[1] and abs(o["at"][0] - at[0]) <= 3.0 and abs(o["at"][1] - at[1]) <= 3.0 for o in out):
            continue
        out.append({"kind": t[0], "letters": t[1], "number": None if t[2] in (None, "?") else t[2], "at": at, "high": min(w[3] - w[1], w[4] - w[2])})
    return out


def paragraphs(words: Sequence[tuple]) -> List[str]:
    """The level words of a sheet as blocks of text: words side by side are a line, lines close under one another that begin at one edge are a block."""
    ws = sorted((w for w in words if w[3] - w[1] > 0 and not (len(w) > 5 and w[5] not in (False, "ltr"))), key=lambda w: (w[1], w[2]))
    rows: List[List[tuple]] = []
    by: Dict[int, List[int]] = {}                                   # rows by the height of their last word's middle, in steps of 4 pt
    for w in ws:
        cy, h = (w[2] + w[4]) / 2, w[4] - w[2]
        best = None
        for b in range(int((cy - 0.5 * h) // 4) - 1, int((cy + 0.5 * h) // 4) + 2):
            for i in by.get(b, ()):
                q = rows[i][-1]
                g = max(h, q[4] - q[2])
                if abs((q[2] + q[4]) / 2 - cy) <= 0.45 * g and -0.5 * h <= w[1] - q[3] <= 2.0 * g and (best is None or q[3] > rows[best][-1][3]):
                    best = i
        if best is None:
            best = len(rows)
            rows.append([])
        else:
            q = rows[best][-1]
            by[int((q[2] + q[4]) / 2 // 4)].remove(best)
        rows[best].append(w)
        by.setdefault(int(cy // 4), []).append(best)
    lines = sorted(((min(w[1] for w in r), float(np.median([w[2] for w in r])), float(np.median([w[4] - w[2] for w in r])), " ".join(str(w[0]) for w in r)) for r in rows), key=lambda v: (v[1], v[0]))
    blocks: List[List[Any]] = []
    for x, y, h, t in lines:
        b = next((b for b in reversed(blocks[-80:]) if abs(b[0] - x) <= 2.0 * h and 0 < y - b[1] <= 2.6 * h), None)
        if b is None:
            blocks.append([x, y, t])
        else:
            b[1], b[2] = y, b[2] + " " + t
    return [b[2] for b in blocks]


def sizes(texts: Sequence[str]) -> List[Dict[str, Any]]:
    """The drain sizes notes give for named fixtures: [{"kind", "tag": [letters, number | None] | None, "flush": "tank" | "valve" | None, "inches", "quote"}]. A block of notes is read note by
    note: a size belongs to the tags and the names of fixtures that follow it before the next size."""
    from lib import plan_sleeve_sizes as Z
    out: List[Dict[str, Any]] = []
    for t in texts:
        t = re.sub(r"\s+", " ", t.upper().replace("”", '"').replace("“", '"'))
        found = sorted(list(_SIZE.finditer(t)) + list(_BARE.finditer(t)), key=lambda m: m.start())
        for i, m in enumerate(found):
            v = Z.inches(re.sub(r"\s+", "-", m.group(1).strip()))
            if v not in Z.NOMINAL:
                continue
            part = t[m.start(): found[i + 1].start() if i + 1 < len(found) else min(len(t), m.start() + 400)]
            part = re.split(r"\bPROVIDE\b", part)[0]              # the next note
            tail, quote = part[m.end() - m.start():].replace("?", " "), re.sub(r"\s+", " ", part[:160].replace("?", " ")).strip()
            got = [(KINDS[n.group(1)], [n.group(1), n.group(2)]) for n in _NAMED.finditer(tail)]
            got += [(k, None) for rx, k in _BY_NAME if rx.search(tail) and not any(g[0] == k for g in got)]
            f = re.search(r"\bFLUSH(?:OMETER)? ?-?(TANK|VALVE)\b", tail)
            for k, tag in got:
                row = {"kind": k, "tag": tag, "flush": f.group(1).lower() if f and k == "toilet" else None, "inches": v, "quote": quote}
                if row not in out:
                    out.append(row)
    return out


def hung(texts: Sequence[str]) -> List[str]:
    """What the notes say of toilets that hang on the wall."""
    return [m.group(0)[:160] for t in texts for m in _HUNG.finditer(re.sub(r"\s+", " ", t.upper()))]


def read(drawings: Sequence[dict], boxes: Sequence[tuple]) -> Dict[str, Any]:
    drawn = stroke_words(drawings)
    printed = [tuple(b) for b in boxes]
    texts = paragraphs(drawn) + paragraphs(printed)
    return {"tags": tags(printed + drawn), "sizes": sizes(texts), "hung": hung(texts)}


__all__ = ["read", "tags", "tag_of", "stroke_words", "paragraphs", "sizes", "hung", "KINDS"]
