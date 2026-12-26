"""THE LAST GATE EVERY WALL ROW PASSES (2026-12-24), whichever reader made it (drawing layers, paint, plain lines).

The readers say what they found; nothing is stated because one of them said so. Three things are checked here, on every
wall row alike:

  the evidence (facts, called by lib.plan_walls.wall_rows)
    `rivals`      the tags whose leaders reach this very stretch and that are not its type: [{"tag", "state", "ends"}]
                  (state: named / unattached / unknown, `ends`: a leader's end lies in the wall's body)
    no square foot of plan twice: what two rows both cover is counted in one of them, the one its tag proves
    an opening is the drawn windows and doors on the wall's line, each in one wall (`_openings`), never the space between
    two stretches of it
    no tag lost: a tag that was read and stands on no wall row, in no question and on no named line gets its line

  the verdict (check, called after the set's legend is joined to the rows)
    A TYPE IS STATED ONLY WHEN every tag that reaches the stretch agrees, the drawn thickness agrees with that type's
    entry in the legend, and no other tag's leader could mean the stretch equally well. Else the feet are held, with the
    reason (payload "gate": {"key", "say", "why"}, read by lib.plan_wall_type), or put with the walls whose tag the legend
    does not define (payload "unknown_tags"). A drawn thickness that differs is the legend's own question
    (lib.plan_wall_legend "legend_mismatch") and stays there.

A set with no wall legend is not held for want of one. Pure: no database, no network."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: a leader's end lies in a wall when it is this near its body (points)
END_PT = 1.0
#: a sheet that prints a tag beside this many other wall types of the set lists the set's wall types
OTHER_TAGS_MIN = 2
#: two rows may share this many feet of one wall's length before it is a wall counted twice (a drawn line's width)
SHARE_LF = 0.05
#: a gap between two stretches of one wall is its opening whole when drawn windows and doors cover this share of it, or when
#: it is no wider than this (feet; a doorway's own symbol may be drawn narrower than its frame) - and no other wall is in it
OPEN_SHARE = 0.7
OPEN_FT = 6.0


# -- geometry ---------------------------------------------------------------

def _polys(w: Dict[str, Any]):
    from shapely.geometry import Polygon, box
    if w.get("quads"):
        return [Polygon(q).buffer(0) for q in w["quads"]]
    return [box(*r) for r in w.get("pieces") or [] if r[2] > r[0] and r[3] > r[1]]


def _body(w: Dict[str, Any]):
    """What a wall's length covers: its pieces and the joints it was given (`cover`, lib.plan_walls)."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    if w.get("quads"):
        return unary_union(_polys(w))
    return unary_union([box(*r) for r in w["cover"] if r[2] > r[0] and r[3] > r[1]]) if w.get("cover") else unary_union(_polys(w))


#: ... and in its doorway when it is this near (inches) an end of it, between its faces
DOORWAY_IN = 48.0


def _in_doorway(w: Dict[str, Any], end, ppi: Optional[float]) -> bool:
    if not ppi or w.get("quads") or w.get("axis") not in ("h", "v"):
        return False
    a = 0 if w["axis"] == "h" else 1
    at = (end.x, end.y)
    return any(r[1 - a] - END_PT <= at[1 - a] <= r[3 - a] + END_PT and max(r[a] - at[a], at[a] - r[a + 2]) <= DOORWAY_IN * ppi
               for r in w.get("pieces") or [])


# -- the evidence -----------------------------------------------------------

def _sure(w: Dict[str, Any]) -> int:
    """How well a wall's own row is proven: tagged, typed, between types, nothing."""
    return 3 if w.get("status") == "typed" and w.get("tags") else 2 if w.get("status") == "typed" else 1 if w.get("status") == "ambiguous" else 0


def _once(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], ppi_of) -> None:
    """NO SQUARE FOOT IN TWO ROWS. The shared part leaves the row that proves less (then the shorter one), from its joints
    first; said on it (`shared_lf`)."""
    from shapely.strtree import STRtree
    bodies = [_body(w) for w in walls]
    keep = [i for i, b in enumerate(bodies) if not b.is_empty and walls[i].get("kind") not in ("furring",)]
    if len(keep) < 2:
        return
    tree = STRtree([bodies[i] for i in keep])
    gone: Dict[int, Any] = {}
    for a in keep:
        for j in sorted(int(z) for z in tree.query(bodies[a])):
            b = keep[j]
            if b <= a or walls[a].get("viewport") != walls[b].get("viewport"):
                continue
            both = bodies[a].intersection(bodies[b])
            if both.area <= 0:
                continue
            less = min((a, b), key=lambda i: (_sure(walls[i]), float(walls[i].get("lf") or 0), -i))
            both = both.difference(gone[less]) if less in gone else both
            ppi = ppi_of(rows[less])
            t = float(walls[less].get("thick_in") or 0)
            if not ppi or not t:
                continue
            ft = both.area / (t * ppi) / ppi / 12.0
            if ft <= SHARE_LF:
                continue
            gone[less] = both if less not in gone else gone[less].union(both)
            p = rows[less]["payload"]
            ft = round(min(ft, float(p.get("lf") or 0)), 2)
            p["lf"] = round(float(p["lf"]) - ft, 2)
            jt = min(ft, float(p.get("joint_lf") or 0))
            p["joint_lf"] = round(float(p.get("joint_lf") or 0) - jt, 2)
            p["drawn_lf"] = round(max(0.0, float(p.get("drawn_lf") or 0) - (ft - jt)), 2)
            p["shared_lf"] = round(float(p.get("shared_lf") or 0) + ft, 2)


