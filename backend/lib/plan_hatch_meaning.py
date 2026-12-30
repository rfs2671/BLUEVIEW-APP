"""WHAT A HATCHING ON A STRUCTURAL PLAN MEANS, so that nobody is sent to look at what the drawings themselves say.

The structural reader hands over the hatched, wall- or column-shaped bands it could not name, by style
(lib.plan_fill_styles). An engineer hatches a wall that stands UNDER the slab he draws with broken edges. Named here, in
this order, each by a proof or by a person, never by an assumption:

  1 THE SHEET BELOW   the band lies on a concrete wall or column that the structural plan of the floor below draws solid:
                      the same two faces, the same length, both sheets lined up by the columns they share. It IS that wall
  2 THE LEGEND        a structural sheet prints this very swatch with its words ("INDICATES WALL BELOW")
  3 A PERSON          one question a STYLE for a set of drawings, never one a place

A band that is named is concrete like any other from there on: a wall below meets every pipe and sleeve that goes down
through it (lib.plan_clash_concrete, `drawn_as` below), a wall on this floor meets the pipes along it too. A band nobody
named stays on the list as it was. Pure but for the pages the legend is looked for on."""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

BELOW, HERE, NOT, NOT_SURE = "below", "here", "not", "not_sure"
ANSWERS = (BELOW, HERE, NOT, NOT_SURE)
#: not an answer: the one that was given is taken back, and the question stands as if nobody had answered it (kept with who and when)
UNDO = "undo"
BUTTONS = {BELOW: "Concrete wall below", HERE: "Concrete wall on this floor", NOT: "Not concrete", NOT_SURE: "Not sure"}
QUESTION = "What does this hatching mean on the structural drawings?"
COLLECTION = "plan_hatch_answers"
KIND = "hatch_style"

#: the faces of the band and of the wall below agree within this (inches)
FACE_IN = 1.5
#: ... and the wall, with the columns in its line, stands under this share of the band's length; walls alone under this share
COVER, COVER_WALL = 0.9, 0.5
#: two sheets are lined up when this many columns, and this share of the sheet with fewer, stand at one shift within SHIFT_IN
COLUMNS_MIN, COLUMNS_SHARE, SHIFT_IN, SHIFT_MOST_IN = 4, 0.5, 1.0, 12.0
#: a band no longer than this, and no longer than this many times its thickness, is a column
COLUMN_MAX_IN, COLUMN_ASPECT = 48.0, 3.0
#: hatch lines nearer than this, or further than this, are another hatching (points)
FINE_PT, WIDE_PT = 3.0, 10.0
#: places shown in a question's picture
SHOWN = 3


# ---- the style
#: a legend's sample has its lines at the plan's spacing, or nearly (the larger over the smaller)
STEP_LIKE = 1.5


def hatched(a: dict) -> bool:
    return "hatching" in str(a.get("style") or "")


def style_key(a: dict) -> str:
    """The style of a band: how its edges are drawn, how dark it is, how close its lines stand. Two hatchings that differ in one of
    these are two questions: an answer about one is no answer about the other."""
    step = a.get("step_pt")
    return "|".join((str(a.get("style")), str(a.get("tone") or ""),
                     "" if step is None else "fine" if step < FINE_PT else "wide" if step > WIDE_PT else "usual"))


def style_words(a: dict) -> str:
    tone = {"grey": "light "}.get(str(a.get("tone") or ""), "")
    return f"{tone}{a.get('style')}"


# ---- the sheets

def _rank(level: Any) -> Optional[int]:
    from lib import plan_structural as S
    r = S._level_rank(str(level))
    return r if r is not None else {"CELLAR": 0, "BASEMENT": 0}.get(str(level))


def _pid(ref: Optional[dict]) -> str:
    return str((ref or {}).get("page_id") or "")


def _no(ref: Optional[dict]) -> str:
    return re.sub(r"\.00$", "", str((ref or {}).get("sheet_number") or "")) or "a structural sheet"


def _poly(p):
    from shapely.geometry import Polygon
    g = Polygon([(float(x), float(y)) for x, y in p])
    return g if g.is_valid else g.buffer(0)


