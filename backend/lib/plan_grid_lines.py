"""THE BUILDING'S GRID LINES, read from a framing plan and PROVEN against the dimensions the plan prints between them.

A grid line is a long line whose end meets a round (or many-sided) bubble holding a short name. Lines of one direction are a family: 1 2 3, A B C.
Nothing here is believed for how it looks: the distance measured between two grid lines must be the distance the sheet prints between them, the
printed figure standing halfway between the two lines, outside the plan among the bubbles or along them. Lines tied together by such agreements are
PROVEN together; a line no printed figure reaches is left out and named; a figure that contradicts the drawing at the same place refuses the line.
Lines at any angle are read the same way (the distance is square to the family); a grid drawn as an arc is never straightened: it is named and
refused.

A line may have its COORDINATE for a name (X 25'-0", Y -50'-0": a layout sheet). Such a name proves itself by the drawing: the distance between two lines must be
the difference of their names, and a line that stands elsewhere than its name says is left out and named.

Pure: a page's drawings and word boxes in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a grid's name: 1, 12, A, AA, A1, 2.5, A.1, B', 3a
NAME = re.compile(r"^(?:[A-Z]{1,2}|\d{1,2})(?:[.\-]?\d{1,2}|[A-Za-z]|')?$")
#: bubble radius (points) and how near a line's end comes to its rim
R_MIN, R_MAX, RIM_PT = 5.0, 40.0, 2.5
#: the line points at the bubble's centre within this (points)
AIM_PT = 1.5
#: dashes of one line stand on one line within this, and no gap between them is longer than this (points)
ON_LINE_PT, GAP_PT = 0.6, 60.0
#: a grid line is at least this long (points): a bubble with a short stub is a section mark or a door tag
LONG_PT = 100.0
#: lines within this many degrees run one way; two families cross at no less than CROSS_DEG
SAME_DEG, CROSS_DEG = 0.15, 25.0
#: a printed distance agrees with the drawing within this (real inches, and share of it): a figure is printed to the 1/8 in
AGREE_IN, AGREE_SHARE = 0.375, 0.0015
#: its figure stands within this of the middle between the two lines (points, or this share of the distance)
MID_PT, MID_SHARE = 8.0, 0.06
#: a printed distance is at least this (in): two lines an inch apart prove nothing
MIN_IN = 12.0


def _bubbles(drawings: Sequence[dict]) -> List[Tuple[float, float, float]]:
    from lib import plan_stacks as S
    out: List[Tuple[float, float, float]] = []
    for d in drawings:
        r = d.get("rect")
        if r:
            w, h = r[2] - r[0], r[3] - r[1]
            if not (2 * R_MIN - 1 <= max(w, h) <= 2 * R_MAX + 1) or abs(w - h) > 0.12 * max(w, h):
                continue
        try:
            c = S.circle_of(d) or S.ring_of(d) or _polygon(d)
        except Exception:
            c = None
        if c and R_MIN <= c[2] <= R_MAX and not any(math.dist(c[:2], q[:2]) < 1.0 for q in out):
            out.append((float(c[0]), float(c[1]), float(c[2])))
    return out


def _polygon(d: dict) -> Optional[Tuple[float, float, float]]:
    """A closed regular outline (a hexagon, a circle drawn in short chords) as its circle."""
    pts = [p for it in d.get("items") or () if it[0] == "l" for p in (it[1], it[2])]
    if len(pts) < 12 or any(it[0] != "l" for it in d["items"]) or math.dist(pts[0], pts[-1]) > 0.6:
        return None
    x0, y0, x1, y1 = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    r = [math.dist(p, (cx, cy)) for p in pts]
    return (cx, cy, max(r)) if max(r) - min(r) <= 0.08 * max(r) else None


def _name(boxes, c) -> Optional[str]:
    cx, cy, r = c
    got = [b for b in boxes if math.dist(((b[1] + b[3]) / 2, (b[2] + b[4]) / 2), (cx, cy)) <= 0.75 * r]
    t = "".join(str(b[0]).strip() for b in sorted(got, key=lambda b: (b[1], b[2])))
    return t if t and NAME.match(t) else None


#: a coordinate as a name: a letter, what sets it apart, its sign, feet and inches
_COORD_NAME = re.compile(r"^([A-Z])\s*([-=:]?)\s*([-+]?)\s*((\d{1,4}(?:\.\d{1,2})?)'(?:\s*-?\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\")?)$")


def _coordinate_name(boxes, c) -> Optional[Tuple[str, str, float]]:
    """(name, letter, inches) of a bubble that holds a coordinate, on one line or on two ("X-" over 25'-0"). A dash that ends the letter's own word sets it apart;
    any other dash is a minus."""
    got = [b for b in boxes if str(b[0]).strip() and math.dist(((b[1] + b[3]) / 2, (b[2] + b[4]) / 2), c[:2]) <= c[2]]
    if not got:
        return None
    way = str(got[0][5] if len(got[0]) > 5 else "ltr")
    at = {"btt": lambda x, y: (x, -y), "ttb": lambda x, y: (-x, y), "rtl": lambda x, y: (-y, -x)}.get(way, lambda x, y: (y, x))
    rows: List[List[tuple]] = []
    for b in sorted(got, key=lambda b: at((b[1] + b[3]) / 2, (b[2] + b[4]) / 2)):
        v = at((b[1] + b[3]) / 2, (b[2] + b[4]) / 2)
        if rows and v[0] - rows[-1][0][0] <= 0.2 * c[2]:
            rows[-1].append((*v, b))
        else:
            rows.append([(*v, b)])
    words = [str(q[2][0]).strip().translate({0x2019: "'", 0x201D: '"', 0x201C: '"', 0x2013: "-", 0x2212: "-"}) for r in rows for q in sorted(r, key=lambda q: q[1])]
    m = _COORD_NAME.match(" ".join(words))
    if not m or m.group(8) and not int(m.group(8)):
        return None
    minus = m.group(3) == "-" or m.group(2) == "-" and not re.match(r"^[A-Z]-$", words[0])
    v = 12 * float(m.group(5)) + int(m.group(6) or 0) + (int(m.group(7)) / int(m.group(8)) if m.group(7) else 0.0)
    return f"{m.group(1)} {'-' if minus and v else ''}{m.group(4)}", m.group(1), -v if minus else v


def _segments(drawings) -> List[Tuple[float, float, float, float]]:
    return [(it[1][0], it[1][1], it[2][0], it[2][1]) for d in drawings for it in d.get("items") or () if it[0] == "l"]


class _Near:
    """Segments by the cells their two ends stand in."""

    def __init__(self, segs, cell=40.0):
        self.cell, self.at = cell, defaultdict(list)
        for s in segs:
            for x, y, u, v in ((s[0], s[1], s[2], s[3]), (s[2], s[3], s[0], s[1])):
                self.at[(int(x // cell), int(y // cell))].append((x, y, u, v))

    def ends(self, cx, cy, r):
        c = self.cell
        for i in range(int((cx - r) // c), int((cx + r) // c) + 1):
            for j in range(int((cy - r) // c), int((cy + r) // c) + 1):
                yield from self.at.get((i, j), ())


def _direction(near: _Near, c) -> List[Tuple[float, float]]:
    """The ways lines leave the bubble straight out from its centre: unit vectors, one per way."""
    cx, cy, r = c
    out: List[Tuple[float, float, float]] = []
    for x, y, u, v in near.ends(cx, cy, r + RIM_PT + 1):
        L = math.dist((x, y), (u, v))
        if L < 3.0 or abs(math.dist((x, y), (cx, cy)) - r) > RIM_PT:
            continue
        ux, uy = (u - x) / L, (v - y) / L
        if ux * (x - cx) + uy * (y - cy) <= 0 or abs((x - cx) * uy - (y - cy) * ux) > AIM_PT:
            continue
        k = next((i for i, o in enumerate(out) if o[0] * ux + o[1] * uy > 0.9995), None)
        if k is None:
            out.append((ux, uy, L))
        elif L > out[k][2]:
            out[k] = (ux, uy, L)
    return [(a, b) for a, b, _l in out]


def _on_ink(near: _Near, c, u) -> Tuple[float, float]:
    """Where the line itself leaves the rim: a bubble may stand a point or two beside the line it names, and the line is what is laid out."""
    ends = [(math.dist((x, y), (v, w)), x, y) for x, y, v, w in near.ends(c[0], c[1], c[2] + RIM_PT + 1)
            if abs(math.dist((x, y), c[:2]) - c[2]) <= RIM_PT and (v - x) * u[0] + (w - y) * u[1] > 0.9995 * math.dist((x, y), (v, w)) > 0
            and abs((x - c[0]) * u[1] - (y - c[1]) * u[0]) <= AIM_PT]
    return max(ends)[1:] if ends else (c[0] + u[0] * c[2], c[1] + u[1] * c[2])


def _reach(segs, c, u) -> Tuple[float, float]:
    """(how far the line runs from the bubble's centre, its own direction's correction) following its dashes over their gaps."""
    cx, cy, r = c
    on = []
    for x0, y0, x1, y1 in segs:
        a, b = (x0 - cx) * u[0] + (y0 - cy) * u[1], (x1 - cx) * u[0] + (y1 - cy) * u[1]
        if max(a, b) <= r:
            continue
        if abs((x0 - cx) * u[1] - (y0 - cy) * u[0]) > ON_LINE_PT + 0.002 * abs(a) or abs((x1 - cx) * u[1] - (y1 - cy) * u[0]) > ON_LINE_PT + 0.002 * abs(b):
            continue
        on.append((min(a, b), max(a, b)))
    end = r + RIM_PT
    for a, b in sorted(on):
        if a - end > GAP_PT:
            break
        end = max(end, b)
    return end, 0.0


def _is_length(text: str):
    from lib.plan_dimensions import find
    t = str(text).replace("’", "'").replace("”", '"').replace("“", '"').strip().strip("()")
    if "'" not in t and '"' not in t:
        return None
    f = find(t)
    if len(f) != 1 or len(f[0].dims) != 1 or f[0].dims[0].unit != "in" or len(f[0].text.strip()) < len(t) - 1:
        return None
    v = float(f[0].dims[0].value)
    return (t, v) if v >= MIN_IN else None


def printed_lengths(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """[{text, inches, x, y}]: every feet-and-inches figure, also where the drawing keeps it as two or three words on one line (9'-9 and 1/2")."""
    out, used = [], set()
    rows = [b for b in boxes if str(b[0]).strip()]
    for i, b in enumerate(rows):
        if i in used or not re.search(r"\d", str(b[0])):
            continue
        flat = str(b[5] if len(b) > 5 else "ltr") in ("ltr", "rtl", "")
        h = (b[4] - b[2]) if flat else (b[3] - b[1])
        group = [i]
        if "'" in str(b[0]).replace("’", "'"):
            while len(group) < 3:
                last = rows[group[-1]]
                nxt = None
                for j, q in enumerate(rows):
                    if j in group or j in used or str(q[5] if len(q) > 5 else "ltr") != str(b[5] if len(b) > 5 else "ltr") or not re.match(r"^[-\d/ ]+[\"”]?$", str(q[0])):
                        continue
                    if flat:
                        ok = abs((q[2] + q[4]) / 2 - (last[2] + last[4]) / 2) <= 0.4 * h and -0.2 * h <= q[1] - last[3] <= 0.8 * h
                    else:
                        ok = abs((q[1] + q[3]) / 2 - (last[1] + last[3]) / 2) <= 0.4 * h and (-0.2 * h <= last[2] - q[4] <= 0.8 * h or -0.2 * h <= q[2] - last[4] <= 0.8 * h)
                    if ok:
                        nxt = j
                        break
                if nxt is None:
                    break
                group.append(nxt)
        for n in range(len(group), 0, -1):
            g = group[:n]
            got = _is_length(" ".join(str(rows[k][0]) for k in g))
            if got:
                bx = [rows[k] for k in g]
                x0, y0, x1, y1 = min(q[1] for q in bx), min(q[2] for q in bx), max(q[3] for q in bx), max(q[4] for q in bx)
                out.append({"text": got[0], "inches": got[1], "x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "h": h, "flat": flat})
                used.update(g)
                break
    return out


def read_grids(page, scales: Any, ink: bool = False) -> Dict[str, Any]:
    """`_read_at` with the sheet's own scale. A sheet that prints two scales (a plan and a detail) is read at each: the scale at which its grid
    agrees with its dimensions is the plan's, and when two do, neither is."""
    each = [float(v) for v in ([scales] if isinstance(scales, (int, float)) else scales or ()) if v]
    if not each:
        return _read_at(page, None, ink)
    got = [_read_at(page, v, ink) for v in each[:4]]
    proven = [g for g in got if g["status"] == "proven"]
    if len(proven) > 1:
        return dict(got[0], status="not_proven", lines=[], checks=[], why="the sheet prints two scales and its grid agrees with both")
    return proven[0] if proven else got[0]


def _read_at(page, ppi: Optional[float], ink: bool = False) -> Dict[str, Any]:
    """{"status": "proven" | "not_proven" | "none_printed", "why", "ppi", "lines": [{name, family, p1_pt, p2_pt, angle_deg}], "checks", "left_out"} in the
    page's own points. `ppi`: page points per real inch. `ink`: a line's place is taken from the line and not from the middle of its bubble (always so where the
    names are coordinates)."""
    none = {"status": "none_printed", "why": "the sheet draws no grid line that ends in a bubble with a name", "lines": [], "checks": [], "left_out": []}
    boxes, drawings = page.directed_word_boxes, page.drawings
    named, coords, inside = [], {}, []
    for c in _bubbles(drawings):
        n = _name(boxes, c)
        k = None if n else _coordinate_name(boxes, c)
        if k:
            n, coords[k[0]] = k[0], k[1:]
            inside.append(c)
        if n:
            named.append((c, n))
    if not named:
        return none
    segs = _segments(drawings)
    near = _Near(segs)
    found, bent, open_ = [], [], []
    for c, n in named:
        ways = []
        for u in _direction(near, c):
            at = _on_ink(near, c, u) if ink or n in coords else None
            e = _reach(segs, (at[0] - u[0] * c[2], at[1] - u[1] * c[2], c[2]) if at else c, u)[0]
            if e - c[2] >= LONG_PT:
                ways.append((u, e, at))
        if len(ways) == 1:
            u, e, at = ways[0]
            found.append({"name": n, "c": c, "u": u, "end": e, **({"at": at} if at else {})})
        elif not ways and _arc_leaves(drawings, c):
            bent.append(n)
        else:
            open_.append((c, n))
    if len(found) < 2:
        return dict(none, left_out=[{"name": n, "why": "its line is curved"} for n in bent])
    fams, alone = _families(found)
    out: Dict[str, Any] = {"status": "not_proven", "why": None, "ppi": ppi, "lines": [], "checks": [], "left_out": [{"name": n, "why": "its line is curved"} for n in bent]
                           + [{"name": f["name"], "why": "no line runs beside it, so nothing printed can prove its place"} for f in alone] + _not_followed(open_, found, near)}
    if not ppi:
        return dict(out, why="the scale of the sheet was not read, so its grid could not be measured")
    lengths = [t for t in printed_lengths(boxes) if not any(math.dist((t["x"], t["y"]), c[:2]) <= c[2] for c in inside)]
    for k, fam in enumerate(fams):
        good, checks, left = _prove_names(fam, coords, lengths, ppi) if any(f["name"] in coords for f in fam) else _prove(fam, lengths, ppi)
        out["checks"] += checks
        out["left_out"] += left
        for g in good:
            deg = math.degrees(math.atan2(g["u"][1], g["u"][0])) % 180.0
            out["lines"].append({"name": g["name"], "family": k, "p1_pt": [round(v, 2) for v in g["p1"]], "p2_pt": [round(v, 2) for v in g["p2"]],
                                 "angle_deg": round(deg, 3), "curved": False})
    _right_across([ln for ln in out["lines"] if ln["name"] in coords], out["lines"])
    ang = sorted({(ln["family"], ln["angle_deg"]) for ln in out["lines"]})
    if any(_cross(a[1], b[1]) >= CROSS_DEG for a in ang for b in ang):
        out["status"] = "proven"
    else:
        out["why"] = ("grid lines are drawn, but only one direction agrees with the dimensions printed between them" if out["lines"] else
                      "grid lines are drawn, but no printed dimension between two of them agrees with the drawing")
    return out


def _cross(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _arc_leaves(drawings, c) -> bool:
    cx, cy, r = c
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] == "c" and math.dist(it[1], it[4]) >= 40.0 and any(abs(math.dist(p, (cx, cy)) - r) <= RIM_PT for p in (it[1], it[4])):
                return True
    return False


#: a bubble of a grid is about as large as the bubbles whose lines were followed (share), and it stands this near (its radii) beside its own line's axis when the
#: line's other end was followed
LIKE_BUBBLE, BESIDE_R = 0.06, 3.0


def _not_followed(open_: Sequence[tuple], found: Sequence[dict], near: "_Near") -> List[Dict[str, str]]:
    """The bubbles with a grid's name whose line was not found (a leader bent aside, a line cut short): the line is on the sheet all the same, and a second
    line may have its name. A bubble at the other end of a line that was followed is that line's own."""
    out = []
    for c, n in open_:
        if not any(abs(f["c"][2] - c[2]) <= LIKE_BUBBLE * f["c"][2] for f in found):
            continue
        if not any(abs(math.dist((x, y), c[:2]) - c[2]) <= RIM_PT and math.dist((u, v), c[:2]) > c[2] + RIM_PT for x, y, u, v in near.ends(c[0], c[1], c[2] + RIM_PT + 1)):
            continue                                            # nothing leaves its rim: a room's or a door's number
        if any(f["name"] == n and abs((c[0] - f["c"][0]) * f["u"][1] - (c[1] - f["c"][1]) * f["u"][0]) <= BESIDE_R * c[2] for f in found):
            continue
        out.append({"name": n, "why": "its line could not be followed"})
    return out


def _families(found: List[dict]) -> Tuple[List[List[dict]], List[dict]]:
    """(the lines that run one way, direction by direction, the lines that run alone)"""
    fams: List[List[dict]] = []
    for f in found:
        a = math.degrees(math.atan2(f["u"][1], f["u"][0])) % 180.0
        k = next((i for i, g in enumerate(fams) if _cross(a, g[0]["a"]) <= SAME_DEG), None)
        f["a"] = a
        if k is None:
            fams.append([f])
        else:
            fams[k].append(f)
    out = []
    for g in fams:
        a = max(g, key=lambda f: f["end"])["a"]
        n = (-math.sin(math.radians(a)), math.cos(math.radians(a)))
        u = (math.cos(math.radians(a)), math.sin(math.radians(a)))
        lines: List[dict] = []
        for f in g:
            cx, cy, r = f["c"]
            p1 = f.get("at") or (cx + f["u"][0] * r, cy + f["u"][1] * r)
            off = p1[0] * n[0] + p1[1] * n[1] if f.get("at") else cx * n[0] + cy * n[1]
            p2 = (p1[0] + f["u"][0] * (f["end"] - r), p1[1] + f["u"][1] * (f["end"] - r))
            same = next((q for q in lines if q["name"] == f["name"] and abs(q["off"] - off) <= 1.0), None)
            if same:                                   # a bubble at each end of one line
                pts = sorted((same["p1"], same["p2"], p1, p2), key=lambda p: p[0] * u[0] + p[1] * u[1])
                same["p1"], same["p2"] = pts[0], pts[-1]
                same["c"].append((cx, cy))
            else:
                lines.append({"name": f["name"], "off": off, "u": u, "n": n, "p1": p1, "p2": p2, "c": [(cx, cy)]})
        out.append(sorted(lines, key=lambda q: q["off"]))
    return [g for g in out if len(g) >= 2], [ln for g in out if len(g) < 2 for ln in g]


def _prove(fam: List[dict], lengths: Sequence[dict], ppi: float) -> Tuple[List[dict], List[dict], List[dict]]:
    """(lines proven together, the checks, [{name, why}] left out) for the parallel lines of one family."""
    n, u = fam[0]["n"], fam[0]["u"]
    names = [f["name"] for f in fam]
    twice = {x for x in names if names.count(x) > 1}
    parent = list(range(len(fam)))

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    checks, wrong = [], defaultdict(list)
    rows: List[Tuple[int, int, dict, float]] = []
    for i in range(len(fam)):
        for j in range(i + 1, len(fam)):
            gap = fam[j]["off"] - fam[i]["off"]
            real = gap / ppi
            if real < MIN_IN:
                continue
            mid = (fam[i]["off"] + fam[j]["off"]) / 2
            for t in lengths:
                if abs(t["x"] * n[0] + t["y"] * n[1] - mid) <= max(MID_PT, min(MID_SHARE * gap, 3 * MID_PT)):
                    rows.append((i, j, t, real))
    good_rows = [(i, j, t, real) for i, j, t, real in rows if abs(t["inches"] - real) <= max(AGREE_IN, AGREE_SHARE * real)]
    at = [t["x"] * u[0] + t["y"] * u[1] for _i, _j, t, _r in good_rows]
    for i, j, t, real in good_rows:
        if find(i) != find(j):
            parent[find(i)] = find(j)
        checks.append({"from": fam[i]["name"], "to": fam[j]["name"], "printed_text": t["text"], "printed_in": round(t["inches"], 3),
                       "measured_in": round(real, 2), "ok": True})
    # a figure in the same string of figures as those that agree, halfway between two neighbours, that says another distance: the drawing and
    # its figure differ, and which is right is not ours to say
    for i, j, t, real in rows:
        if j != i + 1 or any(g[0] == i and g[1] == j for g in good_rows):
            continue
        s = t["x"] * u[0] + t["y"] * u[1]
        if any(abs(s - q) <= 0.6 * t["h"] for q in at):
            wrong[i].append((j, t, real))
            checks.append({"from": fam[i]["name"], "to": fam[j]["name"], "printed_text": t["text"], "printed_in": round(t["inches"], 3),
                           "measured_in": round(real, 2), "ok": False})
    groups = defaultdict(list)
    for i in range(len(fam)):
        groups[find(i)].append(i)
    # two wings of a building have a grid each, and no figure runs from the one to the other: every string of lines that its own figures tie together is proven
    best = sorted(i for g in groups.values() if len(g) >= 2 for i in g)
    left = []
    if not best:
        return [], checks, [{"name": f["name"], "why": "no printed dimension proves its place"} for f in fam]
    for i, f in enumerate(fam):
        if i not in best or f["name"] in twice:
            left.append({"name": f["name"], "why": "two lines have this name" if f["name"] in twice else
                         "the dimension printed beside it does not agree with the drawing" if wrong.get(i) or any(i == j for v in wrong.values() for j, _t, _r in v)
                         else "no printed dimension proves its place"})
    return [fam[i] for i in best if fam[i]["name"] not in twice], checks, left


def _prove_names(fam: List[dict], coords: Dict[str, Tuple[str, float]], lengths: Sequence[dict], ppi: float) -> Tuple[List[dict], List[dict], List[dict]]:
    """`_prove` for lines that have their coordinate for a name: the most lines that all stand as far apart as their names say are proven together, and a line a
    printed figure contradicts while none agrees with it is not. Where two groups are equally many, none is believed."""
    from lib.plan_sleeve_places import feet
    good, checks, left = _prove(fam, lengths, ppi)
    ids = [i for i, f in enumerate(fam) if f["name"] in coords]
    letters = [coords[fam[i]["name"]][0] for i in ids]
    main = max(sorted(set(letters)), key=letters.count)
    ids = [i for i, a in zip(ids, letters) if a == main]
    at, says = {i: fam[i]["off"] / ppi for i in ids}, {i: coords[fam[i]["name"]][1] for i in ids}
    sets = {}
    for way in (1.0, -1.0):
        for i in ids:
            g = frozenset(j for j in ids if abs((at[j] - at[i]) - way * (says[j] - says[i])) <= max(AGREE_IN, AGREE_SHARE * abs(says[j] - says[i])))
            sets.setdefault(g, (way, i))
    most = max(map(len, sets))
    best = [g for g in sets if len(g) == most]
    best = best[0] if len(best) == 1 and len({says[i] for i in best[0]}) >= 2 else frozenset()
    bad = {n for c in checks if not c["ok"] for n in (c["from"], c["to"])} - {n for c in checks if c["ok"] for n in (c["from"], c["to"])}
    ok = [f for i, f in enumerate(fam) if (i in best and f["name"] not in bad) or (f["name"] not in coords and f in good)]
    why = {x["name"]: x["why"] for x in left if x["name"] not in coords}
    for i, f in enumerate(fam):
        if f in ok or f["name"] not in coords:
            continue
        w = "no other line stands as far from it as their names say"
        if i in best:
            w = "the dimension printed beside it does not agree with the drawing"
        elif i in ids and best:
            way, k = sets[best]
            j = min(best, key=lambda j: abs(says[j] - says[i]) or 1e9)
            w = f"its name says {feet(abs(says[i] - says[j]))} from {fam[j]['name']}, and it is drawn {feet(abs(at[i] - at[j]))} from it" if abs(abs(says[i] - says[j]) - abs(at[i] - at[j])) > 0.1 else f"it is drawn on the other side of {fam[j]['name']} than its name says"
        elif i not in ids:
            w = f"it runs with the {main} lines"
        why[f["name"]] = w
    return ok, checks, [{"name": n, "why": w} for n, w in why.items()]


def _right_across(lines: Sequence[dict], every: Sequence[dict]) -> None:
    """A coordinate is the same all over the building, however short its line is drawn: such lines run as far as any line of the sheet."""
    for ln in lines:
        (x0, y0), (x1, y1) = ln["p1_pt"], ln["p2_pt"]
        L = math.dist((x0, y0), (x1, y1)) or 1.0
        u = ((x1 - x0) / L, (y1 - y0) / L)
        t = [(p[0] - x0) * u[0] + (p[1] - y0) * u[1] for q in every for p in (q["p1_pt"], q["p2_pt"])]
        ln["p1_pt"], ln["p2_pt"] = ([round(x0 + u[0] * v, 2), round(y0 + u[1] * v, 2)] for v in (min(t), max(t)))


def moved(grids: Dict[str, Any], place) -> Dict[str, Any]:
    """The same grids on another sheet: `place(x, y)` puts a point of the framing plan on it."""
    return dict(grids, lines=[dict(ln, p1_pt=[round(v, 3) for v in place(*ln["p1_pt"])], p2_pt=[round(v, 3) for v in place(*ln["p2_pt"])]) for ln in grids["lines"]])


# ── a plan without grid lines that prints the coordinates of its columns ────

_COORD = re.compile(r"^([XY])\s*[:=]\s*(-?)(?:(\d{1,3})')?(?:\s*-?\s*(\d{1,2})(?:\s+(\d)/(\d{1,2}))?\")?$")
#: a printed coordinate belongs to a column this near (points), and agrees within this (real inches: they are printed to the inch)
COORD_REACH_PT, COORD_IN = 120.0, 1.0
#: a column drawn farther than this (real inches) from the place printed nearest it has another column's figure beside it: nothing is said of it
DRAWN_OFF_IN = 24.0
#: the figures of a column that name another point of it than the rest do (its lower left corner where the others name the upper left): within this of a
#: corner it really has, a turned column's included. The sheet prints whole inches, both ways
CORNER_IN = 1.5
#: columns whose two printed coordinates give ONE zero: at least this many, this share of the columns read, and how much rarer any other zero must be
DATUM_MIN, DATUM_SHARE, DATUM_OTHER = 8, 0.6, 0.7
#: the point of a column its coordinates may name
_POINTS = {"centre": (0.5, 0.5), "upper left corner": (0.0, 0.0), "upper right corner": (1.0, 0.0), "lower left corner": (0.0, 1.0), "lower right corner": (1.0, 1.0)}


def _coordinate(text: str) -> Optional[Tuple[str, float]]:
    m = _COORD.match(str(text).replace("’", "'").replace("”", '"').strip())
    if not m or (m.group(3) is None and m.group(4) is None):
        return None
    v = 12 * int(m.group(3) or 0) + int(m.group(4) or 0) + (int(m.group(5)) / int(m.group(6)) if m.group(5) else 0.0)
    return m.group(1), -v if m.group(2) else v


def read_datum(boxes: Sequence[tuple], columns: Sequence[Sequence[Sequence[float]]], ppi: Optional[float]) -> Optional[Dict[str, Any]]:
    """The zero point of a framing plan that prints X and Y at its columns instead of drawing grid lines: {"at_pt", "columns", "of", "names", "y_up"} in the
    page's points. `columns`: the outlines of the columns the structural pass read on that page.

    Which point of a column the coordinates name (its centre, a corner) the sheet does not say, and columns all of one size would fit any of them, each with
    another zero. So every point is tried, and one zero is believed only when most of the columns give it, both ways, and no other point or zero comes near
    it in number: columns turned the other way, or of another size, tell the right one from the rest."""
    if not ppi or not columns:
        return None
    got: Dict[str, List[Tuple[float, float, float]]] = {"X": [], "Y": []}
    for b in boxes:
        c = _coordinate(b[0])
        if c:
            got[c[0]].append((c[1], (b[1] + b[3]) / 2, (b[2] + b[4]) / 2))
    pairs = []
    for vx, x, y in got["X"]:                                      # the Y is printed right under or over its X
        near = [(abs(y - b) + abs(x - a) * 0.2, vy, (y + b) / 2) for vy, a, b in got["Y"] if abs(y - b) <= 14 and abs(x - a) <= 30]
        if near:
            _d, vy, ym = min(near)
            pairs.append((vx, vy, x, ym))
    if len(pairs) < DATUM_MIN:
        return None
    outline = {(round(min(p[0] for p in q), 1), round(min(p[1] for p in q), 1), round(max(p[0] for p in q), 1), round(max(p[1] for p in q), 1)): q for q in columns}
    boxes_ = sorted(outline)
    tol = COORD_IN * ppi
    tops = []
    for name, (fx, fy) in _POINTS.items():
        for up in (True, False):
            zero = [(x0 + fx * (x1 - x0) - vx * ppi, y0 + fy * (y1 - y0) + (vy if up else -vy) * ppi, i, k) for i, (vx, vy, x, y) in enumerate(pairs)
                    for k, (x0, y0, x1, y1) in enumerate(boxes_) if math.dist((x, y), ((x0 + x1) / 2, (y0 + y1) / 2)) <= COORD_REACH_PT]
            for z in zero:
                ag = [q for q in zero if abs(q[0] - z[0]) <= tol and abs(q[1] - z[1]) <= tol]
                tops.append((min(len({q[2] for q in ag}), len({q[3] for q in ag})), z[:2], ag, name, up))
    if not tops:
        return None
    n, at, ag, name, up = max(tops, key=lambda t: t[0])
    other = max((t[0] for t in tops if math.dist(t[1], at) > 3 * tol or t[4] != up), default=0)
    if n < DATUM_MIN or n < DATUM_SHARE * len(boxes_) or other > DATUM_OTHER * n:
        return None
    xs, ys = sorted(q[0] for q in ag), sorted(q[1] for q in ag)
    zero = (float(xs[len(xs) // 2]), float(ys[len(ys) // 2]))
    # the columns that are drawn off the place printed at them: each with the figure nearest it, by how much (inches, right and down the page)
    fx, fy = _POINTS[name]
    off, turned = [], 0
    for k, (x0, y0, x1, y1) in enumerate(boxes_):
        if any(q[3] == k for q in ag):
            continue
        mid = ((x0 + x1) / 2, (y0 + y1) / 2)
        d = sorted((math.dist((x, y), mid), i) for i, (_vx, _vy, x, y) in enumerate(pairs) if not any(q[2] == i for q in ag))
        if d and d[0][0] <= COORD_REACH_PT:
            vx, vy, _x, _y = pairs[d[0][1]]
            dx, dy = (x0 + fx * (x1 - x0) - zero[0]) / ppi - vx, (y0 + fy * (y1 - y0) - zero[1]) / ppi + (vy if up else -vy)
            says = (zero[0] + vx * ppi, zero[1] - (vy if up else -vy) * ppi)
            if min(math.dist(says, p[:2]) for p in [*outline[boxes_[k]], mid]) <= CORNER_IN * ppi:
                turned += 1                                        # it stands where it is printed: the figures name another corner of it
            elif COORD_IN < math.hypot(dx, dy) <= DRAWN_OFF_IN:
                off.append({"x_in": vx, "y_in": vy, "dx_in": round(dx, 1), "dy_in": round(dy, 1), "at_pt": [round(mid[0], 2), round(mid[1], 2)]})
    return {"at_pt": [round(zero[0], 2), round(zero[1], 2)], "columns": n, "of": len(boxes_), "names": name, "y_up": up, "ppi": ppi, "corner": turned, "off": sorted(off, key=lambda o: (o["x_in"], o["y_in"]))}


def to_datum(at: Sequence[float], zero: Sequence[float], y_up: bool, ppi: float) -> Dict[str, Dict[str, Any]]:
    """The sheet's own X and Y of a point."""
    x, y = (at[0] - zero[0]) / ppi, (zero[1] - at[1]) / ppi * (1 if y_up else -1)
    return {"x": {"grid": "X", "side": "right" if x >= 0 else "left", "distance_in": round(abs(x), 3), "foot_pt": [round(zero[0], 2), round(at[1], 2)]},
            "y": {"grid": "Y", "side": ("above" if y >= 0 else "below") if y_up else ("below" if y >= 0 else "above"), "distance_in": round(abs(y), 3), "foot_pt": [round(at[0], 2), round(zero[1], 2)]}}


#: a point is dimensioned to a line only where the line runs (points past its drawn end that are still beside it)
PAST_END_PT = 120.0


def twice(lines: Sequence[dict], left_out: Sequence[dict] = ()) -> List[str]:
    """The names more than one line of the sheet has (two wings of a building may each have a line 1): a dimension to such a name says no place. A line that is
    left out because it could not be proven is on the sheet all the same, and its name counts."""
    names = [ln["name"] for ln in lines]
    names += sorted({str(x["name"]) for x in left_out if str(x["name"]) in names})
    return sorted({n for n in names if names.count(n) > 1})


def _meet(a: dict, b: dict) -> bool:
    """Whether two lines cross where both are drawn, or a little past their ends: the lines of one wing do."""
    (x0, y0), (x1, y1), (u0, v0), (u1, v1) = a["p1_pt"], a["p2_pt"], b["p1_pt"], b["p2_pt"]
    d = (x1 - x0) * (v1 - v0) - (y1 - y0) * (u1 - u0)
    if abs(d) < 1e-9:
        return False
    s = ((u0 - x0) * (v1 - v0) - (v0 - y0) * (u1 - u0)) / d
    t = ((u0 - x0) * (y1 - y0) - (v0 - y0) * (x1 - x0)) / d
    past = [PAST_END_PT / max(math.dist(q["p1_pt"], q["p2_pt"]), 1e-6) for q in (a, b)]
    return -past[0] <= s <= 1 + past[0] and -past[1] <= t <= 1 + past[1]


TWO_LINES = "two lines have this name"


def why_none(at: Sequence[float], grids: Dict[str, Any]) -> str:
    """Why a point has no dimension on a floor whose grid is proven: no line runs beside it, or the names of those that may are the names of others too."""
    lines, left = grids["lines"], grids.get("left_out") or ()
    both = sorted(set(twice(lines, [x for x in left if x["name"] not in twice(lines)])) | {str(x["name"]) for x in left if x.get("why") == TWO_LINES})
    if not both:
        return "no proven grid line runs beside it in both directions"
    return f"{', '.join(both)}: more than one line of the sheet has {'each of these names' if len(both) > 1 else 'this name'}, so a dimension to {'one of them' if len(both) > 1 else 'it'} would not say a place, " \
           "and no other proven lines run beside it in both directions"


def to_grid(at: Sequence[float], grids: Dict[str, Any], ppi: float) -> Optional[Dict[str, Dict[str, Any]]]:
    """{"x": {grid, side, distance_in}, "y": ...}: from a point to the nearest proven line of each of the two directions, square to the line. "x" is the
    direction whose lines run more up the page. None when a direction has no line beside the point."""
    if grids.get("status") != "proven":
        return None
    near: Dict[int, Tuple[float, dict, float]] = {}
    twins = set(twice(grids["lines"], [x for x in grids.get("left_out") or () if x["name"] not in twice(grids["lines"])]))
    for ln in grids["lines"]:
        if ln["name"] in twins:
            continue
        (x0, y0), (x1, y1) = ln["p1_pt"], ln["p2_pt"]
        L = math.dist((x0, y0), (x1, y1))
        if L <= 0:
            continue
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        s = (at[0] - x0) * ux + (at[1] - y0) * uy
        if s < -PAST_END_PT or s > L + PAST_END_PT:
            continue
        d = (at[0] - x0) * uy - (at[1] - y0) * ux
        if ln["family"] not in near or abs(d) < abs(near[ln["family"]][0]):
            near[ln["family"]] = (d, ln, s)
    if len(near) < 2:
        return None
    pairs = [(max(abs(v[0]), abs(w[0])), abs(v[0]) + abs(w[0]), i, v, w) for i, v in enumerate(near.values()) for w in list(near.values())[i + 1:]
             if _cross(v[1]["angle_deg"], w[1]["angle_deg"]) >= CROSS_DEG and _meet(v[1], w[1])]
    if not pairs:
        return None
    best, other = min(pairs, key=lambda p: p[:3])[3:]
    a, b = (best, other) if abs(_cross(best[1]["angle_deg"], 90.0)) <= abs(_cross(other[1]["angle_deg"], 90.0)) else (other, best)

    def said(v, upright):
        d, ln, s = v
        (x0, y0), (x1, y1) = ln["p1_pt"], ln["p2_pt"]
        L = math.dist((x0, y0), (x1, y1))
        foot = (x0 + (x1 - x0) * s / L, y0 + (y1 - y0) * s / L)
        side = (("right" if at[0] >= foot[0] else "left") if upright else ("below" if at[1] >= foot[1] else "above"))
        return {"grid": ln["name"], "side": side, "distance_in": round(abs(d) / ppi, 3), "foot_pt": [round(foot[0], 2), round(foot[1], 2)]}
    return {"x": said(a, True), "y": said(b, False)}


__all__ = ["read_grids", "printed_lengths", "moved", "to_grid", "why_none", "twice", "read_datum", "to_datum", "NAME"]
