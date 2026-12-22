"""Reading text a drawing has OUTLINED: every letter is drawn as strokes and the sheet's text layer holds nothing.

WHY THIS EXISTS
===============
A structural plan prints "SLAB THICKNESS AT FLOOR, U.O.N.: 8"" in its notes box. On many engineers' PDFs that box is drawn,
not typed: a plotter font, one set of strokes per letter. The text layer has no such words, the vision model reads them
from a picture (nothing catches a misread digit), and the floors that plan covers are asked as if the engineer had printed
nothing. This module reads the strokes themselves.

WHAT MAKES IT EXACT
===================
A plotter font draws a letter with the SAME strokes every time at a size: the same shapes, to the hundredth of a point,
wherever the letter is. So a glyph is described by its strokes measured from its own left edge and from the line's cap height,
rounded to a tenth of a point. Two glyphs are the same letter only when those descriptions are EQUAL - there is no score, no
threshold, no nearest match. A glyph that equals no template is "not read", never "probably an 8".

WHERE A TEMPLATE COMES FROM
===========================
A letter's name has to come from somewhere. It comes from rows of the SAME SET whose words are known from another reader
(the model's reading of a sheet's notes), aligned to the drawn rows glyph for glyph (the counts must be equal and the
alignment unique). A template is TRUSTED only when two DIFFERENT sheets name the same shape the same way and no sheet names
it otherwise. A reading made only of trusted templates is `exact`; one that rests on a template one sheet taught is returned
with exact=False (a picture-grade reading: it never settles a height alone).

This module is pure: strokes in, text out. Nothing here touches a database or a PDF; the caller supplies the strokes.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

#: two strokes of one letter touch, to this tolerance (points)
TOUCH_PT = 0.25
#: a glyph's strokes are compared rounded to this many points
GRID_PT = 0.1
#: a line is the glyphs whose vertical middle lies within this share of the glyph height of each other
LINE_BAND = 0.6
#: a gap wider than this many glyph heights is a space
SPACE_GAP = 0.25
#: a gap wider than this many glyph heights is a different field (a value column, not the same words)
FIELD_GAP = 3.0
#: a quote mark may be drawn as one stroke or as two ticks
TICK = "TICK"

Pt = Tuple[float, float]


def _box(pts: Sequence[Pt]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def strokes_of(objs: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Strokes from drawn objects ({pts: [(x, y)...]}, as lib.plan_glyphs.page_objects returns them)."""
    out = []
    for o in objs:
        pts = [(float(p[0]), float(p[1])) for p in (o.get("pts") or [])]
        if len(pts) >= 2:
            out.append({"pts": pts, "box": _box(pts)})
    return out