class _Sheets:
    """The concrete each structural sheet of a set draws solid at its own level, once however many floors it stands for."""

    def __init__(self, structure: Sequence[dict], skips: Sequence[dict]):
        self.levels: Dict[Tuple, set] = defaultdict(set)
        self.members: Dict[Tuple, Dict[Tuple, Tuple[str, Any]]] = defaultdict(dict)
        self.ref: Dict[Tuple, dict] = {}
        self.like: Dict[Tuple, dict] = {}
        for r in structure or ():
            k = (r.get("track"), _pid(r.get("s_sheet")))
            if not k[1]:
                continue
            self.ref[k] = r["s_sheet"]
            self.levels[k].add(str(r.get("level")))
            self.like.setdefault((*k, _pid(r.get("a_sheet")), str(r.get("level"))), r)
            at = r.get("attrs") or {}
            if r.get("element") in ("column", "shear_wall") and at.get("material") == "concrete" and r.get("polygon_s") \
                    and (at.get("drawn_as") or "at_level") == "at_level":
                key = tuple(round(float(v), 1) for q in r["polygon_s"] for v in q)
                self.members[k].setdefault(key, (r["element"], _poly(r["polygon_s"])))
        for pr in skips or ():
            k = (pr.get("track"), _pid(pr.get("s_sheet")))
            self.ref.setdefault(k, pr.get("s_sheet") or {})
            self.levels[k] |= {str(v) for v in pr.get("levels") or ()}
        self._below: Dict[Tuple, List[Tuple]] = {}

    def solid(self, k: Tuple) -> List[Tuple[str, Any]]:
        return list(self.members[k].values()) if k in self.members else []

    def below(self, k: Tuple, ppi: float) -> List[Tuple[Tuple, float, float]]:
        """The structural sheets of the very next floor down, each with the shift that lays it on this one."""
        if k in self._below:
            return self._below[k]
        ranks = {q: [r for r in map(_rank, lv) if r is not None] for q, lv in self.levels.items() if q[0] == k[0]}
        mine = min(ranks.get(k) or [], default=None)
        out: List[Tuple[Tuple, float, float]] = []
        if mine is not None:
            under = [r for q, rs in ranks.items() if q != k for r in rs if r < mine]
            want = max(under, default=None)
            if want is not None and (want == mine - 1 or mine >= 10 ** 6):
                for q, rs in ranks.items():
                    if q != k and want in rs:
                        got = self._shift(k, q, ppi)
                        if got:
                            out.append((q, *got))
        self._below[k] = out
        return out

    def _shift(self, k: Tuple, q: Tuple, ppi: float) -> Optional[Tuple[float, float]]:
        """(dx, dy): `q`'s sheet moved so lies on `k`'s, by the columns both draw; None when they do not say it."""
        up, dn = ([(g.centroid.x, g.centroid.y) for el, g in self.solid(s) if el == "column"] for s in (k, q))
        if min(len(up), len(dn)) < COLUMNS_MIN:
            return None
        gaps = []
        for x, y in up:
            n = min(dn, key=lambda p: math.dist(p, (x, y)))
            if math.dist(n, (x, y)) <= SHIFT_MOST_IN * ppi:
                gaps.append((x - n[0], y - n[1]))
        if not gaps:
            return None
        best = max(gaps, key=lambda g: (sum(math.dist(g, o) <= SHIFT_IN * ppi for o in gaps), -math.hypot(*g)))
        same = [o for o in gaps if math.dist(best, o) <= SHIFT_IN * ppi]
        if len(same) < max(COLUMNS_MIN, COLUMNS_SHARE * min(len(up), len(dn))):
            return None
        return sum(o[0] for o in same) / len(same), sum(o[1] for o in same) / len(same)


def _band(a: dict):
    """(the band's outline, unit vector along it, across it, length, thickness), or None."""
    p = a.get("poly") or []
    if len(p) != 4:
        return None
    e = [math.dist(p[i], p[(i + 1) % 4]) for i in range(4)]
    i = 0 if e[0] >= e[1] else 1
    if min(e) <= 0:
        return None
    u = ((p[i + 1][0] - p[i][0]) / e[i], (p[i + 1][1] - p[i][1]) / e[i])
    return p, u, (-u[1], u[0]), e[i], e[(i + 1) % 4]


