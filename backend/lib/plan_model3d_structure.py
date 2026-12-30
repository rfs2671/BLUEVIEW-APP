"""THE STRUCTURE OF THE 3D: how deep a beam is drawn, and the slab each floor stands on.

A BEAM of floor n's framing plan carries floor n's slab (the rule of lib.plan_clash_beam_floor), so it hangs under floor n's line. It is drawn as deep as
the set's beam schedule prints it; a beam with no printed depth stays the flat outline it was, and says so.

A FLOOR SLAB is a plate over the outline of the floor's own walls and of the walls of the floor under it, with the openings a framing plan draws in it and
the stairs that come up through it cut out, and so are the elevator shafts, trash chutes and stairs that its own plan and the plan of the floor under it
both draw at one place (lib.plan_shafts). Its thickness is the one a person confirmed for it (lib.plan_deck_height). Where nobody confirmed one, the
plate is thin and says that its thickness is not confirmed: no thickness is ever taken from a drawing in silence.

Nothing here is a quantity, and no other reader looks at these parts. Pure: stored rows in, plain data out."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

Pt = Tuple[float, float]

#: a plate with no confirmed thickness is drawn this thin
THIN_FT = 2.0 / 12.0
#: the top of a plate lies this much under the floor line, so that it and what stands on the line are not two faces in one place
UNDER_LINE_FT = 0.02
#: the outline of a floor: its walls on squares of this size, gaps in them up to twice CLOSE_FT wide closed (a door, a balcony door, a wall that was not read)
CELL_FT, CLOSE_FT = 0.25, 4.0
#: a piece of outline smaller than this is a shed or a stray wall, not a floor
LEAST_SF = 60.0
#: the kinds of part a floor's outline is made of
OUTLINE_KINDS = frozenset(("wall", "shear_wall", "bearing_wall", "braced_frame", "column", "door", "opening"))


def beam_depth(attrs: Optional[dict]) -> Optional[float]:
    """The depth a schedule of the set prints for this beam, in inches; None when it prints none."""
    a = attrs or {}
    d = a.get("depth_in") if a.get("schedule") else None
    return float(d) if d and 0 < float(d) < 240 else None


#: a light steel member as its maker names it: 800S162-54 is 8.00 in deep
_STUD = re.compile(r"(?<!\d)(\d{3,4})S\d{3}-\d{2,3}(?!\d)")


def member_depth(attrs: Optional[dict]) -> Optional[Tuple[float, str]]:
    """(depth in inches, the name it is read from) of a light steel joist or beam whose printed size is a maker's name. A mark such as 10SW10 is a name of the
    job's own, and no depth."""
    a = attrs or {}
    said = str(a.get("size") or "") or (str(a.get("default") or "") if "U.O.N" in str(a.get("size_from") or "").upper() else "")
    m = _STUD.search(said)
    return (int(m.group(1)) / 100.0, m.group(0)) if m else None


def hung(attrs: Optional[dict], line: float, slab_ft: float) -> Optional[Tuple[float, float, str]]:
    """(bottom, top, words) of a beam whose depth is printed: a concrete beam's depth counts from the floor line, a light steel one lies under the slab."""
    top, deep = line - UNDER_LINE_FT - slab_ft, beam_depth(attrs)
    if deep:
        words = f"{deep:g} in deep as the {attrs['schedule']} prints it, hung from the line of the floor it carries - " + "height not confirmed"
        return (line - deep / 12.0, top, words) if top - (line - deep / 12.0) > 0.05 else None
    got = member_depth(attrs)
    return (top - got[0] / 12.0, top, f"{got[0]:g} in deep as its size {got[1]} says, drawn right under the slab it carries - height not confirmed") if got else None


