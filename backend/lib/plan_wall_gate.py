"""THE LAST GATE EVERY WALL ROW PASSES (2026-12-24), whichever reader made it (drawing layers, paint, plain lines).

The readers say what they found; nothing is stated because one of them said so. Three things are checked here, on every
wall row alike:

  the evidence (facts, called by lib.plan_walls.wall_rows)
    `rivals`      the tags whose leaders reach this very stretch and that are not its type: [{"tag", "state", "ends"}]
                  (state: named / unattached / unknown, `ends`: a leader's end lies in the wall's body)
    no square foot of plan twice: what two rows both cover is counted in one of them, the one its tag proves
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


def facts(result: Dict[str, Any], rows: List[Dict[str, Any]], ppi_of, lost_row) -> None:
    """In place on the rows of one plan (lib.plan_walls.wall_rows: result["walls"][i] is the i-th wall row).
    `lost_row(tag, x, y, why)` -> the row of a tag that names no wall."""
    walls = list(result.get("walls") or [])
    mine = [r for r in rows if (r.get("payload") or {}).get("kind") == "wall"]
    if len(mine) != len(walls):
        return
    _once(walls, mine, ppi_of)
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
            if key[0] and r not in p.setdefault("rivals", []):
                p["rivals"].append(r)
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
    from lib.plan_wall_legend import AGREE_IN, _fi, index, legend_for
    idx = index([e for e, _p in found]) if found else {}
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


__all__ = ["check", "facts", "printed_among", "END_PT", "SHARE_LF"]