def _runs_on(areas: Sequence[dict], ppi: float) -> List[dict]:
    """A band broken by columns is one band: its pieces, drawn alike and in one line, have the line spacing of the longest. (A short
    piece that a second hatching lies on looks closer than it is, and would be asked about again.)"""
    out = list(areas)
    by: Dict[Tuple, List[Tuple[float, int, Any]]] = defaultdict(list)
    for i, a in enumerate(areas):
        b = _band(a) if ppi and hatched(a) and a.get("step_pt") is not None else None
        if b is not None:
            by[(a.get("style"), a.get("tone"))].append((b[3], i, b))
    for same in by.values():
        same.sort(key=lambda x: (-x[0], x[1]))
        for n, (_L, i, (p, u, _n, _l, _t)) in enumerate(same):
            for _M, j, (q, v, _m, _k, _s) in same[:n]:
                faces = [[(x - q[0][0]) * -v[1] + (y - q[0][1]) * v[0] for x, y in r] for r in (p, q)]
                if abs(u[0] * v[1] - u[1] * v[0]) <= 0.02 and min(abs(f(faces[0]) - f(faces[1])) for f in (min, max)) <= FACE_IN * ppi:
                    out[i] = dict(areas[i], step_pt=out[j]["step_pt"])
                    break
    return out


def _is_column(L: float, t: float, ppi: float) -> bool:
    return L <= COLUMN_MAX_IN * ppi and L <= COLUMN_ASPECT * t


def on_the_sheet_below(a: dict, solid: Sequence[Tuple[str, Any]], shift: Tuple[float, float], ppi: float) -> bool:
    """Does the band lie on concrete the sheet below draws solid: face on face, along its whole length?"""
    from shapely.affinity import translate
    got = _band(a)
    if got is None:
        return False
    p, u, n, L, t = got
    tol = FACE_IN * ppi
    band = _poly(p)
    look = band.buffer(2 * tol, join_style=2)
    along = lambda g: [q[0] * u[0] + q[1] * u[1] for q in g.exterior.coords]      # noqa: E731
    across = lambda g: [q[0] * n[0] + q[1] * n[1] for q in g.exterior.coords]      # noqa: E731
    s0, s1, c0, c1 = min(along(band)), max(along(band)), min(across(band)), max(across(band))
    column = _is_column(L, t, ppi)
    spans: Dict[str, List[Tuple[float, float]]] = {"column": [], "shear_wall": []}
    for el, g in solid:
        g = translate(g, *shift)
        if not g.intersects(look):
            continue
        for part in getattr(g.intersection(look), "geoms", None) or [g.intersection(look)]:
            if part.geom_type != "Polygon" or part.area <= 0:
                continue
            a0, a1, b0, b1 = min(along(part)), max(along(part)), min(across(part)), max(across(part))
            if column:
                if el == "column" and all(abs(v - w) <= tol for v, w in ((a0, s0), (a1, s1), (b0, c0), (b1, c1))):
                    return True
            elif el == "column":
                if min(b1, c1) - max(b0, c0) >= 0.6 * t:
                    spans[el].append((a0, a1))
            elif abs(b0 - c0) <= tol and abs(b1 - c1) <= tol:
                spans[el].append((a0, a1))
    if column:
        return False
    walls = _covered(spans["shear_wall"], s0, s1)
    return walls >= COVER_WALL * L and _covered(spans["shear_wall"] + spans["column"], s0, s1, FACE_IN * ppi) >= COVER * L


def _covered(spans: Sequence[Tuple[float, float]], a: float, b: float, gap: float = 0.0) -> float:
    n, at = 0.0, a
    for x, y in sorted(spans):
        x, y = max(x - gap, at), min(y + gap, b)
        if y > x:
            n, at = n + y - x, y
    return n


# ---- what each band is