#: a thinner wall whose face stands this near (inches) a thicker one's, all along, is that wall's lining
LINING_GAP_IN = 3.0


def _is_lining(f: Dict[str, Any], walls: Sequence[Dict[str, Any]], ppi: float) -> bool:
    """Furring by its paint, or by its place: a thinner wall along a thicker one, a few inches off it at most."""
    if f.get("kind") == "furring":
        return True
    a = 0 if f["axis"] == "h" else 1
    side, near, got = 1 - a, LINING_GAP_IN * ppi, []
    long_ = sum(q[a + 2] - q[a] for q in f["pieces"])
    for w in walls:
        if w is f or w.get("quads") or w.get("axis") != f["axis"] or w.get("viewport") != f.get("viewport") \
                or float(w.get("thick_in") or 0) <= float(f.get("thick_in") or 0):
            continue
        for q in f["pieces"]:
            for z in w.get("pieces") or ():
                if -1.0 <= z[side] - q[side + 2] <= near or -1.0 <= q[side] - z[side + 2] <= near:
                    got.append((max(q[a], z[a]), min(q[a + 2], z[a + 2])))
    return sum(y - x for x, y in _join(got)) >= 0.8 * long_ > 0


def _furring_ends(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], ppi_of) -> None:
    """FURRING ENDS AT THE FACE OF THE WALL ACROSS ITS END (2026-12-24). Painted in one colour with that wall it runs on to its
    outer face; the square there is the wall's: the furring is as much shorter, the wall as much longer."""
    def ok(w):
        return w.get("axis") in ("h", "v") and not w.get("quads") and len(w.get("pieces") or ()) >= 1
    for f, rf in zip(walls, rows):
        ppi = ppi_of(rf)
        if not ok(f) or not ppi or not _is_lining(f, walls, ppi):
            continue
        a = 0 if f["axis"] == "h" else 1
        for w, rw in zip(walls, rows):
            if w is f or w.get("kind") == "furring" or not ok(w) or w["axis"] == f["axis"] or w.get("viewport") != f.get("viewport") \
                    or float(w.get("thick_in") or 0) <= float(f.get("thick_in") or 0):
                continue
            for at_end in (False, True):
                k = max(range(len(f["pieces"])), key=lambda i: f["pieces"][i][a + 2] if at_end else -f["pieces"][i][a])
                q = list(f["pieces"][k])
                for m, z in enumerate(w["pieces"]):
                    side = 1 - a
                    left, right = abs(z[side + 2] - q[side]) <= 1.0, abs(z[side] - q[side + 2]) <= 1.0
                    depth = z[a + 2] - z[a]
                    if not (left or right) or abs((z[a + 2] - q[a + 2]) if at_end else (z[a] - q[a])) > 1.0 or q[a + 2] - q[a] <= 2 * depth \
                            or z[side + 2] - z[side] <= q[side + 2] - q[side]:
                        continue
                    z = list(z)
                    q[a + 2 if at_end else a] = z[a] if at_end else z[a + 2]
                    z[side + 2 if left else side] = q[side + 2] if left else q[side]
                    for row, wall, i, new, ft in ((rf, f, k, q, -depth / ppi / 12.0), (rw, w, m, z, (q[side + 2] - q[side]) / ppi / 12.0)):
                        p = row["payload"]
                        ps = [list(x) for x in wall["pieces"]]
                        ps[i] = [round(float(v), 1) for v in new]
                        wall["pieces"] = p["pieces"] = ps
                        p["rect"] = [min(x[0] for x in ps), min(x[1] for x in ps), max(x[2] for x in ps), max(x[3] for x in ps)]
                        p["lf"] = round(max(0.0, float(p.get("lf") or 0) + ft), 2)
                        p["drawn_lf"] = round(max(0.0, float(p.get("drawn_lf") or 0) + ft), 2)
                    break


#: a gap no longer than this (inches) between two stretches of one double wall is where the studs of a wall that meets it stand
STEM_IN = 12.0