def thicknesses(answers: Iterable[dict], level_record: Optional[dict]) -> Dict[str, Dict[str, Any]]:
    """{level token: {"in", "by"}}: the slab thickness a person confirmed for the slab a floor stands on. The question is asked of the storey under it, and an
    answer stands only while the drawings print the same height for that storey as when it was given."""
    from lib import plan_deck_height as dh
    rows = {str(e.get("key")): e for a in answers or () if a.get("kind") == dh.FLOORS_KIND for e in a.get("floors") or ()}
    out: Dict[str, Dict[str, Any]] = {}
    if not rows:
        return out
    storeys = dh.keyed_storeys(dh.levels_from_record(level_record or {}) or {})
    for iv, key in storeys:
        e = rows.get(key)
        if not e or e.get("answer") != "pick" or not iv.get("to_token"):
            continue
        a = dh.from_stored(e, key)
        then = ((e.get("evidence") or {}).get(key) or {}).get("f2f")
        t = a.get("picked_slab_in")
        if not t or then is None or iv.get("inches") is None or abs(float(then) - float(iv["inches"])) > 1e-6:
            continue
        out[str(iv["to_token"])] = {"in": float(t), "by": e.get("answered_by_name")}
    return out


def _closed(rects: Sequence[Tuple[float, float, float, float]], polys: Sequence[Sequence[Pt]], ppf: float) -> List[List[Pt]]:
    """The outer outlines of what the walls enclose, as rings of points. Walls stand on small squares, gaps up to a door's width and a little more are closed,
    and what the outside cannot reach is inside. Edges are put back on the faces of the walls they came from."""
    import cv2
    import numpy as np
    pts = [q for r in rects for q in ((r[0], r[1]), (r[2], r[3]))] + [q for p in polys for q in p]
    cell, pad = CELL_FT * ppf, int(CLOSE_FT / CELL_FT) + 3
    x0, y0 = min(q[0] for q in pts) - pad * cell, min(q[1] for q in pts) - pad * cell
    w, h = int((max(q[0] for q in pts) - x0) / cell) + pad + 2, int((max(q[1] for q in pts) - y0) / cell) + pad + 2
    if w * h > 12_000_000:
        return []
    m = np.zeros((h, w), np.uint8)
    for a, b, c, d in rects:
        i0, j0 = int(round((min(a, c) - x0) / cell)), int(round((min(b, d) - y0) / cell))
        i1, j1 = max(i0 + 1, int(round((max(a, c) - x0) / cell))), max(j0 + 1, int(round((max(b, d) - y0) / cell)))
        m[j0:j1, i0:i1] = 1
    for p in polys:
        cv2.fillPoly(m, [np.round((np.array(p) - (x0, y0)) / cell - 0.5).astype(np.int32)], 1)
    k = np.ones((2 * int(CLOSE_FT / CELL_FT) + 1,) * 2, np.uint8)
    far = cv2.dilate(m, k)
    rings, _ = cv2.findContours(far, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(far, rings, -1, 1, cv2.FILLED)
    inside = cv2.erode(far, k)
    # what closes nothing is no floor: a row of columns or a wall on its own, with hardly more ground inside its outline than it stands on itself
    n, of = cv2.connectedComponents(inside, connectivity=4)
    whole, stood = np.bincount(of.ravel(), minlength=n), np.bincount(of[m > 0], minlength=n)
    inside[~(whole > 2 * stood)[of]] = 0
    # four small squares for each, so that the line between two squares can be told
    big = np.repeat(np.repeat(inside, 4, 0), 4, 1)
    rings, _ = cv2.findContours(big, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    xs = np.unique(np.array([v for r in rects for v in (r[0], r[2])] or [0.0]))
    ys = np.unique(np.array([v for r in rects for v in (r[1], r[3])] or [0.0]))

    def to(v: float, faces) -> float:
        near = float(faces[np.abs(faces - v).argmin()])
        return near if abs(near - v) <= 1.1 * cell else v
    out = []
    for r in rings:
        r = cv2.approxPolyDP(r, 5.0, True)[:, 0, :]
        if len(r) < 3:
            continue
        ring = [(to(x0 + (float(i) + 0.5) / 4 * cell, xs), to(y0 + (float(j) + 0.5) / 4 * cell, ys)) for i, j in r]
        if abs(area(ring)) >= LEAST_SF * ppf * ppf:
            out.append(ring)
    return out


def area(ring: Sequence[Pt]) -> float:
    return sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring))) / 2.0