def settle(structure: Sequence[dict], skips: Sequence[dict], legend: Optional[Dict[str, dict]] = None,
           answers: Optional[Dict[str, dict]] = None) -> Dict[str, Any]:
    """{"rows": the bands that are named, as concrete of the plan they lie on; "skips": the plan pairs without them and without what a
    person said is no concrete; "open": [(pair, band)] nobody named; "proved": {(set, style key): the sheets whose walls lie under it};
    "asked": {(set, sheet, style): the questions that cover every area of that style there, or None where one of them is in no question}}.
    `legend`: {id of a style (style_id): {"says", "sheet", "words"}}; `answers`: {id of a style: a person's answer}."""
    from lib import plan_structural as S
    sheets = _Sheets(structure, skips)
    rows: List[dict] = []
    out: List[dict] = []
    open_: List[Tuple[dict, dict]] = []
    proved: Dict[Tuple, Counter] = defaultdict(Counter)
    asked: Dict[Tuple, Optional[set]] = {}
    for pr in skips or ():
        k = (pr.get("track"), _pid(pr.get("s_sheet")))
        ppi = float(pr.get("ppi") or 0.0)
        kept, named = [], []
        for a in _runs_on(pr.get("areas") or [], ppi):
            if not hatched(a) or not ppi or _band(a) is None:
                kept.append(a)
                if a.get("style"):
                    asked[(pr.get("track"), _no(pr.get("s_sheet")), a["style"])] = None
                continue
            sid = style_id(pr.get("track"), a)
            under = next((q for q, dx, dy in sheets.below(k, ppi) if on_the_sheet_below(a, sheets.solid(q), (dx, dy), ppi)), None) \
                if "dashed" in str(a["style"]) else None
            said = (legend or {}).get(sid) or {}
            told = (answers or {}).get(sid) or {}
            if under is not None:
                proved[(pr.get("track"), style_key(a))][_no(sheets.ref[under])] += 1
                what, why = BELOW, f"{_no(pr.get('s_sheet'))} hatches it as a wall below, and {_no(sheets.ref[under])} draws it at that place"
            elif told.get("answer") in (BELOW, HERE, NOT):
                what = told["answer"]
                why = f"{told.get('answered_by_name') or 'a person'} said what this hatching on {_no(pr.get('s_sheet'))} means: {BUTTONS[what].lower()}"
            elif said.get("says") in (BELOW, HERE):
                what, why = said["says"], f"the legend on {said.get('sheet')} says what this hatching on {_no(pr.get('s_sheet'))} means: {BUTTONS[said['says']].lower()}"
            else:
                kept.append(a)
                open_.append((pr, a))
                ids = asked.setdefault((pr.get("track"), _no(pr.get("s_sheet")), a["style"]), set())
                if ids is not None:
                    ids.add(sid)
                continue
            named.append(a)
            if what != NOT:
                rows += _rows(pr, a, what, why, sheets, S)
        # the same band seen a second time by the search for solid shapes is that band
        if named:
            from shapely.ops import unary_union
            all_ = unary_union([_poly(a["poly"]).buffer(FACE_IN * ppi) for a in named])
            kept = [a for a in kept if not (a.get("ink") and a.get("polys") and unary_union([_poly(p) for p in a["polys"]]).within(all_.buffer(FACE_IN * ppi)))]
        out.append(dict(pr, areas=kept) if named else pr)
    return {"rows": rows, "skips": out, "open": open_, "proved": {k: dict(v) for k, v in proved.items()}, "asked": asked}


def cover(not_checked: Sequence[dict], settled: Dict[str, Any]) -> None:
    """Every line of the list whose areas are all asked about by the questions carries them (`hatch_questions`): it is not asked about again on its own."""
    for n in not_checked:
        ids = (settled.get("asked") or {}).get((n.get("track"), n.get("structural_sheet"), n.get("fill_style"))) if n.get("fill_style") else None
        if ids:
            n["hatch_questions"] = sorted(ids)