def _stems(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], ppi_of) -> None:
    """A DOUBLE WALL (two skins round a chase) RUNS ON PAST A WALL THAT MEETS ONE OF ITS SKINS (2026-12-25). The studs of that wall
    break the skin it meets, so the two skins together stop there; the other skin and the space between run on. The gap is the
    double wall's when a wall across it ends there, coming from one side only: it goes to the longer of the two stretches."""
    def ok(w):
        return w.get("axis") in ("h", "v") and not w.get("quads") and w.get("pieces") and w.get("status") != "not_counted"
    twos = [i for i, w in enumerate(walls) if ok(w) and w.get("kind") == "chase" and len(w["pieces"]) == 1]
    for i in twos:
        for j in twos:
            w, z, ppi = walls[i], walls[j], ppi_of(rows[i])
            a = 0 if w["axis"] == "h" else 1
            side = 1 - a
            p, q = w["pieces"][0], z["pieces"][0]
            if i == j or not ppi or z["axis"] != w["axis"] or z.get("viewport") != w.get("viewport") or w.get("type") != z.get("type") \
                    or abs(p[side] - q[side]) > 1.0 or abs(p[side + 2] - q[side + 2]) > 1.0 or not 0.3 < q[a] - p[a + 2] <= STEM_IN * ppi:
                continue
            g0, g1 = p[a + 2], q[a]
            sides, inside = set(), False
            for k, o in enumerate(walls):
                if k in (i, j) or not ok(o) or o.get("viewport") != w.get("viewport"):
                    continue
                for r in o["pieces"]:
                    if min(r[a + 2], g1) - max(r[a], g0) <= 0.3 or min(r[side + 2], p[side + 2]) - max(r[side], p[side]) < -1.0:
                        continue
                    if o["axis"] == w["axis"] or not (r[a] <= g0 + 1.0 and r[a + 2] >= g1 - 1.0):
                        inside = True
                    elif r[side] < p[side] - 1.0 and r[side + 2] < p[side + 2] - 1.0:
                        sides.add(0)
                    elif r[side + 2] > p[side + 2] + 1.0 and r[side] > p[side] + 1.0:
                        sides.add(1)
                    else:
                        inside = True                     # (it runs through the double wall)
            if inside or len(sides) != 1:
                continue
            k = i if p[a + 2] - p[a] >= q[a + 2] - q[a] else j
            new = [float(v) for v in walls[k]["pieces"][0]]
            new[a + 2 if k == i else a] = g1 if k == i else g0
            ft = (g1 - g0) / ppi / 12.0
            pay = rows[k]["payload"]
            walls[k]["pieces"] = pay["pieces"] = [new]
            pay["rect"] = list(new)
            pay["lf"] = round(float(pay.get("lf") or 0) + ft, 2)
            pay["joint_lf"] = round(float(pay.get("joint_lf") or 0) + ft, 2)


def _end_stems(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], ppi_of) -> None:
    """... AND AT ITS END (2026-12-25): one skin is painted on to the wall the double wall ends at, the other is broken just before
    that by a wall meeting it from its own side. The double wall ends where the painted skin does, or at the face of the wall
    there. Every inch of the broken skin must be that wall's body or a bit of the skin itself: anything else and nothing is added."""
    for i, w in enumerate(walls):
        ppi, skins = ppi_of(rows[i]), w.get("skins") or ()
        if not ppi or not skins or w.get("axis") not in ("h", "v") or w.get("quads") or len(w.get("pieces") or ()) != 1:
            continue
        a = 0 if w["axis"] == "h" else 1
        side = 1 - a
        others = [(o, r) for k, o in enumerate(walls) if k != i and o.get("axis") in ("h", "v") and not o.get("quads")
                  and o.get("viewport") == w.get("viewport") and o.get("status") != "not_counted" for r in o.get("pieces") or ()]
        for up in (False, True):
            p = [float(v) for v in w["pieces"][0]]
            mid, end = (p[side] + p[side + 2]) / 2, p[a + 2] if up else p[a]
            out = lambda v: (v - end) if up else (end - v)                                                   # noqa: E731
            got = [q for q in skins if q[a] <= end + 0.5 and q[a + 2] >= end - 0.5 and out(q[a + 2] if up else q[a]) > 0.3
                   and p[side] - 1.0 <= q[side] and q[side + 2] <= p[side + 2] + 1.0]
            if len(got) != 1 or not got[0][side + 2] <= mid and not got[0][side] >= mid:
                continue
            low = got[0][side + 2] <= mid                                      # (the skin that runs on is the one nearer 0)
            far = out(got[0][a + 2] if up else got[0][a])
            run = lambda r: sorted((out(r[a]), out(r[a + 2])))                                               # noqa: E731
            for o, r in others:                                                # the wall it ends at: across the skin that runs on
                if o["axis"] != w["axis"] and min(r[side + 2], got[0][side + 2]) - max(r[side], got[0][side]) > 1.0 and run(r)[1] > 0.3:
                    far = min(far, run(r)[0])
            if not 0.3 < far <= STEM_IN * ppi:
                continue
            fill, stem = [], False
            for o, r in others:
                if o["axis"] != w["axis"]:
                    meets = (r[side + 2] > p[side + 2] + 1.0 and mid < r[side] <= p[side + 2]) if low else \
                        (r[side] < p[side] - 1.0 and p[side] <= r[side + 2] < mid)
                    if meets and min(run(r)[1], far) - max(run(r)[0], 0.0) > 0.3:
                        stem = True
                        fill.append(run(r))
                elif (r[side] >= mid and r[side + 2] <= p[side + 2] + 1.0) if low else (r[side + 2] <= mid and r[side] >= p[side] - 1.0):
                    fill.append(run(r))
            if not stem or sum(y - x for x, y in _less([(0.0, far)], [(x - 1.0, y + 1.0) for x, y in fill])) > 0:
                continue
            p[a + 2 if up else a] = end + far if up else end - far
            ft, pay = far / ppi / 12.0, rows[i]["payload"]
            w["pieces"] = pay["pieces"] = [p]
            pay["rect"] = list(p)
            pay["lf"] = round(float(pay.get("lf") or 0) + ft, 2)
            pay["joint_lf"] = round(float(pay.get("joint_lf") or 0) + ft, 2)