def cut(outer: Sequence[Sequence[Pt]], holes: Sequence[Sequence[Pt]]) -> Tuple[List[List[Pt]], List[Tuple[Pt, Pt]]]:
    """(the faces of a plate as four-cornered pieces, the lines of its edge): everything inside an `outer` ring and in no hole. Rings may overlap one another."""
    edges, ys = [], set()
    for n, ring in enumerate([*outer, *holes]):
        for i in range(len(ring)):
            a, b = ring[i - 1], ring[i]
            ys.update((a[1], b[1]))
            if a[1] != b[1]:
                edges.append((*(a if a[1] < b[1] else b), *(b if a[1] < b[1] else a), n))
    at = lambda e, y: e[0] + (e[2] - e[0]) * (y - e[1]) / (e[3] - e[1])                   # noqa: E731
    for i, e in enumerate(edges):                                                        # where two edges cross, a strip ends
        for f in edges[:i]:
            lo, hi = max(e[1], f[1]), min(e[3], f[3])
            if hi - lo > 1e-9:
                p, q = at(e, lo) - at(f, lo), at(e, hi) - at(f, hi)
                if p * q < 0:
                    ys.add(lo + (hi - lo) * p / (p - q))
    faces, rim, before = [], [], []
    lines = sorted(ys)
    n_out = len(outer)
    for y0, y1 in zip(lines, lines[1:]):
        if y1 - y0 < 1e-6:
            continue
        mid, on, solid, start, now = (y0 + y1) / 2.0, set(), False, None, []
        for e in sorted((e for e in edges if e[1] < mid < e[3]), key=lambda e: at(e, mid)):
            on ^= {e[4]}
            is_ = any(n < n_out for n in on) and not any(n >= n_out for n in on)
            if is_ != solid:
                if is_:
                    start = e
                else:
                    a, b = (at(start, y0), at(start, y1)), (at(e, y0), at(e, y1))
                    if max(b[0] - a[0], b[1] - a[1]) > 1e-6:
                        faces.append([(a[0], y0), (b[0], y0), (b[1], y1), (a[1], y1)])
                        rim += [((a[0], y0), (a[1], y1)), ((b[0], y0), (b[1], y1))]
                        now.append((a[0], b[0], a[1], b[1]))
                solid = is_
        rim += [((p, y0), (q, y0)) for p, q in _apart([(v[2], v[3]) for v in before], [(v[0], v[1]) for v in now])]
        before = now
        last = y1
    if before:
        rim += [((v[2], last), (v[3], last)) for v in before]
    return faces, rim


