"""Generated plan sheets for the any-set tests: a page object with the three things the plan readers take
from a PDF (`drawings`, `directed_word_boxes`, `width`/`height`), built from a description whose truth the
test keeps. Nothing here reads a real drawing.

A sheet is 36 x 24 in (2592 x 1728 pt), ruled off by a title block at TITLE_X. Its dimensions are drawn the
ways architects draw them, each a choice the generator makes:

  * the terminator: a FILLED SLASH (two parallel 45-degree edges 1.44 pt apart, as layered sets A and B
    draw them), a single-stroke slash, or an arrow; with or without an extension line square to the line;
  * the layer: any name (the scale reader keys on nothing but geometry);
  * the printed value: the real length rounded to the nearest 1/2", written 12'-4 1/2" or 36";
  * the direction: across the sheet (text "ltr") or up it (text "btt").
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from fractions import Fraction
from typing import List, Optional, Sequence, Tuple

W, H = 2592.0, 1728.0
TITLE_X = 2300.0
TEXT_H = 9.0
CHAR_W = 5.4

TICK_STYLES = ("filled_slash", "slash", "arrow")


def printed(inches: float) -> str:
    """A real length as an architect prints it, to the nearest 1/2"."""
    q = Fraction(round(inches * 2), 2)
    ft, rem = divmod(q, 12)
    whole = int(rem)
    frac = rem - whole
    tail = f" {frac.numerator}/{frac.denominator}" if frac else ""
    if ft == 0 and random.random() < 0.5:
        return f"{whole}{tail}\""
    return f"{int(ft)}'-{whole}{tail}\""


def printed_inches(text: str) -> float:
    if "'" in text:
        ft, rest = text.split("'", 1)
        rest = rest.strip("-\" ")
    else:
        ft, rest = "0", text.strip("\" ")
    parts = rest.split()
    val = float(int(parts[0])) if parts else 0.0
    if len(parts) > 1:
        n, d = parts[1].split("/")
        val += int(n) / int(d)
    return int(ft) * 12 + val


@dataclass
class FakePage:
    width: float = W
    height: float = H
    drawings: List[dict] = field(default_factory=list)
    directed_word_boxes: List[tuple] = field(default_factory=list)

    def line(self, layer: str, a, b):
        self.drawings.append({"layer": layer, "items": [("l", tuple(a), tuple(b))]})

    def poly(self, layer: str, pts, closed=True):
        pts = list(pts)
        if closed:
            pts.append(pts[0])
        self.drawings.append({"layer": layer, "items": [("l", tuple(p), tuple(q)) for p, q in zip(pts, pts[1:])]})

    def words(self, text: str, x0: float, y0: float, direction: str = "ltr", h: float = TEXT_H):
        """Words of a line of text starting at (x0, y0) top-left, split on spaces as a PDF splits them."""
        x = x0
        for w in text.split(" "):
            if not w:
                x += CHAR_W
                continue
            wl = CHAR_W * len(w)
            self.directed_word_boxes.append((w, x, y0, x + wl, y0 + h, direction))
            x += wl + CHAR_W

    def word(self, text: str, box, direction: str):
        self.directed_word_boxes.append((text, *box, direction))


def title_block(pg: FakePage, scale_text: Optional[str] = None):
    """The title block's rule and, when given, its SCALE field ('1/4" = 1'-0"', 'AS NOTED')."""
    pg.line("A-Anno-Ttlb", (TITLE_X, 20.0), (TITLE_X, H - 20.0))
    pg.words("SHEET TITLE", TITLE_X + 30, 1300)
    if scale_text is not None:
        pg.words("SCALE:", TITLE_X + 30, 1400)
        pg.words(scale_text, TITLE_X + 30, 1420)


def terminator(pg: FakePage, layer: str, style: str, at: Tuple[float, float], horizontal: bool, sign: int,
               extension: bool):
    """A terminator marking `at` on a dimension line. `sign`: +1 at the line's far end, -1 at its start."""
    x, y = at
    if extension:
        if horizontal:
            pg.line(layer, (x, y - 12.0), (x, y + 6.0))
        else:
            pg.line(layer, (x - 6.0, y), (x + 12.0, y))
    if style == "filled_slash":
        # a 45-degree slash 9 pt long, filled: two edges 0.72 pt either side of `at` along the line, and caps
        e = 0.72
        r = 3.2
        if horizontal:
            a1, b1 = (x - e - r, y + r), (x - e + r, y - r)
            a2, b2 = (x + e - r, y + r), (x + e + r, y - r)
        else:
            a1, b1 = (x - r, y - e + r), (x + r, y - e - r)
            a2, b2 = (x - r, y + e + r), (x + r, y + e - r)
        pg.poly(layer, [a1, b1, b2, a2])
    elif style == "slash":
        r = 3.2
        if horizontal:
            pg.line(layer, (x - r, y + r), (x + r, y - r))
        else:
            pg.line(layer, (x - r, y + r), (x + r, y - r))
    elif style == "arrow":
        L, half = 8.0, 2.0
        if horizontal:
            bx = x - sign * L
            pg.poly(layer, [(x, y), (bx, y - half), (bx, y + half)])
        else:
            by = y - sign * L
            pg.poly(layer, [(x, y), (x - half, by), (x + half, by)])
    else:
        raise ValueError(style)


