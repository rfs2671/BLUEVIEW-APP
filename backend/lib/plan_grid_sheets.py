"""THE GRID OF A SHEET OF ITS OWN, laid on the framing plans that draw none.

The surveyor or the contractor may draw the building's grid on a sheet of its own (GRIDLINES, a column layout, a stake-out plan), and the framing plans carry no
line. Such a sheet is known by its title and by what it draws, never by its file's name, and is believed only as far as its lines prove themselves
(lib.plan_grid_lines.read_grids).

IT IS LAID ON A FRAMING PLAN BY THE COLUMNS BOTH DRAW. A column is common when at least three of its four sides, or its circle, stand on the grid sheet at the
same size within an inch; more than half of the framing plan's columns must be common at ONE place of the sheet, spread over the building, and no other place, turn
or mirror image may come near it. Shear walls tell two such places apart when the columns cannot. Columns may move from the foundation to the floors above: how
many of how many agree, and how far off they stand, goes with the lines. Whatever is not proven is refused with the reason: concrete is placed from this.

THE ARCHITECT'S PLAN is taken when no such sheet can be: his grid is on the very plan the sleeves are drawn on. A framing plan's own grid or zero point stands
above both; where the grid sheet says another place for the same line, that is said and nothing is changed.

Pure but for `open_page`."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Callable, Collection, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_grid_lines as G

logger = logging.getLogger(__name__)

#: the title of a sheet that may hold the grid; what it draws decides
TITLE = re.compile(r"\bGRID\s*-?\s*LINES?\b|\b(?:COLUMN|BUILDING|STRUCTURAL|LAYOUT|SURVEY)\s+(?:GRID|LAYOUT|LINES?)\b|\bGRID\s+(?:LAYOUT|PLAN|SHEET|MAP)\b|\bSURVEY\b|"
                   r"\b(?:LAYOUT|CONTROL|STAKE\s*-?\s*OUT|SETTING\s*-?\s*OUT)\s+(?:PLAN|SHEET|DRAWING)\b|\bSTAKE\s*-?\s*OUT\b", re.I)
#: so many sheets are opened at most: those with such a title, and of those without any title
MOST, MOST_UNTITLED = 8, 4
#: a side of a column is on the other sheet: as long within this, within this of its place (real inches), one way within this (degrees)
SIDE_IN, PLACE_IN, SIDE_DEG = 0.5, 1.0, 1.0
#: common columns: at least so many, this share of the framing plan's, over this share of their length and width
COLUMNS_MIN, COLUMNS_SHARE, SPREAD = 6, 0.5, 0.5
#: another place is no rival when it has at most this share of the columns, or, with so many walls standing at the best place, this share of the walls
RIVAL, WALLS_MIN, WALLS_RIVAL = 0.6, 2, 0.34
#: a wall stands where both its long sides are drawn along this share of their length
WALL_SIDE = 0.6
#: the common columns may give the sheet no other size than its scales do (share)
SIZE_OFF = 5e-4
#: two grids of one name stand at one place within this over what the line-up can show (real inches)
SAME_LINE_IN = 0.5


def label(ref: dict) -> str:
    return str(ref.get("sheet_number") or ref.get("sheet_title") or "the grid sheet")


def candidates(pages: Sequence[dict], skip: Sequence[str]) -> List[dict]:
    """The sheets that may hold the grid, those named for it first. `skip`: the plans that are read for themselves."""
    from lib import plan_sheet_kind as K
    rest = [p for p in pages if str(p.get("page_id")) not in skip]
    key = lambda p: (0 if re.search(r"GRID", str(p.get("sheet_title")), re.I) else 1, str(p.get("file_name")), int(p.get("page_number") or 0))
    named = sorted((p for p in rest if TITLE.search(str(p.get("sheet_title") or ""))), key=key)
    bare = sorted((p for p in rest if not str(p.get("sheet_title") or "").strip() and not str(p.get("sheet_number") or "").strip() and not any(K.is_discipline(p, c) for c in "PME")), key=key)
    return named[:MOST] + bare[:MOST_UNTITLED]


# ── laying one sheet on another ─────────────────────────────────────────────

def _turned(p: np.ndarray, q: int, mirror: bool) -> np.ndarray:
    x, y = (-p[..., 0] if mirror else p[..., 0]), p[..., 1]
    for _ in range(q % 4):
        x, y = -y, x
    return np.stack([x, y], axis=-1)


def _once(polys: Sequence[Sequence[Sequence[float]]]) -> List[np.ndarray]:
    """Each outline once (a plan that stands for three floors gives its columns three times), a closing point dropped."""
    out: Dict[tuple, np.ndarray] = {}
    for q in polys:
        a = np.asarray(q, float).reshape(-1, 2)
        if len(a) > 3 and math.dist(a[0], a[-1]) < 0.05:
            a = a[:-1]
        if len(a) >= 3:
            out.setdefault(tuple(np.round((*a.min(0), *a.max(0))).astype(int)), a)
    return list(out.values())


def _round(a: np.ndarray) -> Optional[Tuple[float, float, float]]:
    c = (a.min(0) + a.max(0)) / 2
    r = np.hypot(*(a - c).T)
    return (float(c[0]), float(c[1]), float(r.mean())) if len(a) >= 8 and r.max() - r.min() <= 0.06 * r.max() else None


class _Ink:
    """What a grid sheet draws, in its own points."""

    def __init__(self, page, ppi: float):
        s = np.array(sorted({tuple(round(float(v), 2) for v in (q if q[:2] <= q[2:] else q[2:] + q[:2])) for q in G._segments(page.drawings)}), float).reshape(-1, 4)
        self.ppi = ppi
        self.segs = s[np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]) > 0.2]
        self.mid = (self.segs[:, :2] + self.segs[:, 2:]) / 2
        d = self.segs[:, 2:] - self.segs[:, :2]
        self.long, self.deg = np.hypot(*d.T), np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180.0
        self.rings = np.array(G._bubbles(page.drawings), float).reshape(-1, 3)


def _votes(cols: Sequence[np.ndarray], ink: _Ink, q: int, mirror: bool) -> np.ndarray:
    """[(column, side, dx, dy)]: every move of the framing plan that puts a side of a column on a line of its length."""
    out = []
    for i, a in enumerate(cols):
        ring = _round(a)
        a = _turned(a, q, mirror)
        if ring:
            c = (a.min(0) + a.max(0)) / 2
            for x, y, r in ink.rings[np.abs(ink.rings[:, 2] - ring[2]) * 2 <= SIDE_IN * ink.ppi] if len(ink.rings) else ():
                out += [(i, k, x - c[0], y - c[1]) for k in range(3)]
            continue
        b = np.roll(a, -1, axis=0)
        for k, (p, r) in enumerate(zip(a, b)):
            L, deg = math.dist(p, r), math.degrees(math.atan2(r[1] - p[1], r[0] - p[0])) % 180.0
            on = (np.abs(ink.long - L) <= SIDE_IN * ink.ppi) & (np.abs((ink.deg - deg + 90.0) % 180.0 - 90.0) <= SIDE_DEG)
            if L >= 3.0 * ink.ppi and on.any():
                v = ink.mid[on] - (p + r) / 2
                out.append(np.column_stack([np.full(len(v), i), np.full(len(v), k), v]))
    return np.vstack([np.atleast_2d(o) for o in out]).astype(float) if out else np.zeros((0, 4))


def _common(V: np.ndarray, t: np.ndarray, need: np.ndarray, tol: float) -> Dict[int, np.ndarray]:
    """{column: how far off it stands} of the columns that stand on the sheet when the plan is moved by `t`."""
    d = V[:, 2:] - t
    on = np.hypot(*d.T) <= tol
    W, d = V[on], d[on]
    out = {}
    for i in np.unique(W[:, 0]).astype(int):
        m = W[:, 0] == i
        sides = {}
        for k, v in zip(W[m, 1].astype(int), d[m]):
            if k not in sides or np.hypot(*v) < np.hypot(*sides[k]):
                sides[k] = v
        if len(sides) >= need[i]:
            out[i] = np.mean(list(sides.values()), axis=0)
    return out


def _walls(walls: Sequence[np.ndarray], ink: _Ink, q: int, mirror: bool, t: np.ndarray) -> int:
    """How many of the walls have both their long sides drawn at this place."""
    n = 0
    for a in walls:
        a = _turned(a, q, mirror) + t
        L = np.hypot(*(np.roll(a, -1, axis=0) - a).T)
        ok = 0
        for k in np.argsort(-L)[:2]:
            p, u = a[k], (a[(k + 1) % len(a)] - a[k]) / max(L[k], 1e-6)
            d = ink.segs[:, :2] - p, ink.segs[:, 2:] - p
            off = [np.abs(v[:, 0] * u[1] - v[:, 1] * u[0]) for v in d]
            on = (off[0] <= PLACE_IN * ink.ppi) & (off[1] <= PLACE_IN * ink.ppi) & (np.abs((ink.deg - math.degrees(math.atan2(u[1], u[0])) + 90.0) % 180.0 - 90.0) <= 2 * SIDE_DEG)
            s = np.sort(np.column_stack([v[on] @ u for v in d]), axis=1)
            at = np.linspace(0, L[k], 60)
            ok += bool(len(s)) and float(((at[:, None] >= s[:, 0]) & (at[:, None] <= s[:, 1])).any(1).mean()) >= WALL_SIDE
        n += ok == 2
    return n


def lay(columns: Sequence, walls: Sequence, ppi: Optional[float], ink: _Ink, name: str = "the grid sheet", on: str = "the framing plan") -> Dict[str, Any]:
    """Where a framing plan (`columns`, `walls`: outlines in its points, `ppi` points a real inch) lies on a grid sheet: {"usable", "why"} and, when proven, "to_plan"
    (a point of the grid sheet on the framing plan), "columns" of "of", "walls" of "of_walls", "rms_in", "worst_in"."""
    no = lambda why: {"usable": False, "why": why}
    if not ppi:
        return no(f"the scale of {on} was not read, so {name} could not be laid on it")
    k = ink.ppi / ppi
    cols, wall = [a * k for a in _once(columns)], [a * k for a in _once(walls) if len(a) == 4]
    if len(cols) < COLUMNS_MIN:
        return no(f"{on} has {len(cols) or 'no'} column{'' if len(cols) == 1 else 's'} that could be read, too few to lay {name} on it")
    need = np.array([3 if _round(a) else max(3, math.ceil(0.75 * len(a))) for a in cols])
    tol, mids = PLACE_IN * ink.ppi, np.array([(a.min(0) + a.max(0)) / 2 for a in cols])
    places: List[dict] = []
    for mirror in (False, True):
        for q in range(4):
            V = _votes(cols, ink, q, mirror)
            if not len(V):
                continue
            tried = set()
            for sx in (0.0, 0.5):                       # squares of two inches, and the same half a square on
                for sy in (0.0, 0.5):
                    cell = np.floor(V[:, 2:] / (2 * tol) + (sx, sy)).astype(int)
                    seen = np.unique(np.column_stack([cell, V[:, 0].astype(int)]), axis=0)
                    c, n = np.unique(seen[:, :2], axis=0, return_counts=True)
                    for j in np.argsort(-n, kind="stable")[:12]:
                        if n[j] < 3:
                            break
                        t = np.median(V[(cell == c[j]).all(1), 2:], axis=0)
                        for _ in range(3):
                            got = _common(V, t, need, tol)
                            if not got:
                                break
                            t = t + np.median(list(got.values()), axis=0)
                        got = _common(V, t, need, tol)
                        key = tuple(np.round(t / tol).astype(int))
                        if len(got) >= 2 and key not in tried:
                            tried.add(key)
                            places.append({"n": len(got), "mirror": mirror, "q": q, "t": t, "got": got})
    of = len(cols)
    best = max(places, key=lambda p: (p["n"], not p["mirror"], -p["q"]), default=None)
    if best is None or best["n"] < COLUMNS_MIN or best["n"] < COLUMNS_SHARE * of:
        return no(f"{name} could not be laid on {on}: at no place do more than {best['n'] if best else 0} of the {of} columns of {on} stand on columns of {name}")
    stands = lambda p: p.setdefault("walls", _walls(wall, ink, p["q"], p["mirror"], p["t"]))
    apart = lambda a, b: a["mirror"] != b["mirror"] or a["q"] != b["q"] or math.dist(a["t"], b["t"]) > 2 * tol
    for p in places:                                   # as many columns at two places: the walls say which is looked at first
        if p["n"] == best["n"] and stands(p) > stands(best):
            best = p
    for p in places:
        if apart(p, best) and p["n"] > RIVAL * best["n"] and not (stands(best) >= WALLS_MIN and stands(p) <= WALLS_RIVAL * stands(best)):
            how = "in a mirror image too" if p["mirror"] != best["mirror"] else "turned around too" if p["q"] != best["q"] else f"{math.dist(p['t'], best['t']) / ink.ppi / 12:.0f} ft away too"
            return no(f"{name} could not be laid on {on}: {best['n']} of the {of} columns fit at one place and {p['n']} {how}, and nothing tells which is right")
    if best["mirror"]:
        return no(f"{name} is drawn as the mirror image of {on}")
    ids = sorted(best["got"])
    span, held = np.ptp(mids, axis=0), np.ptp(mids[ids], axis=0)
    if (held < SPREAD * span).any():
        return no(f"{name} could not be laid on {on}: the {len(ids)} columns that agree stand in one part of the building only")
    off = np.array([best["got"][i] for i in ids])
    off, t = off - off.mean(0), best["t"] + off.mean(0)
    p = _turned(mids[ids], best["q"], False)
    p = p - p.mean(0)
    size = float((p * off).sum() / (p * p).sum())
    if abs(size) > SIZE_OFF:
        return no(f"{name} could not be laid on {on}: by its columns it is drawn {abs(size) * 100:.2f}% {'larger' if size > 0 else 'smaller'} than the printed scales say")
    far = np.hypot(*off.T) / ink.ppi
    turn = best["q"]

    def to_plan(x: float, y: float) -> Tuple[float, float]:
        v = _turned(np.array([x, y], float) - t, -turn, False) / k
        return float(v[0]), float(v[1])
    return {"usable": True, "why": None, "to_plan": to_plan, "columns": len(ids), "of": of, "walls": stands(best), "of_walls": len(wall), "rms_in": round(float(np.sqrt((far ** 2).mean())), 3), "worst_in": round(float(far.max()), 2)}


# ── the grids of a set ──────────────────────────────────────────────────────

def _off_words(v: float) -> str:
    return "under 0.1 in" if v < 0.05 else f"{v:.1f} in"


def _against(own: Dict[str, Any], laid: Dict[str, Any], fit: Dict[str, Any], name: str, on: str) -> Optional[str]:
    """What the grid sheet says of a line the framing plan has itself, when it is another place: a sentence. None when they agree or have no name in common."""
    from lib.plan_sleeve_places import feet
    ppi, worst = own.get("ppi") or (own.get("datum") or {}).get("ppi"), None
    if not ppi:
        return None
    lines, z = {ln["name"]: ln for ln in own["lines"]}, own.get("datum")
    for ln in laid["lines"]:
        a, b = np.array(ln["p1_pt"]), np.array(ln["p2_pt"])
        m, u = (a + b) / 2, (b - a) / max(math.dist(a, b), 1e-6)
        if own["status"] == "proven" and ln["name"] in lines:
            p = np.array(lines[ln["name"]]["p1_pt"]), np.array(lines[ln["name"]]["p2_pt"])
            w = (p[1] - p[0]) / max(math.dist(*p), 1e-6)
            d = abs(float((m - p[0])[0] * w[1] - (m - p[0])[1] * w[0])) / ppi
        elif own["status"] != "proven" and z and re.match(r"^[XY] -?\d+'", ln["name"]):
            k = "XY".index(ln["name"][0])
            if abs(u[k]) > 0.02:
                continue
            c = G._coordinate(f"{ln['name'][0]}={ln['name'][2:]}")
            if c is None:
                continue
            d = abs(float(m[k]) - (z["at_pt"][k] + c[1] * ppi * (-1 if k and z["y_up"] else 1))) / ppi
        else:
            continue
        if worst is None or d > worst[0]:
            worst = (d, ln["name"])
    if worst is None or worst[0] <= 3 * fit["rms_in"] + SAME_LINE_IN * (2 if z and own["status"] != "proven" else 1):       # a zero is read from whole inches
        return None
    return f"CONTRADICTION: {name} has the line {worst[1]} {feet(worst[0])} from where {on} has it. This drawing is dimensioned to {on}. Settle which grid is laid out on the site before any hole is placed"


def source_words(src: Dict[str, Any], on: str) -> str:
    """Where the lines come from, as the sheet says it."""
    if src["kind"] == "architect":
        return f"Grid lines from {src['sheet']}, the architect's plan this drawing is on"
    walls = f" and {src['walls']} of its {src['of_walls']} shear walls" if src["walls"] else ""
    rest = src["of"] - src["columns"]
    return f"Grid lines from {src['sheet']}, laid on {on} by {src['columns']} of its {src['of']} columns{walls}, usual error {_off_words(src['rms_in'])}" + (
        f" (for the other {rest if rest > 1 else ''}".rstrip() + f" it draws no column of that size at that place)" if rest else "")


def add(grids: Dict[str, dict], framing: Dict[str, dict], floors: Sequence[Tuple[str, Sequence[str]]], pages: Sequence[dict], skip: Sequence[str], arch_scales: Dict[str, float],
        open_page: Callable[[dict], Any], mine: Optional[Collection[str]] = None) -> None:
    """The grids of sheets of their own, put into `grids` ({framing page id: read_grids}) where a framing plan has none that is proven; a grid laid so has "from".

    `framing`: {framing page id: {"sheet", "ppi", "columns", "walls"}}. `floors`: [(the architect's page of a floor, its framing page ids)]: his own grid is kept
    under his page's id when none of the floor's framing plans got one. `arch_scales`: {his page id: points a real inch}.
    `mine`: the page ids of the set these plans are of; a grid sheet of another set is not looked at."""
    from lib.plan_structural_concrete import printed_scales
    refs = {str(p.get("page_id")): p for p in pages}

    def opened(ref, use):
        try:
            pg = open_page(ref)
        except Exception:
            return None
        try:
            return use(pg)
        except Exception:
            logger.exception("the grid of a sheet could not be read")
            return None
        finally:
            try:
                pg.close()
            except Exception:
                pass

    def look(pg):
        g = G.read_grids(pg, sorted(printed_scales(pg)), ink=True)
        return g, _Ink(pg, g["ppi"]) if g["status"] == "proven" else None
    sheets = []
    for ref in candidates([p for p in pages if mine is None or str(p.get("page_id")) in mine], skip) if framing else ():
        got = opened(ref, look)
        if got and got[0]["status"] != "none_printed":
            sheets.append((ref, *got))
    has = lambda g: g["status"] == "proven" or bool(g.get("datum"))
    for pid, f in framing.items():
        own, laid, said = grids.get(pid), [], []
        if own is None:
            continue
        for ref, g, ink in sheets:
            name = label(ref)
            if g["status"] != "proven":
                said.append(f"{name}: {g['why']}")
                continue
            fit = lay(f["columns"], f["walls"], f["ppi"], ink, name, f["sheet"])
            if fit["usable"]:
                put = fit.pop("to_plan")
                moved = dict(G.moved(g, put), ppi=f["ppi"])
                for ln in moved["lines"]:              # the sheet may be turned
                    (x0, y0), (x1, y1) = ln["p1_pt"], ln["p2_pt"]
                    ln["angle_deg"] = round(math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0, 3)
                laid.append((fit, moved, ref, name))
            else:
                said.append(fit["why"])
        laid.sort(key=lambda x: -x[0]["columns"])
        if has(own):
            words = next((w for fit, g, _r, name in laid for w in [_against(own, g, fit, name, f["sheet"])] if w), None)
            if words:
                own["against"] = words
            continue
        clash = next((w for fit, g, _r, name in laid[1:] for w in [_against(laid[0][1], g, fit, name, laid[0][3])] if w), None)
        if clash:                                      # two grid sheets that differ: which of them is built to is not ours to say
            said, laid = [f"{laid[0][3]} and {laid[1][3]} both draw a grid, and not the same one"], []
        if laid:
            fit, g, ref, name = laid[0]
            grids[pid] = dict(g, why=None, datum=None, **{"from": dict(fit, kind="layout", sheet=name, page_id=str(ref.get("page_id")), title=ref.get("sheet_title"))})
        elif said:
            own["why"] = f"{own['why']}. {'. '.join(said[:3])}"
    for a_pid, s_pids in floors:
        ppi = arch_scales.get(a_pid)
        if not a_pid or not ppi or a_pid in grids or any(has(grids[s]) for s in s_pids if s in grids):
            continue
        g = opened(refs.get(a_pid) or {"page_id": a_pid}, lambda pg: G.read_grids(pg, ppi, ink=True))
        if g and g["status"] == "proven":
            grids[a_pid] = dict(g, datum=None, **{"from": {"kind": "architect", "sheet": label(refs.get(a_pid) or {}), "page_id": a_pid, "rms_in": 0.0}})


__all__ = ["add", "candidates", "label", "lay", "source_words", "TITLE"]