def _join(spans):
    out: List[List[float]] = []
    for a, b in sorted(s for s in spans if s[1] > s[0]):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _less(spans, cut):
    for c, d in cut:
        spans = [z for a, b in spans for z in ((a, min(b, c)), (max(a, d), b)) if z[1] - z[0] > 1e-6]
    return spans


def _openings(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], drawn: Sequence[Tuple[Sequence[float], str]],
              ppi_of) -> None:
    """AN OPENING IS A DRAWN WINDOW OR DOOR, IN ONE WALL (2026-12-24). The reader joins the stretches of a wall past the windows
    between them; on a long outside wall another wall's stretches stand in the same gap. There the gap is not this wall's: only
    the windows and doors drawn in it are, and each belongs to the wall it is nearest to. `drawn`: [(box, "window" / "door")].
    A row's `opening_lf`, `window_lf` are set to that; `gap_lf` is what was only space, `open_spans` where its openings are."""
    runs = {}
    for i, w in enumerate(walls):
        if w.get("quads") or w.get("status") == "not_counted" or w.get("axis") not in ("h", "v") or not w.get("pieces"):
            continue
        a = 0 if w["axis"] == "h" else 1
        body = _join((r[a], r[a + 2]) for r in list(w["pieces"]) + list(w.get("cover") or []))
        band = (min(r[1 - a] for r in w["pieces"]), max(r[3 - a] for r in w["pieces"]))
        runs[i] = (w["axis"], w.get("viewport"), band, body, [(x[1], y[0]) for x, y in zip(body, body[1:])])

    def on_line(b, c):
        return min(b[1], c[1]) - max(b[0], c[0]) >= 0.5 * min(b[1] - b[0], c[1] - c[0]) > 0
    for i, (ax, vp, band, body, gaps) in sorted(runs.items()):
        p, ppi = rows[i]["payload"], ppi_of(rows[i])
        was = float(p.get("opening_lf") or 0)
        if not gaps or was <= SHARE_LF or not ppi:
            continue
        ft = 12.0 * ppi
        a = 0 if ax == "h" else 1
        t = band[1] - band[0]
        mine = [((r[a], r[a + 2]), k) for r, k in drawn if min(band[1], r[3 - a]) - max(band[0], r[1 - a]) > -t]
        # (the walls beside it on its line, near enough to matter)
        beside = [(j, z) for j, z in runs.items() if j != i and z[0] == ax and z[1] == vp and on_line(band, z[2])]
        kept, changed = [], False
        for g0, g1 in gaps:
            clip = lambda ss: _join((max(x, g0), min(y, g1)) for x, y in ss)                         # noqa: E731
            solid = clip(s for _j, z in beside for s in z[3])
            rivals = [z for z in beside if clip(z[1][4])]
            seen = clip(s for s, _k in mine if s[1] - s[0] <= (g1 - g0) + 2 * t)
            if not solid and not rivals and (g1 - g0 <= OPEN_FT * ft or sum(y - x for x, y in seen) >= OPEN_SHARE * (g1 - g0)):
                kept.append((g0, g1))
                continue
            far = lambda bd, x, y: min(min(abs(s[1] - x), abs(s[0] - y)) for s in bd)                # noqa: E731
            for x, y in _less(seen, solid):
                holds = [(j, z) for j, z in rivals if any(h0 < (x + y) / 2 < h1 for h0, h1 in z[4])]
                me = (far(body, x, y), -_sure(walls[i]), -float(p.get("lf") or 0), i)
                if y - x >= ft and all(me < (far(z[3], x, y), -_sure(walls[j]), -float(rows[j]["payload"].get("lf") or 0), j) for j, z in holds):
                    kept.append((x, y))
            changed = True
        if not changed:
            continue
        # (a window at the wall's end, past its last stretch, is its own already)
        past = max(0.0, was - sum(y - x for x, y in gaps) / ft)
        glass = _join(s for s, k in mine if k == "window")
        now = round(past + sum(y - x for x, y in kept) / ft, 2)
        if now >= was:
            continue
        lit = sum(max(0.0, min(y, d) - max(x, c)) for x, y in kept for c, d in glass) / ft
        p["opening_lf"], p["gap_lf"] = now, round(was - now, 2)
        p["open_spans"] = [[round(x, 1), round(y, 1)] for x, y in kept]
        if p.get("window_lf"):
            p["window_lf"] = round(min(now, past + lit), 2)