def _rows(pr: dict, a: dict, what: str, why: str, sheets: "_Sheets", S) -> List[dict]:
    p, u, _n, L, t = _band(a)
    ppi = float(pr["ppi"])
    el = "column" if _is_column(L, t, ppi) else "shear_wall"
    out = []
    for lv in pr.get("levels") or ():
        like = sheets.like.get((pr.get("track"), _pid(pr.get("s_sheet")), _pid(pr.get("a_sheet")), str(lv))) or {}
        reg = like.get("registration") or pr.get("registration")
        pa = S.to_arch(p, reg)
        if pa is None:
            continue
        out.append({**{k: like[k] for k in ("emit_version", "file_version") if k in like}, "track": pr.get("track"), "level": str(lv), "element": el,
                    "tag": None, "label": f"{(pr.get('s_sheet') or {}).get('sheet_number')} {el}", "s_sheet": pr.get("s_sheet"),
                    "a_sheet": pr.get("a_sheet"), "polygon_s": p, "polygon_a": pa, "placement": "placed", "refused": None, "registration": reg,
                    "structure_note": why, "attrs": {
                        "material": "concrete", "drawn_as": "below" if what == BELOW else "at_level", "length_in": round(L / ppi, 1),
                        "thickness_in": round(t / ppi, 1), "line_style": "hatched", "named_by": why,
                        **({"size_in": f"{t / ppi:.0f}x{L / ppi:.0f}"} if el == "column" else {})}})
    return out


# ---- the legend

#: a legend's line in the words it is made of, spaces or none (outlined lettering is read without them): nothing else in it, or it is not understood
_SAID = re.compile(r"(?:INDICATES?|DENOTES?|NEW|CONCRETE|CONC|REINFORCED|RC|CIP|STRUCTURAL|SHEAR|FOUNDATION|FDN|THE|OF|AND|OR|WALLS?|COLUMNS?|COLS?|"
                   r"BELOW|UNDER|THIS|FLOOR|SLAB|LEVEL)+")
#: a swatch is no longer than this, and between these across (points); its words start within WORDS_PT of it, in this wide a line
SWATCH_LONG_PT, SWATCH_PT, WORDS_PT, LINE_PT = 200.0, (5.0, 45.0), 40.0, 330.0
#: sheets of a set looked at for the legend
LEGEND_PAGES = 6


def legend_means(text: str) -> Optional[str]:
    """What a legend's words say a hatching is, only where every word of them is known: BELOW, HERE, or None."""
    t = re.sub(r"[^A-Z]", "", re.sub(r"\([^)]*\)", "", str(text or "").upper()))
    if not t or not _SAID.fullmatch(t) or not re.search(r"WALL|COL", t):
        return None
    if re.search(r"BELOW|UNDER", t):
        return BELOW
    return HERE if "CONC" in t or "SHEAR" in t else None