def dimension(pg: FakePage, layer: str, style: str, start: Tuple[float, float], drawn_pt: float,
              horizontal: bool, text: str, extension: bool = True):
    """A dimension line of `drawn_pt` from `start`, its text centred on it (above it across the sheet, left of
    it up the sheet), terminated at both ends."""
    x, y = start
    end = (x + drawn_pt, y) if horizontal else (x, y + drawn_pt)
    pg.line(layer, start, end)
    terminator(pg, layer, style, start, horizontal, -1, extension)
    terminator(pg, layer, style, end, horizontal, +1, extension)
    wl = CHAR_W * len(text)
    if horizontal:
        cx = x + drawn_pt / 2
        pg.word(text, (cx - wl / 2, y - 1.0 - TEXT_H, cx + wl / 2, y - 1.0), "ltr")
    else:
        cy = y + drawn_pt / 2
        pg.word(text, (x - 1.0 - TEXT_H, cy - wl / 2, x - 1.0, cy + wl / 2), "btt")


@dataclass
class ScaleCase:
    """One generated sheet and its truth."""
    page: FakePage
    drawn_pt_per_in: float          # the scale the plan IS drawn at
    note_pt_per_in: Optional[float]  # the scale it is LABELLED at (None: no label)
    where: str                       # "title bar", "title block", "as noted", "none"
    n_dims: int


#: Paper inches per foot of the scales the generator plots at
PLOT_SCALES = (Fraction(1, 8), Fraction(3, 16), Fraction(1, 4), Fraction(3, 8), Fraction(1, 2))


def note_text(paper: Fraction) -> str:
    return f"{paper}\" = 1'-0\""


def scale_sheet(rng: random.Random, *, paper: Optional[Fraction] = None, plot_error: Optional[float] = None,
                where: Optional[str] = None, n_dims: Optional[int] = None, style: Optional[str] = None,
                extension: Optional[bool] = None, layer: Optional[str] = None,
                axes: str = "both", values: Optional[Sequence[float]] = None) -> ScaleCase:
    """A sheet with ONE plan: a building outline and its dimension strings, drawn at `paper` x (1 + plot_error)
    and labelled per `where`. Every choice not given is the generator's."""
    paper = paper if paper is not None else rng.choice(PLOT_SCALES)
    if plot_error is None:
        plot_error = 0.0 if rng.random() < 0.5 else rng.choice((-1, 1)) * rng.uniform(0.003, 0.04)
    where = where or rng.choice(("title bar", "title block", "as noted", "none"))
    n_dims = n_dims if n_dims is not None else rng.randint(0, 40)
    style = style or rng.choice(TICK_STYLES)
    extension = rng.random() < 0.6 if extension is None else extension
    layer = layer or rng.choice(("A-Anno-Dims", "DIMENSIONS", "A-ANNO-DIMS", "Dim", "0", "X-DIMS"))
    note_ppi = float(paper) * 72 / 12
    ppi = note_ppi * (1 + plot_error)
    pg = FakePage()
    title_block(pg, note_text(paper) if where == "title block" else ("AS NOTED" if where == "as noted" else None))
    # the building: an outline sized to fit the sheet at this scale
    bw = min(1500.0, 70 * 12 * ppi)
    bh = min(900.0, 45 * 12 * ppi)
    x0, y0 = 300.0, 250.0
    pg.poly("A-WALL", [(x0, y0), (x0 + bw, y0), (x0 + bw, y0 + bh), (x0, y0 + bh)])
    pg.poly("A-WALL", [(x0 + 6, y0 + 6), (x0 + bw - 6, y0 + 6), (x0 + bw - 6, y0 + bh - 6), (x0 + 6, y0 + bh - 6)])
    # dimension strings: rows above the building, columns left of it, each dimension its own value
    rows_h = [y0 - 20.0 - 26.0 * i for i in range(6)]
    cols_v = [x0 - 20.0 - 26.0 * i for i in range(6)]
    placed = 0
    cur_h = {r: x0 for r in rows_h}
    cur_v = {c: y0 for c in cols_v}
    pool = list(values) if values is not None else None
    guard = 0
    while placed < n_dims and guard < 10 * max(n_dims, 1):
        guard += 1
        horizontal = {"both": placed % 2 == 0, "across": True, "up": False}[axes]
        if pool is not None:
            real = pool[placed % len(pool)]
        else:
            real = rng.choice((rng.uniform(18, 60), rng.uniform(60, 240), rng.uniform(240, 480)))
        text = printed(real)
        real_printed = printed_inches(text)
        drawn = real * ppi
        span = bw if horizontal else bh
        if drawn > span or drawn < CHAR_W * len(text) + 12:
            continue
        if horizontal:
            r = next((r for r in rows_h if cur_h[r] + drawn <= x0 + bw), None)
            if r is None:
                continue
            dimension(pg, layer, style, (cur_h[r], r), drawn, True, text, extension)
            cur_h[r] += drawn
        else:
            c = next((c for c in cols_v if cur_v[c] + drawn <= y0 + bh), None)
            if c is None:
                continue
            dimension(pg, layer, style, (c, cur_v[c]), drawn, False, text, extension)
            cur_v[c] += drawn
        placed += 1
        _ = real_printed
    if where == "title bar":
        ty = y0 + bh + 40.0
        pg.words("FIRST FLOOR PLAN", x0, ty)
        pg.words(note_text(paper), x0, ty + 14.0)
    return ScaleCase(page=pg, drawn_pt_per_in=ppi,
                     note_pt_per_in=note_ppi if where in ("title bar", "title block") else None,
                     where=where, n_dims=placed)


__all__ = ["FakePage", "ScaleCase", "scale_sheet", "dimension", "terminator", "title_block", "printed",
           "printed_inches", "note_text", "PLOT_SCALES", "TICK_STYLES", "W", "H", "TITLE_X"]