#: a wall this little (inches) outside a structural column's outline is that outline (its finish line, a line's width)
COLUMN_SKIN_IN = 2.25
#: ... and the row fills this share of the outline: a shear wall bent round a shaft has walls inside its box, which are walls
COLUMN_FILL = 0.6


def _columns(walls: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]], outlines: Sequence[Sequence[float]], ppi_of) -> None:
    """A STRUCTURAL COLUMN IS NO WALL (2026-12-24): a row no tag names, whose every piece lies in the outline of one column of the
    structural layers and fills it, is that column drawn again on a wall layer: named, in no figure and in no question."""
    for w, r in zip(walls, rows):
        p, ppi = r["payload"], ppi_of(r)
        if r["status"] != "untyped" or w.get("quads") or not w.get("pieces") or w.get("tags") or w.get("unknown_tags") \
                or w.get("struct_mark") or not ppi:
            continue
        s = COLUMN_SKIN_IN * ppi
        area = sum((q[2] - q[0]) * (q[3] - q[1]) for q in w["pieces"])
        if any(all(c[0] - s <= q[0] and c[1] - s <= q[1] and q[2] <= c[2] + s and q[3] <= c[3] + s for q in w["pieces"])
               and area >= COLUMN_FILL * (c[2] - c[0]) * (c[3] - c[1]) for c in outlines):
            r["status"] = "not_counted"
            p.update(kind="not_counted", why="the outline of a structural column, drawn on a wall layer too: a column, not a wall")


def facts(result: Dict[str, Any], rows: List[Dict[str, Any]], ppi_of, lost_row) -> None:
    """In place on the rows of one plan (lib.plan_walls.wall_rows: result["walls"][i] is the i-th wall row).
    `lost_row(tag, x, y, why)` -> the row of a tag that names no wall."""
    walls = list(result.get("walls") or [])
    mine = [r for r in rows if (r.get("payload") or {}).get("kind") == "wall"]
    if len(mine) != len(walls):
        return
    _stems(walls, mine, ppi_of)
    _end_stems(walls, mine, ppi_of)
    _furring_ends(walls, mine, ppi_of)
    _once(walls, mine, ppi_of)
    if result.get("columns_drawn"):
        _columns(walls, mine, result["columns_drawn"], ppi_of)
    if result.get("openings") is not None:
        _openings(walls, mine, result["openings"], ppi_of)
    for r in mine:
        p = r["payload"]
        if p.get("shared_lf") and float(p.get("lf") or 0) < SHARE_LF:
            # nothing of it is its own: named, in no figure (its lines are measured, once, in the wall that holds them)
            r["status"] = "not_counted"
            p.update(kind="not_counted", lf=p["shared_lf"], why="lines inside a wall that is measured already: counted there, once")
    leaders = result.get("leaders")
    if leaders is None:
        return
    from shapely.geometry import LineString, Point, box
    from shapely.ops import unary_union

    from lib.plan_walls_ink import norm_tag_text
    polys = [unary_union(_polys(w)) if w.get("pieces") or w.get("quads") else None for w in walls]
    # a joint is its wall's body for a leader's end (the faces are broken there), its box for nothing else
    whole = [_body(w) for w in walls]
    undone = {(str(u.get("text") or ""), round(float(u["x"]), 1), round(float(u["y"]), 1)) for u in result.get("unattached") or []}
    on_rows: Dict[Tuple[str, float, float], bool] = {}
    for g in leaders:
        key = (str(g["tag"] or ""), round(float(g["x"]), 1), round(float(g["y"]), 1))
        segs = [s for s in g.get("segs") or [] if math.dist(s[:2], s[2:]) > 0]
        end = Point(segs[-1][2], segs[-1][3]) if segs else None
        path = [LineString([s[:2], s[2:]]) for s in segs]
        bx = box(*g["box"]) if not segs and g.get("box") else None
        for i, w in enumerate(walls):
            if polys[i] is None:
                continue
            ends = end is not None and whole[i].distance(end) <= END_PT
            if key == (str((w.get("tag_beside") or [""])[0]), *[round(float(z), 1) for z in (w.get("tag_beside") or ["", 0, 0])[1:]]):
                on_rows[key] = True                      # (the wall it stands beside took its type from it)
                continue
            # (a tag's own wall from end to end: its leader may end where one of the wall's faces is missing)
            if end is not None and norm_tag_text(key[0]) in [norm_tag_text(str(t)) for t in w.get("tags") or []] and box(*polys[i].bounds).distance(end) <= END_PT:
                on_rows[key] = True
                continue
            if not ends and not any(polys[i].intersects(s) for s in path) and not (bx is not None and polys[i].intersects(bx)):
                continue
            p = mine[i]["payload"]
            says = {norm_tag_text(str(t)) for t in list(w.get("tags") or []) + list(w.get("unknown_tags") or [])
                    + [(w.get("tag_conflict") or {}).get("tag"), w.get("type")] if t}
            if norm_tag_text(key[0]) in says:
                on_rows[key] = True
                continue
            state = "unattached" if key in undone and g.get("state") != "named" else str(g.get("state") or "named")
            r = {"tag": key[0], "state": state, "ends": bool(ends)}
            if state == "named" and not ends and end is not None:
                # ... and the wall it ends in, on the far side of this one (give_crossed)
                into = [k for k, b in enumerate(whole) if k != i and b.distance(end) <= END_PT and norm_tag_text(key[0]) in
                        [norm_tag_text(str(t)) for t in walls[k].get("tags") or []]]
                if len(into) == 1:
                    r["into"] = [round(float(z), 1) for z in mine[into[0]]["payload"].get("rect") or ()]
            if key[0] and r not in p.setdefault("rivals", []):
                p["rivals"].append(r)
        if end is not None and not on_rows.get(key) and any(
                norm_tag_text(key[0]) in [norm_tag_text(str(t)) for t in w.get("tags") or []]
                and _in_doorway(w, end, ppi_of(mine[i])) for i, w in enumerate(walls)):
            on_rows[key] = True                          # its leader ends in the doorway of its own wall
        on_rows.setdefault(key, False)
    unknown = {norm_tag_text(str(g["tag"])) for g in leaders if g.get("state") == "unknown"}
    for r in mine:
        if r["status"] == "typed" and norm_tag_text(str(r["payload"].get("wall_type") or "")) in unknown:
            # the legend printed on that very sheet does not define its type: the types it does define
            r["payload"]["undefined"] = sorted(str(t) for t in (result.get("legend") or {}).get("by_tag") or {})
        if r["payload"].get("rivals") == []:
            del r["payload"]["rivals"]
    # EVERY TAG READ ENDS SOMEWHERE: on a wall row, in its own row (a question or a named line), or on a named line
    named = [(m, [box(*q) for q in m.get("places") or [] if q[2] >= q[0] and q[3] >= q[1]]) for m in list(result.get("not_measured") or [])
             + [dict(n, places=[n["rect"]], what="") for n in result.get("not_counted") or [] if n.get("rect")]]
    refused = [v["bbox"] for v in result.get("refused_viewports") or [] if v.get("bbox")]
    for key, on in sorted(on_rows.items()):
        tag, x, y = key
        if on or key in undone or any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in refused):
            continue
        ends = [Point(g["segs"][-1][2], g["segs"][-1][3]) for g in leaders if g.get("segs") and
                (str(g["tag"] or ""), round(float(g["x"]), 1), round(float(g["y"]), 1)) == key]
        at = next((m for m, bs in named if any(b.distance(e) <= END_PT + 0.5 for b in bs for e in ends)), None)
        if at is not None and tag in [str(t) for t in at.get("tags") or []]:
            continue
        if any(b is not None and b.distance(e) <= END_PT for b in whole for e in ends):
            rows.append(lost_row(tag, x, y, "its leader ends in a wall that was read without it: that wall is not typed by it"))
            continue
        rows.append(lost_row(tag, x, y, "the lines its leader ends at are in no wall's figure"
                             + (f": {at.get('why') or at.get('what')}" if at is not None else "")))