def _apart(a: Sequence[Tuple[float, float]], b: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Where exactly one of two lists of stretches of a line covers it."""
    cuts = sorted({v for s in (*a, *b) for v in s})
    inside = lambda s, x: any(p < x < q for p, q in s)                                  # noqa: E731
    return [(p, q) for p, q in zip(cuts, cuts[1:]) if q - p > 1e-6 and inside(a, (p + q) / 2) != inside(b, (p + q) / 2)]


#: a box on two floors is one shaft when this much of the smaller lies in the other
ALIKE = 0.75
#: a floor's plate is named as a part only when the floor over it stands on this much more ground, as a share of its own
PART = 0.25


def under_of(level: str, levels: Dict[str, dict], known: Iterable[str]) -> Optional[str]:
    """The floor right under a level, of those `known`: the one whose ceiling is its line; where the lower floor has no height, the one its number names."""
    line = (levels.get(level) or {}).get("bottom")
    got = next((k for k, v in levels.items() if k != level and line is not None and v.get("top") is not None and abs(v["top"] - line) < 1e-6), None)
    m = re.match(r"FLOOR_(\d+)$", level)
    if got is None and m and int(m.group(1)) > 1:
        got = f"FLOOR_{int(m.group(1)) - 1}"
    return got if got in set(known) else None


def wells(drawn: Dict[str, List[Tuple[str, Sequence[float]]]], levels: Dict[str, dict]) -> Dict[str, List[Tuple[str, List[Pt]]]]:
    """{level: [(what, outline)]}: where that floor's slab is open, because its own plan and the plan of the floor under it draw the same shaft at one place.
    `drawn`: {level: [(what, box)]} in the frame of the parts. What only one of the two floors draws cuts nothing."""
    from lib.plan_shafts import alike
    out: Dict[str, List[Tuple[str, List[Pt]]]] = {}
    for lvl in drawn:
        low = under_of(lvl, levels, drawn)
        for what, a in drawn[lvl] if low and lvl in levels else ():
            b = max((q for w, q in drawn[low] if w == what), key=lambda q: alike(a, q), default=None)
            if b is not None and alike(a, b) >= ALIKE:
                x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
                out.setdefault(lvl, []).append((what, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))
    return out


def _part_in(ring: Sequence[Pt], others: Sequence[Sequence[Pt]]) -> float:
    """How much of a small outline lies in any of the others, told on a net of points."""
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    pts = [(min(xs) + (max(xs) - min(xs)) * (i + 0.5) / 12, min(ys) + (max(ys) - min(ys)) * (j + 0.5) / 12) for i in range(12) for j in range(12)]
    pts = [p for p in pts if _in(p, ring)]
    return sum(any(_in(p, o) for o in others) for p in pts) / len(pts) if pts else 0.0


def _in(p: Pt, ring: Sequence[Pt]) -> bool:
    odd = False
    for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]]):
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) / (y1 - y0) * (x1 - x0):
            odd = not odd
    return odd


def _short_of(own: Sequence[Sequence[Pt]], over: Sequence[Sequence[Pt]], ppf: float) -> Optional[Tuple[float, float]]:
    """(the ground of a plate, the ground the floor over it stands on), sq ft, when the plate leaves out a good part of that ground."""
    if not own or not over:
        return None
    pts, step = [q for r in (*own, *over) for q in r], 2.0 * ppf
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    net = [(x0 + (i + 0.5) * step, y0 + (j + 0.5) * step) for i in range(int((max(p[0] for p in pts) - x0) / step) + 1) for j in range(int((max(p[1] for p in pts) - y0) / step) + 1)]
    if len(net) > 60_000:
        return None
    a, b = [any(_in(p, r) for r in own) for p in net], [any(_in(p, r) for r in over) for p in net]
    missing, mine, all_ = sum(v and not u for u, v in zip(a, b)) * 4.0, sum(a) * 4.0, sum(b) * 4.0
    return (mine, all_) if missing > PART * mine else None


def slabs(elements: Sequence[dict], levels: Dict[str, dict], openings: Dict[str, List[Sequence[Pt]]], confirmed: Dict[str, Dict[str, Any]],
          ppf: float, shafts: Optional[Dict[str, List[Tuple[str, List[Pt]]]]] = None) -> List[Dict[str, Any]]:
    """One plate for each floor that has walls or columns in the model: [{"level", "outer", "holes", "z0", "z1", "said", "cuts", "confirmed", "part"}], in the frame of
    the parts. `shafts`: what `wells` says. "part": what _short_of says of it against the floor over it. `openings`: {level: outlines of the holes a framing plan draws in that floor's slab}. A floor whose walls enclose nothing gets none."""
    by: Dict[str, Tuple[list, list]] = {}
    for e in elements:
        if e["kind"] in OUTLINE_KINDS and not (e.get("extra") or {}).get("above_opening"):
            r, p = by.setdefault(e["level"], ([], []))
            for sh in e["shapes"]:
                if sh[0] == "rect":
                    r.append(tuple(sh[1:5]))
                elif sh[0] == "prism":
                    p.append(list(sh[1]))
    outline = {lvl: _closed(r, p, ppf) if r or p else [] for lvl, (r, p) in by.items()}
    out = []
    for lvl in sorted(outline, key=lambda k: levels[k]["bottom"]):
        line = levels[lvl]["bottom"]
        under = next((k for k in outline if k != lvl and abs(levels[k]["top"] - line) < 1e-6), None)
        outer = outline[lvl] + (outline[under] if under else [])
        if not outer:
            continue
        stairs = [list(sh[1]) for e in elements if e["kind"] == "stair" and (e.get("extra") or {}).get("level_to") == lvl for sh in e["shapes"] if sh[0] == "prism"]
        drawn = [list(q) for q in openings.get(lvl) or ()]
        c = confirmed.get(lvl)
        t = c["in"] / 12.0 if c else THIN_FT
        cuts = [f"{len(drawn)} opening{'s' if len(drawn) > 1 else ''} the framing plan draws in it"] if drawn else []
        if stairs:
            n = len({(e.get("extra") or {}).get("stair_no") for e in elements if e["kind"] == "stair" and (e.get("extra") or {}).get("level_to") == lvl})
            cuts.append(f"{n} stair{'s' if n > 1 else ''} that come{'' if n > 1 else 's'} up through it")
        more: List[Tuple[str, List[Pt]]] = []
        for what, ring in (shafts or {}).get(lvl) or ():                          # what is cut out already is not told twice
            if _part_in(ring, drawn + stairs + [r for _w, r in more]) < 0.5:
                more.append((what, ring))
        for what, many in (("elevator", "elevator shafts"), ("trash chute", "trash chutes")):
            n = sum(w == what for w, _r in more)
            if n:
                cuts.append(f"{n} {many if n > 1 else many[:-1]}")
        if any(w == "stair" for w, _r in more):
            cuts.append("the stairs this floor and the floor under it both draw")
        over = next((k for k in outline if k != lvl and abs(levels[k]["bottom"] - levels[lvl]["top"]) < 1e-6), None)
        said = (f"{c['in']:g} in thick, as {c['by'] or 'a person'} confirmed." if c else
                "Drawn thin: nobody has confirmed how thick this slab is.")
        said += " Its edge follows the walls. " + (f"Cut out: {', '.join(cuts[:-1]) + ' and ' * (len(cuts) > 1) + cuts[-1]}." if cuts else "No opening in it was read.")
        out.append({"level": lvl, "outer": outer, "holes": drawn + stairs + [r for _w, r in more], "z0": line - UNDER_LINE_FT - t, "z1": line - UNDER_LINE_FT, "said": said,
                    "confirmed": c, "openings": len(drawn), "part": _short_of(outer, outline.get(over) or (), ppf), "size": f"{c['in']:g}\"" if c else None})
    return out


def draw_plate(mesh, outer: Sequence[Sequence[Pt]], holes: Sequence[Sequence[Pt]], y0: float, y1: float) -> None:
    """The plate into a mesh. `outer` and `holes` are in the file's own feet (x, z)."""
    faces, rim = cut(outer, holes)
    for f in faces:
        f = f if abs(f[0][0] - f[1][0]) > 1e-6 else f[1:] + f[:1]      # (a piece that begins in a point is told its side from its other end)
        mesh.quad(*[(x, y1, z) for x, z in f], (0, 1, 0))
        mesh.quad(*[(x, y0, z) for x, z in f], (0, -1, 0))
    for (xa, za), (xb, zb) in rim:
        nx, nz = zb - za, xa - xb
        ln = math.hypot(nx, nz)
        if ln > 1e-6:
            mesh.quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (nx / ln, 0, nz / ln))