def swatches(page) -> List[dict]:
    """The small hatched samples of a sheet: {"box", "style", "tone", "step_pt"}."""
    import numpy as np
    from scipy.spatial import cKDTree
    from lib import plan_fill_styles as F
    from lib import plan_structural_concrete as SC
    S = F._strokes(page)
    if len(S) < F.MIN_STROKES:
        return []
    mid = np.stack([(S[:, 0] + S[:, 2]) / 2, (S[:, 1] + S[:, 3]) / 2], 1)
    parent = list(range(len(S)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, j in cKDTree(mid).query_pairs(WIDE_PT):
        parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(len(S)):
        groups[find(i)].append(i)
    straight = [(it[1], it[2]) for d in page.drawings if not d.get("filled") for it in d["items"] if it[0] == "l"]
    out = []
    for g in groups.values():
        if len(g) < F.MIN_STROKES:
            continue
        P = np.vstack([S[g][:, :2], S[g][:, 2:4]])
        poly, _th = SC._min_area_rect(P)
        side = [math.dist(poly[i], poly[(i + 1) % 4]) for i in range(4)]
        if not SWATCH_PT[0] <= min(side) <= SWATCH_PT[1] or max(side) > SWATCH_LONG_PT:
            continue
        th = S[g, 4]
        off = np.minimum(np.abs(th - np.median(th)), 180 - np.abs(th - np.median(th)))
        if (off > 4.0).mean() > 0.1:
            continue                                       # crossed or mixed: another hatching
        solid = 0
        for i in range(4):
            a, b = poly[i], poly[(i + 1) % 4]
            u = ((b[0] - a[0]) / side[i], (b[1] - a[1]) / side[i])
            t = lambda q: ((q[0] - a[0]) * u[0] + (q[1] - a[1]) * u[1], abs(-(q[0] - a[0]) * u[1] + (q[1] - a[1]) * u[0]))      # noqa: E731
            solid += any(t(p)[1] <= 1.5 and t(q)[1] <= 1.5 and abs(t(q)[0] - t(p)[0]) >= 0.8 * side[i] for p, q in straight
                         if min(p[0], q[0]) - 2 <= max(a[0], b[0]) and max(p[0], q[0]) + 2 >= min(a[0], b[0])
                         and min(p[1], q[1]) - 2 <= max(a[1], b[1]) and max(p[1], q[1]) + 2 >= min(a[1], b[1]))
        out.append({"box": [round(float(v), 1) for v in (*P.min(axis=0), *P.max(axis=0))],
                    "style": f"diagonal hatching with {'solid' if solid >= 3 else 'dashed'} edges", **F.tone_and_step(S[g])})
    return out


def _words_beside(page, box, read=None) -> str:
    """The line of words right of a swatch: the sheet's own text, or where its lettering is drawn as strokes, what is read off the picture."""
    x0, y0, x1, y1 = box
    line = sorted((w[1], w[0]) for w in getattr(page, "words", None) or [] if x1 < w[1] <= x1 + LINE_PT and y0 - 2 <= w[2] <= y1 + 2)
    if line:
        return " ".join(t for _x, t in line) if line[0][0] <= x1 + 2 * WORDS_PT else ""
    import io
    from lib import plan_ocr_cache
    if read is None:
        from lib.plan_takeoff import _read_engine as read
    pad = max(0.0, (18.0 - (y1 - y0)) / 2)
    img = page.render((x1 + 1.0, max(0.0, y0 - pad), min(x1 + LINE_PT, float(page.width)), min(y1 + pad, float(page.height))), 200)
    buf = io.BytesIO()
    img.convert("L").save(buf, "PNG")
    got = plan_ocr_cache.read_through(buf.getvalue(), read, params="legend1") or []
    return " ".join(t for _x, t in sorted((min(p[0] for p in b), t) for b, t, _s in got))


def legend_of(settled: Dict[str, Any], pages: Sequence[dict], open_page: Callable[[dict], Any], read=None) -> Dict[str, dict]:
    """{id of a style: {"says", "words", "sheet", "page_id", "box"}} for the styles nothing named yet, from the swatches the structural
    sheets print. `says` is None where the words are not understood; two swatches of one style that say two things say nothing."""
    from lib import plan_sheet_kind as K
    want: Dict[Any, Dict[Tuple, str]] = defaultdict(dict)
    steps: Dict[str, List[float]] = defaultdict(list)
    on: Dict[Any, List[str]] = defaultdict(list)
    for pr, a in settled.get("open") or ():
        want[pr.get("track")][tuple(style_key(a).split("|"))] = style_id(pr.get("track"), a)
        steps[style_id(pr.get("track"), a)].append(float(a.get("step_pt") or 0.0))
        on[pr.get("track")].append(_pid(pr.get("s_sheet")))
    out: Dict[str, dict] = {}
    for track, styles in want.items():
        mine = [p for p in pages if p.get("track") == track]
        look = K.structural_notes_pages(mine) + [p for p in mine if _pid(p) in on[track]]
        found: Dict[str, List[dict]] = defaultdict(list)
        for p in list({_pid(p): p for p in look}.values())[:LEGEND_PAGES]:
            pg = open_page(p)
            try:
                if getattr(pg, "too_dense", False):
                    continue
                for s in swatches(pg):
                    sid = styles.get(tuple(style_key(s).split("|")))
                    # lines twice as close as on the plan are another hatching's
                    if sid and not any(max(v, s["step_pt"]) <= STEP_LIKE * min(v, s["step_pt"]) for v in steps[sid]):
                        continue
                    words = _words_beside(pg, s["box"], read) if sid else ""
                    if re.search(r"[A-Za-z]{3}", words):
                        found[sid].append({"says": legend_means(words), "words": words[:120], "sheet": _no(p), "page_id": _pid(p), "box": s["box"]})
            finally:
                if hasattr(pg, "close"):
                    pg.close()
        for sid, got in found.items():
            says = {g["says"] for g in got}
            out[sid] = dict(next((g for g in got if g["says"]), got[0]), says=says.pop() if len(says) == 1 else None)
    return out


# ---- the question

def style_id(track: Any, a: dict) -> str:
    return "hatch_" + hashlib.sha1(f"{track}|{style_key(a)}".encode()).hexdigest()[:16]


def questions(settled: Dict[str, Any], crossings: Optional[Dict[Tuple, int]] = None, legend: Optional[Dict[str, dict]] = None) -> List[dict]:
    """ONE question for each hatching of a set of drawings that nothing names, the one most pipes go through first. `crossings`:
    {(set, structural sheet, style): how many places something goes through it}."""
    by: Dict[str, List[Tuple[dict, dict]]] = defaultdict(list)
    for pr, a in settled.get("open") or ():
        by[style_id(pr.get("track"), a)].append((pr, a))
    out = []
    for sid, got in by.items():
        pr0, a0 = got[0]
        key = (pr0.get("track"), style_key(a0))
        sheets = list(dict.fromkeys(_no(pr.get("s_sheet")) for pr, _a in got))
        n = len({(_pid(pr.get("s_sheet")), tuple(a["box"])) for pr, a in got})
        seen, places = set(), []
        for pr, a in sorted(got, key=lambda g: (sum(p["sheet"] == _no(g[0].get("s_sheet")) for p in places), -max(g[1]["size_in"]))):
            at = (_pid(pr.get("s_sheet")), tuple(a["box"]))
            if at in seen or len(places) >= SHOWN:
                continue
            seen.add(at)
            places.append(_place(pr, a))
        near = settled.get("proved") or {}
        like = next((v for (t, k), v in near.items() if t == key[0] and k.split("|")[:2] == key[1].split("|")[:2]), None)
        out.append({"id": sid, "kind": KIND, "track": pr0.get("track"), "style": key[1], "title": style_words(a0), "question": QUESTION,
                    "answers": [{"value": v, "label": BUTTONS[v]} for v in ANSWERS], "sheets": sheets, "count": n, "places": places,
                    "hint": f"The same kind of hatching elsewhere in this set lies on walls that {_and(sorted(like))} draws." if like else None,
                    "legend": (legend or {}).get(sid), "crossed": sum((crossings or {}).get((pr0.get("track"), s, a0.get("style")), 0) for s in sheets),
                    "geometry_hash": hashlib.sha1(repr(sorted((_no(pr.get("s_sheet")), [round(v) for v in a["box"]]) for pr, a in got)).encode()).hexdigest()[:16]})
    out.sort(key=lambda q: (-q["crossed"], -q["count"], q["id"]))
    for i, q in enumerate(out, 1):
        q["number"], q["of"] = i, len(out)
    return out


def crossings(not_checked: Sequence[dict]) -> Dict[Tuple, int]:
    """{(set, structural sheet, style): the places of the list where something goes through a band of it}."""
    out: Dict[Tuple, int] = defaultdict(int)
    for n in not_checked:
        if n.get("fill_style") and n.get("crosses"):
            out[(n.get("track"), n.get("structural_sheet"), n["fill_style"])] += int(n.get("places") or 1)
    return out


def _and(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else f"{', '.join(xs[:-1])} and {xs[-1]}"


def _place(pr: dict, a: dict) -> dict:
    from lib import plan_structural as S
    pa = S.to_arch(a["poly"], pr.get("registration"))
    return {"sheet": _no(pr.get("s_sheet")), "page_id": _pid(pr.get("s_sheet")), "poly": a["poly"], "levels": list(pr.get("levels") or ()),
            "plan": _no(pr.get("a_sheet")), "plan_page_id": _pid(pr.get("a_sheet")) if pa else None, "plan_poly": pa}


#: a picture shows this much of the sheet round a band, and no more than this much of a long one (points)
ROUND_PT, LONG_PT = 60.0, 420.0


def cuts(q: dict) -> List[dict]:
    """The pictures of a question: its places on the structural sheets, then the legend's swatch: {"page_id", "box", "ring", "said"}."""
    out = []
    for p in q.get("places") or []:
        xs, ys = [v[0] for v in p["poly"]], [v[1] for v in p["poly"]]
        b = [min(xs), min(ys), max(xs), max(ys)]
        for i in (0, 1):                             # the middle of a long band is enough to see what it looks like
            if b[i + 2] - b[i] > LONG_PT:
                m = (b[i] + b[i + 2]) / 2
                b[i], b[i + 2] = m - LONG_PT / 2, m + LONG_PT / 2
        w, h = max(b[2] - b[0] + 2 * ROUND_PT, 260.0), max(b[3] - b[1] + 2 * ROUND_PT, 150.0)
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        out.append({"page_id": p["page_id"], "box": [x - w / 2, y - h / 2, x + w / 2, y + h / 2], "ring": p["poly"], "said": f"{p['sheet']}, the structural plan"})
    g = q.get("legend")
    if g:
        b = g["box"]
        out.append({"page_id": g["page_id"], "box": [b[0] - 20, b[1] - 25, b[2] + 300, b[3] + 25], "said": f"The legend on {g['sheet']}",
                    "ring": [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]})
    return out


def render(cuts_: Sequence[dict], open_page: Callable[[str], Any]) -> Tuple[bytes, int, int]:
    import io
    from PIL import ImageDraw
    from lib.plan_clash_concrete import clamp_box, one_picture
    tiles = []
    for c in cuts_:
        pg = open_page(c["page_id"])
        try:
            b = clamp_box(c["box"], pg.width, pg.height)
            dpi = max(60, min(170, int(900 * 72 / max(b[2] - b[0], 1.0))))
            img = pg.render(tuple(b), dpi).convert("RGB")
        finally:
            pg.close()
        k = dpi / 72.0
        ring = [((x - b[0]) * k, (y - b[1]) * k) for x, y in c["ring"]]
        ImageDraw.Draw(img).line(ring + ring[:1], fill=(220, 30, 30), width=3)
        tiles.append((img, c["said"]))
    out = one_picture(tiles)
    buf = io.BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue(), out.width, out.height


def answer_doc_id(project_id: Any, question_id: Any) -> str:
    """THE _id of a style's one answer document."""
    return "hatchq:" + hashlib.sha1(f"{project_id}|{question_id}".encode()).hexdigest()[:24]


def rev_of(q: dict, answers: Dict[str, dict]) -> int:
    a = (answers or {}).get(q["id"])
    return 0 if not a else int(a.get("rev") or 1)


def evidence_hash(q: dict, answers: Dict[str, dict]) -> str:
    return hashlib.sha1(repr([q["id"], q["geometry_hash"], rev_of(q, answers)]).encode()).hexdigest()[:16]


def make_answer(project_id: Any, company_id: Any, q: dict, answer: str, *, user_id: str, name: str, role: str, now: Any) -> dict:
    return {"project_id": str(project_id), "company_id": company_id, "question_id": q["id"], "answer": None if answer == UNDO else answer, "track": q["track"],
            "style": q["style"], "sheets": q["sheets"], "geometry_hash": q["geometry_hash"], "answered_by": user_id, "answered_by_name": name,
            "answered_by_role": role, "answered_at": now}


def person_question(q: dict, answers: Dict[str, dict]) -> dict:
    """The question as the screen gets it: what was answered, by whom, and what a stale screen is told apart by."""
    from lib import plan_column_questions as cq
    a = (answers or {}).get(q["id"]) or {}
    a = a if a.get("answer") else None               # (never answered, or taken back)
    return {**q, "answer": (a or {}).get("answer"), "provenance": cq.provenance(a) if a else None, "rev": rev_of(q, answers),
            "evidence_hash": evidence_hash(q, answers), **({"applies": "at the next reading of the drawings"} if a and a.get("answer") != NOT_SURE else {})}


__all__ = ["settle", "cover", "legend_of", "crossings", "questions", "style_key", "style_id", "hatched", "on_the_sheet_below", "person_question", "make_answer", "evidence_hash", "rev_of",
           "answer_doc_id", "BUTTONS", "ANSWERS", "COLLECTION", "QUESTION"]