# -- the verdict ------------------------------------------------------------

#: walls of the set that carry a tag at one thickness, before that thickness is evidence of what the tag is drawn as
SET_WALLS_MIN = 2


def give_crossed(idx: Dict[str, Any], wall_rows: Sequence[Dict[str, Any]]) -> None:
    """A LEADER THAT CROSSES X AND ENDS IN Y NAMES THE ONE DRAWN AS ITS TYPE (2026-12-24), before the legend is joined to the rows.
    The reader gives the tag to Y, where the leader ends. When Y is drawn in another thickness than the tag's type and X, which
    has no tag, is drawn in that type's - the legend's, or the one the tag's other walls of the set are drawn in - the tag is
    X's and Y (the end of a tub, a pier) has none."""
    from lib.plan_wall_legend import AGREE_IN, legend_for
    ws = [r for r in wall_rows if (r.get("payload") or {}).get("kind") == "wall" and r["payload"].get("source") != "unlayered"
          and r["payload"].get("thick_in") is not None and r["payload"].get("rect")]
    at = {(str(r.get("page_id")), tuple(round(float(z), 1) for z in r["payload"]["rect"])): r for r in ws}
    pairs = []
    for x in ws:
        if x.get("status") != "untyped" or x["payload"].get("tags") or x["payload"].get("struct_mark"):
            continue
        got = [(v["tag"], at.get((str(x.get("page_id")), tuple(v["into"])))) for v in x["payload"].get("rivals") or [] if v.get("into")]
        got = [(t, y) for t, y in got if y is not None and y.get("status") == "typed" and y["payload"].get("wall_type") == t
               and list(y["payload"].get("tags") or []) == [t]]
        if len(got) == 1 and len({v["tag"] for v in x["payload"]["rivals"]}) == 1:
            pairs.append((x, *got[0]))
    ends_in = {id(y) for _x, _t, y in pairs}
    for x, t, y in pairs:
        tx, ty = float(x["payload"]["thick_in"]), float(y["payload"]["thick_in"])
        ent = legend_for(idx, t, str(x.get("sheet_title") or ""))[0]
        want = [float(ent["thick_in"])] if ent and ent.get("thick_in") is not None else []
        if any(abs(ty - z) <= AGREE_IN for z in want):
            continue
        others = [float(r["payload"]["thick_in"]) for r in ws if id(r) not in ends_in and r.get("status") == "typed"
                  and r["payload"].get("wall_type") == t and t in (r["payload"].get("tags") or [])]
        near = lambda a: sum(abs(o - a) <= AGREE_IN for o in others)                                 # noqa: E731
        by_legend = any(abs(tx - z) <= AGREE_IN for z in want)
        if not by_legend and not (near(tx) >= SET_WALLS_MIN and not near(ty)):
            continue
        x["status"], y["status"] = "typed", "untyped"
        x["payload"].update(wall_type=t, tags=[t], why="", tag_crosses=True)
        x["payload"]["rivals"] = [v for v in x["payload"]["rivals"] if v["tag"] != t]
        if not x["payload"]["rivals"]:
            del x["payload"]["rivals"]
        y["payload"].update(wall_type=None, tags=[], why=f"tag {t}'s leader ends in it, across a wall drawn as thick as type {t}: that "
                            "wall is the one the tag names, and no other tag reaches this one")
        for k in ("legend", "legend_mismatch", "suggested_type", "tag_reach"):
            x["payload"].pop(k, None)