def _components(strokes: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    n = len(strokes)
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    order = sorted(range(n), key=lambda i: strokes[i]["box"][0])
    for ai, i in enumerate(order):
        a = strokes[i]["box"]
        for j in order[ai + 1:]:
            b = strokes[j]["box"]
            if b[0] > a[2] + TOUCH_PT:
                break
            if b[1] <= a[3] + TOUCH_PT and a[1] <= b[3] + TOUCH_PT and (_touch(strokes[i], strokes[j]) or _overlap(a, b)):
                ri, rj = find(i), find(j)
                if ri != rj:
                    parent[rj] = ri
    groups: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(strokes[i])
    return list(groups.values())


def _overlap(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> bool:
    """Two strokes drawn over one another's columns: a crossbar and the stem it crosses, the foot of an L. A plotter font's
    letters do not overlap their neighbours (the gap between letters is positive), so overlap in x is one letter."""
    return min(a[2], b[2]) - max(a[0], b[0]) > GRID_PT


def _touch(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two strokes of one letter share an end or cross: an endpoint of one lies within TOUCH_PT of the other's points."""
    pa, pb = a["pts"], b["pts"]
    for p in (pa[0], pa[-1]):
        if any(abs(p[0] - q[0]) <= TOUCH_PT and abs(p[1] - q[1]) <= TOUCH_PT for q in pb):
            return True
    for p in (pb[0], pb[-1]):
        if any(abs(p[0] - q[0]) <= TOUCH_PT and abs(p[1] - q[1]) <= TOUCH_PT for q in pa):
            return True
    return False


def glyphs(strokes: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The letters: touching strokes are one; pieces that sit one above the other (the dots of a colon) are one."""
    comps = [{"strokes": c, "box": (min(s["box"][0] for s in c), min(s["box"][1] for s in c),
                                   max(s["box"][2] for s in c), max(s["box"][3] for s in c))} for c in _components(strokes)]
    if not comps:
        return []
    comps.sort(key=lambda g: (g["box"][0], g["box"][1]))
    height = max(g["box"][3] - g["box"][1] for g in comps)
    merged: List[Dict[str, Any]] = []
    for g in comps:
        for m in merged:
            # the same column on the same line: a colon, the dot of an i
            if (abs((g["box"][0] + g["box"][2]) / 2 - (m["box"][0] + m["box"][2]) / 2) <= GRID_PT * 3
                    and abs(g["box"][0] - m["box"][0]) <= GRID_PT * 3 and abs(g["box"][2] - m["box"][2]) <= GRID_PT * 3
                    and (g["box"][3] - g["box"][1]) < height * 0.5 and (m["box"][3] - m["box"][1]) < height * 0.5):
                m["strokes"] = m["strokes"] + g["strokes"]
                m["box"] = (min(m["box"][0], g["box"][0]), min(m["box"][1], g["box"][1]),
                            max(m["box"][2], g["box"][2]), max(m["box"][3], g["box"][3]))
                break
        else:
            merged.append(dict(g))
    return merged


def lines(gl: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rows of glyphs, left to right: {glyphs, top, height}. `top` is the cap height line of the row (the top of its tallest
    letters), the origin every glyph is measured from vertically."""
    if not gl:
        return []
    # lettering is one size: what is much taller or wider than the usual glyph is a border, a leader or linework, not a letter
    hs = sorted(g["box"][3] - g["box"][1] for g in gl)
    ref = hs[len(hs) // 2]
    gl = [g for g in gl if (g["box"][3] - g["box"][1]) <= ref * 2.0 and (g["box"][2] - g["box"][0]) <= ref * 2.0]
    if not gl:
        return []
    h = max(g["box"][3] - g["box"][1] for g in gl)
    rows: List[List[Dict[str, Any]]] = []
    for g in sorted(gl, key=lambda g: ((g["box"][1] + g["box"][3]) / 2, g["box"][0])):
        mid = (g["box"][1] + g["box"][3]) / 2
        for r in rows:
            rm = sum((x["box"][1] + x["box"][3]) / 2 for x in r) / len(r)
            if abs(mid - rm) <= h * LINE_BAND:
                r.append(g)
                break
        else:
            rows.append([g])
    out = []
    for r in rows:
        r.sort(key=lambda g: g["box"][0])
        tall = [g for g in r if (g["box"][3] - g["box"][1]) >= h * 0.8]
        top = min(g["box"][1] for g in tall) if tall else min(g["box"][1] for g in r)
        out.append({"glyphs": r, "top": top, "height": h})
    out.sort(key=lambda r: r["top"])
    return out


def key_of(g: Dict[str, Any], top: float) -> FrozenSet:
    """The glyph's shape: its strokes' segments from its own left edge and the row's cap line, to GRID_PT. Equal keys = the
    same letter drawn by the same font at the same size; nothing is approximate."""
    x0 = g["box"][0]
    segs = set()
    for s in g["strokes"]:
        pts = [(round((p[0] - x0) / GRID_PT), round((p[1] - top) / GRID_PT)) for p in s["pts"]]
        for a, b in zip(pts, pts[1:]):
            if a != b:
                segs.add((a, b) if a < b else (b, a))
    return frozenset(segs)


def fields(row: Dict[str, Any]) -> List[List[Dict[str, Any]]]:
    """A row split at wide gaps: the label and the value column of a notes box are separate fields on one line."""
    out: List[List[Dict[str, Any]]] = []
    h = row["height"]
    prev = None
    for g in row["glyphs"]:
        if prev is None or g["box"][0] - prev["box"][2] > h * FIELD_GAP:
            out.append([])
        out[-1].append(g)
        prev = g
    return out


def words_of(field: Sequence[Dict[str, Any]], height: float) -> List[List[Dict[str, Any]]]:
    out: List[List[Dict[str, Any]]] = []
    prev = None
    for g in field:
        if prev is None or g["box"][0] - prev["box"][2] > height * SPACE_GAP:
            out.append([])
        out[-1].append(g)
        prev = g
    return out


# ── templates ─────────────────────────────────────────────────────────────────────────────────────

class Templates:
    """key -> {char: {sheets}}: what each sheet said a shape is."""

    def __init__(self) -> None:
        self.seen: Dict[FrozenSet, Dict[str, set]] = defaultdict(lambda: defaultdict(set))

    def teach(self, sheet: str, row: Dict[str, Any], text: str) -> bool:
        """Label a drawn row (one field) with `text` glyph for glyph. False (and nothing learned) unless the glyph count equals
        the text's, counting a quote mark as one or two glyphs, and the spaces fall where the gaps are."""
        chars = [c for c in text if c != " "]
        for ticks in (1, 2):
            expect = []
            for c in chars:
                expect += ([TICK, TICK] if (c == '"' and ticks == 2) else [c])
            gl = row["glyphs"]
            if len(expect) != len(gl):
                continue
            # the printed spaces must fall at the drawn gaps
            gaps = []
            pos = 0
            for w in text.split(" "):
                pos += len([c for c in w])  # characters
            drawn = [gl[i]["box"][0] - gl[i - 1]["box"][2] > row["height"] * SPACE_GAP for i in range(1, len(gl))]
            want = []
            idx = 0
            for wi, w in enumerate(text.split(" ")):
                n = sum(2 if (c == '"' and ticks == 2) else 1 for c in w)
                idx += n
                if wi < len(text.split(" ")) - 1 and n:
                    want.append(idx - 1)          # a gap after glyph idx-1 (between idx-1 and idx)
            if sorted(i for i, d in enumerate(drawn) if d) != sorted(want):
                continue
            for g, ch in zip(gl, expect):
                self.seen[key_of(g, row["top"])][ch].add(sheet)
            return True
        return False

    def char_of(self, key: FrozenSet) -> Tuple[Optional[str], bool]:
        """(char, trusted): the one letter every sheet that named this shape agrees on; trusted when two sheets did.
        (None, False) when no sheet named it or sheets disagree."""
        got = self.seen.get(key)
        if not got or len(got) != 1:
            return None, False
        ch, sheets = next(iter(got.items()))
        return ch, len(sheets) >= 2


def read_field(field: Sequence[Dict[str, Any]], top: float, height: float, tpl: Templates) -> Optional[Dict[str, Any]]:
    """{text, exact}: the field read through the templates; None when any glyph has no template (nothing is guessed)."""
    text_words = []
    exact = True
    for w in words_of(field, height):
        chars = []
        for g in w:
            ch, trusted = tpl.char_of(key_of(g, top))
            if ch is None:
                return None
            exact = exact and trusted
            chars.append(ch)
        text_words.append("".join(chars))
    text = " ".join(text_words)
    text = text.replace(TICK + TICK, '"').replace(TICK, "'")
    return {"text": text, "exact": exact}


_NOISE_TAIL = re.compile(r"\s+\d+\s+S-\d{3}(?:\.\d+)?\s*$")
_NUMBERING = re.compile(r"^\s*\d+\.\s+")


def teacher_strings(texts: Iterable[str]) -> List[str]:
    """What another reader said a sheet's note rows say, without the reference the extractor appended to a callout
    ("... 1 S-202.00") or the note's printed number."""
    out = []
    for t in texts:
        t = _NOISE_TAIL.sub("", re.sub(r"\s+", " ", str(t or "")).strip())
        out.append(t)
        n = _NUMBERING.sub("", t)
        if n != t:
            out.append(n)
    return list(dict.fromkeys(x for x in out if x))


def learn_from_sheet(tpl: Templates, sheet: str, strokes: Sequence[Dict[str, Any]], known: Iterable[str]) -> int:
    """Teach `tpl` from one sheet whose drawn rows' words another reader gave. Each known string is matched to the ONE drawn
    field it fits glyph for glyph; a string that fits none, or several, teaches nothing. Returns how many strings taught."""
    rows = lines(glyphs(strokes))
    cands = [(r, f) for r in rows for f in fields(r)]
    taught = 0
    for s in teacher_strings(known):
        fits = []
        for r, f in cands:
            probe = Templates()
            if probe.teach(sheet, dict(r, glyphs=f), s):
                fits.append((r, f))
        if len(fits) == 1:
            r, f = fits[0]
            tpl.teach(sheet, dict(r, glyphs=f), s)
            taught += 1
    return taught


def read_rows(strokes: Sequence[Dict[str, Any]], tpl: Templates) -> List[Dict[str, Any]]:
    """Every field of the sheet that the templates read completely: [{text, exact, box}]."""
    out = []
    for r in lines(glyphs(strokes)):
        for f in fields(r):
            got = read_field(f, r["top"], r["height"], tpl)
            if got and got["text"]:
                out.append(dict(got, box=(min(g["box"][0] for g in f), min(g["box"][1] for g in f),
                                          max(g["box"][2] for g in f), max(g["box"][3] for g in f))))
    return out


def records_for(read: Sequence[Dict[str, Any]], page: Dict[str, Any]) -> List[Dict[str, Any]]:
    """plan_records-shaped rows for the fields `read_rows` read: tier registered_glyph (the glyph lane's tier), source
    plan_stroke_text, and `glyph_exact` - which lib.plan_deck_height.is_proof requires before such a row settles anything."""
    out = []
    for i, r in enumerate(read):
        out.append({"quote": r["text"], "record_type": "text", "tier": "registered_glyph", "source": "plan_stroke_text",
                    "glyph_exact": bool(r["exact"]), "payload": {"exact": bool(r["exact"])}, "ordinal": 100000 + i,
                    "bbox": list(r["box"]),
                    **{k: page.get(k) for k in ("sheet_number", "sheet_title", "page_id", "page_number", "file_id", "file_hash", "discipline")}})
    return out