def _set_types(wall_rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{type: {"thick": the inches the legends printed on the set's plans give it, "kind": what the plans draw it as, "at": the
    first sheet that prints it}} of a set read without layers. Two sheets that differ leave the thing open (None)."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        for tag, th in (p.get("legend_types") or {}).items():
            e = out.setdefault(str(tag), {"thick": list(th), "kinds": set(), "at": r})
            if list(th) != e["thick"]:
                e["thick"] = None
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") == "wall" and r.get("status") == "typed" and p.get("wall_kind") and p.get("wall_type"):
            # (a type no legend prints is still drawn as something)
            out.setdefault(str(p["wall_type"]), {"thick": None, "kinds": set(), "at": r})["kinds"].add("concrete" if p["wall_kind"] == "concrete" else "partition")
    for e in out.values():
        ks = e.pop("kinds")
        e["kind"] = next(iter(ks)) if len(ks) == 1 else None
    return out


def _same_everywhere(wall_rows: Sequence[Dict[str, Any]]) -> None:
    """ONE TYPE, ONE ANSWER ON EVERY PLAN (2026-12-24). A plan that prints no legend of its own is read against the legend the set's
    other plans print: a tagged wall drawn in another thickness than its type is asked there as it is on them, and what the
    type is built of (`body`) is what they draw it as."""
    from lib.plan_walls import tag_mismatch
    from lib.plan_walls_ink import THICK_SNAP_IN, conflict_words
    types = _set_types(wall_rows)
    for r in wall_rows if types else ():
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or p.get("source") != "unlayered" or p.get("wall_kind") or not p.get("wall_type"):
            continue
        t = types.get(str(p["wall_type"]))
        if t is None:
            continue
        if t["kind"]:
            p["body"] = t["kind"]
        want = t["thick"]
        if r.get("status") != "typed" or not want or str(p["wall_type"]) not in [str(z) for z in p.get("tags") or []] \
                or p.get("thick_in") is None or any(abs(float(p["thick_in"]) - w) <= THICK_SNAP_IN + 0.25 for w in want):
            continue
        kd = t["kind"] or "partition"
        c = {"tag": str(p["wall_type"]), "legend_in": sorted(want), "legend_kind": "concrete" if kd == "concrete" else "framed",
             "measured_in": round(float(p["thick_in"]), 1), "wall_kind": kd}
        r["status"] = "untyped"
        p.update(wall_type=None, tag_conflict=c, type_note=conflict_words(c), **tag_mismatch(c, t["at"]))

def _thick(idx: Dict[str, Any], tag: str, title: str) -> Optional[float]:
    from lib.plan_wall_legend import legend_for
    e = legend_for(idx, tag, title)[0]
    return float(e["thick_in"]) if e and e.get("thick_in") is not None else None


def printed_among(tags: Sequence[str], others: Sequence[str], pages: Sequence[Dict[str, Any]], open_page, plans) -> Dict[str, str]:
    """{tag: sheet}: the sheet of the set, no floor plan (`plans`: page ids), that prints the tag among OTHER_TAGS_MIN or more
    of the set's `others`: its wall types are listed there, whether or not an entry could be read. A page that fails is skipped."""
    from lib.plan_walls_ink import norm_tag_text
    want = {norm_tag_text(t): t for t in tags}
    known = {norm_tag_text(t) for t in others}
    best: Dict[str, Tuple[int, str]] = {}
    for page in pages if want else ():
        if str(page.get("page_id")) in plans:
            continue
        try:
            here = {norm_tag_text(w[0]) for w in open_page(page).words}
        except Exception:                        # noqa: BLE001 - a page that cannot be read says nothing
            continue
        for k in here & set(want):
            n = len(known & here - {k})
            if n >= OTHER_TAGS_MIN and n > best.get(k, (0, ""))[0]:
                best[k] = (n, str(page.get("sheet_number") or f"page {page.get('page_number')}"))
    return {want[k]: sheet for k, (_n, sheet) in best.items()}


def check(found: Sequence[Tuple[Any, Dict[str, Any]]], wall_rows: List[Dict[str, Any]], *, track: str = "filed",
          pages: Sequence[Dict[str, Any]] = (), open_page=None) -> List[Dict[str, Any]]:
    """Every wall row's stated type against its evidence; in place on the rows, which are returned. `found`: the set's
    legend as lib.plan_wall_legend.read_set gives it, [] when the set prints none. `pages`, `open_page`: the set's pages,
    looked at only for a tag a plan's own printed legend does not define (printed_among)."""
    from lib.plan_wall_legend import AGREE_IN, index, legend_for
    idx = index([e for e, _p in found]) if found else {}
    _same_everywhere(wall_rows)
    drawings: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") == "wall":
            drawings.setdefault((str(r.get("page_id")), str(p.get("viewport"))), []).append(r)
    odd = sorted({str(r["payload"]["wall_type"]) for r in wall_rows if (r.get("payload") or {}).get("undefined") and r["payload"].get("wall_type")})
    listed = printed_among(odd, sorted({str(t) for r in wall_rows for t in (r.get("payload") or {}).get("undefined") or []}), pages, open_page,
                           {str(r.get("page_id")) for r in wall_rows}) if odd and open_page else {}
    for r in wall_rows:
        p = r.get("payload") or {}
        if p.get("kind") != "wall" or r.get("status") != "typed" or not p.get("wall_type") or p.get("wall_kind") == "furring":
            continue
        x, title = str(p["wall_type"]), str(r.get("sheet_title") or "")
        if (found if p.get("source") != "unlayered" else p.get("undefined")) and legend_for(idx, x, title)[0] is None \
                and not (idx.get("by_tag") or {}).get(x.upper()):
            if p.get("source") == "unlayered" and x in listed:
                # its own sheet's legend leaves it out; the set's wall types sheet prints it, in no entry that could be read
                p["gate_note"] = (f"type {x} is listed on {listed[x]}, whose entry could not be read: the drawn thickness of these walls "
                                  "is not checked against it")
                continue
            # A TAG THE LEGEND DOES NOT DEFINE names no type of the set, on whichever layer it is drawn
            own = x in [str(t) for t in p.get("tags") or []]
            r["status"] = "untyped"
            p.update(wall_type=None, unknown_tags=[x], thickness_options=[],
                     why=(f"tagged {x}, which no legend of the set defines: not typed" if own else
                          f"one wall with the wall tagged {x} past a drawn opening, and no legend of the set defines {x}: not typed"),
                     options_why=f"it is tagged {x}, which no legend of the set defines")
            continue
        own = x in [str(t) for t in p.get("tags") or []]
        t = float(p.get("thick_in") or 0)
        bad = None
        for v in p.get("rivals") or []:
            y = v["tag"]
            if y == x:
                continue
            want = _thick(idx, y, title) if found else None
            fits = want is None or abs(want - t) <= AGREE_IN
            if v["state"] == "named" and v["ends"] and want is not None and fits:
                # that tag was settled on another wall, and its leader ends in this one, drawn as thick as its type too
                # (one drawn in another thickness it cannot mean: a leader over X into the end of a tagged Y is X's)
                bad = ("tags", f"tags {x} and {y} both end in this wall", f"tags {x} and {y} both have a leader that ends in this "
                       "wall and they are different types: not counted as either")
            elif v["state"] == "unknown" and v["ends"]:
                bad = ("tags", f"tag {y} ends in this wall too, and no legend defines {y}",
                       f"tag {y}'s leader ends in this wall beside its tag {x}, and no legend of the set defines {y}: not counted as {x}")
            elif v["state"] == "unattached" and (not own or found and want is not None and fits and not _elsewhere(r, y, want, drawings)):
                bad = ("tags", f"tag {y} may name this wall", f"tag {y}'s leader reaches this wall and may name it as well as tag {x}: "
                       f"not counted as {x} until it is settled which wall {y} names")
            if bad:
                break
        if bad:
            p["gate"] = {"key": f"{bad[0]}:{'/'.join(sorted({x, y}))}", "say": bad[1], "why": bad[2]}
    return wall_rows


def _elsewhere(r: Dict[str, Any], tag: str, want: float, drawings) -> bool:
    """Is there another wall this tag's leader reaches that it fits at least as well: one with no type of its own, or its own."""
    from lib.plan_wall_legend import AGREE_IN
    for o in drawings.get((str(r.get("page_id")), str((r.get("payload") or {}).get("viewport"))), ()):
        q = o["payload"]
        if o is r or not (any(v["tag"] == tag for v in q.get("rivals") or []) or q.get("wall_type") == tag):
            continue
        if q.get("wall_type") in (None, tag) and abs(float(q.get("thick_in") or 0) - want) <= AGREE_IN:
            return True
    return False


__all__ = ["check", "facts", "give_crossed", "printed_among", "END_PT", "SHARE_LF"]
