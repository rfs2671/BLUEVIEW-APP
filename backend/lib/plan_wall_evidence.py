"""WHAT ELSE THE DRAWINGS SAY ABOUT A WALL'S MATERIAL (coordinator rulings, 2026-12-23). Pure: no database, no PDF.

  structure   a wall the architect fills as concrete and tags as framed: where the structural plan of the same floor
              draws a concrete shear wall in the same place, the two are independent facts and the wall is concrete
  legend      the legend's WORDS name a block wall (a closed list) even where its swatch is the concrete one; a tag the
              legend gives to several walls; a tag the plan uses and the legend does not have
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

# ── the structural plan ─────────────────────────────────────────────────────

_WALL_ELEMENTS = ("shear_wall", "bearing_wall", "wall")
#: rounding slack only
EPS_PT = 0.5
#: how far a drawn thickness may sit from the one it is compared with (the tolerance a legend row is read with)
THICK_TOL_IN = 0.75
#: other structural members of the floor that must stand on the architect's own, under the same registration, before the
#: registration is trusted to say WHICH wall a structural wall is (a wrong one can land on a parallel wall)
MIN_OTHER_MEMBERS = 2


def _floors_of(r: Dict[str, Any]) -> set:
    """The floors a structural row is evidence for: its level or levels, and every floor its own sheet is titled for."""
    from lib.plan_wall_confirm import title_floors
    said = [r.get("level"), *(r.get("levels") or [])]
    got = {int(n) for x in said for n in re.findall(r"FLOOR_(\d+)", str(x or ""))}
    return got | set(title_floors((r.get("s_sheet") or {}).get("sheet_title")))


def concrete_walls(struct_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The structural plans' concrete walls and columns that stand on an architectural page: placed, drawn at this level,
    under a registration that is proven (lib.plan_column_proof.stored_registration). `tol` is its worst residual in
    points and `off_in` the same in inches."""
    from lib.plan_column_proof import stored_registration
    out: List[Dict[str, Any]] = []
    for r in struct_rows or []:
        a = r.get("attrs") or {}
        poly = r.get("polygon_a")
        kind = "wall" if r.get("element") in _WALL_ELEMENTS else "column" if r.get("element") == "column" else None
        if kind is None or r.get("placement") != "placed" or not poly \
                or a.get("material") != "concrete" or a.get("drawn_as", "at_level") != "at_level":
            continue
        reg = r.get("registration") or {}
        state, res, _why = stored_registration(reg)
        floors = _floors_of(r)
        if state != "usable" or res is None or not floors:
            continue
        xs, ys = [float(p[0]) for p in poly], [float(p[1]) for p in poly]
        # a member turned off the axes has no band to compare: it settles nothing and checks nothing
        if abs(float(a.get("skew_deg") or 0.0)) > 0.5:
            continue
        sheet = r.get("a_sheet") or {}
        out.append({"kind": kind, "box": [min(xs), min(ys), max(xs), max(ys)],
                    "thick_in": float(a.get("thickness_in") or 0), "tol": res, "off_in": float(reg["max_in"]),
                    "floors": floors, "reg": (reg.get("dx"), reg.get("dy")),
                    "track": str(r.get("track") or "filed"), "page_id": sheet.get("page_id"),
                    "file_id": sheet.get("file_id"), "page_number": sheet.get("page_number"),
                    "sheet": (r.get("s_sheet") or {}).get("sheet_number")})
    return out


def _axes(rect: Sequence[float]) -> tuple:
    return (0, 1) if (rect[2] - rect[0]) >= (rect[3] - rect[1]) else (1, 0)


def _on(rect: Sequence[float], w: Dict[str, Any]) -> bool:
    """The centre line of `rect` runs inside the wall `w`'s own faces, somewhere along it."""
    i, j = _axes(rect)
    b = w["box"]
    c = (rect[j] + rect[j + 2]) / 2.0
    return b[j] - EPS_PT <= c <= b[j + 2] + EPS_PT and min(rect[i + 2], b[i + 2] + w["tol"]) > max(rect[i], b[i] - w["tol"])


def _covers(rect: Sequence[float], walls: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The structural walls that together run the whole length of `rect`, its centre line inside each, or []."""
    i, _j = _axes(rect)
    a0, a1 = rect[i], rect[i + 2]
    on = sorted(((w["box"][i] - w["tol"], w["box"][i + 2] + w["tol"], k, w) for k, w in enumerate(walls) if _on(rect, w)),
                key=lambda t: t[:3])
    at, used = a0, []
    for lo, hi, _k, w in on:
        if lo > at + EPS_PT:
            break
        if hi > at:
            at = hi
            used.append(w)
    return used if at >= a1 - EPS_PT else []


def _stands_on(m: Dict[str, Any], columns: Sequence[Sequence[float]], concrete: Sequence[Sequence[float]]) -> bool:
    """A structural member stands on the architect's own drawing of it: a column on a column (each one's centre inside
    the other), a wall with the architect's concrete wall centred inside it over half the shorter of the two."""
    b, tol = m["box"], m["tol"]
    mid = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)

    def inside(p, box):
        return box[0] - tol <= p[0] <= box[2] + tol and box[1] - tol <= p[1] <= box[3] + tol
    if m["kind"] == "column":
        return any(inside(mid, c) and inside(((c[0] + c[2]) / 2.0, (c[1] + c[3]) / 2.0), b) for c in columns)
    for r in concrete:
        i, _j = _axes(r)
        if _on(r, m) and min(r[i + 2], b[i + 2]) - max(r[i], b[i]) >= min(r[i + 2] - r[i], b[i + 2] - b[i]) / 2.0:
            return True
    return False


def _one_member(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two structural rows that may be one member: they overlap or touch, or they are walls on one line."""
    slack = max(a["tol"], b["tol"]) + EPS_PT
    p, q = a["box"], b["box"]
    gap = [max(p[k], q[k]) - min(p[k + 2], q[k + 2]) for k in (0, 1)]
    if max(gap) <= slack:
        return True
    if a["kind"] != "wall" or b["kind"] != "wall":
        return False
    i, j = _axes(p)
    return _axes(q) == (i, j) and gap[j] <= 0


def independent(members: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """The members, those that may be one (read twice, split, continued in line) put together."""
    groups: List[List[Dict[str, Any]]] = []
    for m in members:
        joined = [g for g in groups if any(_one_member(m, o) for o in g)]
        groups = [g for g in groups if g not in joined] + [[m] + [o for g in joined for o in g]]
    return groups


def shear_wall_at(walls: Sequence[Dict[str, Any]], drawing: Dict[str, Any], floor: int, rect: Sequence[float],
                  thick_in: float, concrete: Sequence[Sequence[float]] = ()) -> Dict[str, Any]:
    """Does the structural plan of THIS FLOOR draw this very wall in concrete?

    -> {"thick_in", "sheet"} where it does; {"why": words} where it draws a wall there that cannot settle it (the
    registration is not exact enough, or nothing else shows it is the right one); {"other_in", "sheet"} where, the
    alignment proven, the wall it draws there is of ANOTHER thickness (it decides no quantity; somebody is wrong); {}
    where it draws none, or one of another thickness under an alignment that is not proven.
    This very wall: the tagged wall's centre line runs inside it for the whole length, and the two are as thick as each
    other. `drawing` carries the architect's `columns`; `concrete` is the architect's concrete pieces of the drawing."""
    here = [w for w in walls
            if w["track"] == drawing.get("track") and floor in w["floors"]
            and ((w["page_id"] is not None and str(w["page_id"]) == str(drawing.get("page_id")))
                 or (w["file_id"] is not None and str(w["file_id"]) == str(drawing.get("file_id"))
                     and w["page_number"] == drawing.get("page_number")))]
    stood = [w for w in here if w["kind"] == "wall"]
    used = _covers(rect, [w for w in stood if abs(w["thick_in"] - float(thick_in or 0)) <= THICK_TOL_IN])
    if used and len({round(w["thick_in"]) for w in used}) != 1:
        return {}
    if not used:
        used = _covers(rect, stood)
        differing = [w for w in used if abs(w["thick_in"] - float(thick_in or 0)) > THICK_TOL_IN]
        if not differing or _unproven(used, here, drawing, rect, thick_in, concrete):
            return {}
        return {"other_in": sorted({w["thick_in"] for w in differing}), "sheet": differing[0]["sheet"]}
    why = _unproven(used, here, drawing, rect, thick_in, concrete)
    return {"why": why} if why else {"thick_in": used[0]["thick_in"], "sheet": used[0]["sheet"]}


def _unproven(used: Sequence[Dict[str, Any]], here: Sequence[Dict[str, Any]], drawing: Dict[str, Any],
              rect: Sequence[float], thick_in: float, concrete: Sequence[Sequence[float]]) -> str:
    """Why the alignment cannot say that `used` is the wall in question, or "" where it is proven."""
    thinner = min([float(thick_in)] + [w["thick_in"] for w in used])
    off = max(w["off_in"] for w in used)
    if not off < thinner / 2.0:
        return f"the structural plan's alignment is off by up to {off:g} in here, too much to tell that it is this wall"
    # OTHER members: one read twice or split is one, the wall being settled is none of them, and one of them stands
    # off that wall's line, where a shift along the wall would show
    _i, j = _axes(rect)
    mine = [w["box"] for w in used]
    others = []
    for g in independent([m for m in here if m["reg"] in {w["reg"] for w in used}]):
        if any(m["box"] in mine for m in g):
            continue
        stood = [m for m in g if _stands_on(m, drawing.get("columns") or [], concrete)]
        if stood:
            others.append(stood)
    away = any(m["box"][j] > rect[j + 2] + m["tol"] or m["box"][j + 2] < rect[j] - m["tol"] for g in others for m in g)
    if len(others) < MIN_OTHER_MEMBERS or not away:
        return "the structural plan's alignment here could not be checked against two other members on this floor"
    return ""


def thickness_findings(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The list of disagreements: walls the architect and the structural plan draw in the same place at two
    thicknesses, once per type and pair, with the feet in the building (lib.plan_wall_confirm.takeoff)."""
    from lib.plan_wall_confirm import CONCRETE, NOT_CONFIRMED, REASON, TYPE_NOT_SHOWN, floor_count, thickness_group
    seen: Dict[tuple, Dict[str, Any]] = {}
    for f in (result or {}).get("floors") or []:
        for e, is_open in [(x, False) for x in f["counted"]] + [(x, True) for x in f["open"]]:
            o = e.get("other_thickness")
            if not o:
                continue
            key = (f["track"], str(e["type"]), str(thickness_group(e["thick_in"])),
                   tuple(str(thickness_group(x)) for x in o["in"]))
            got = seen.setdefault(key, {"lf": 0.0, "counted": 0.0, "why": {}, "sheets": {}})
            # WHY THE FEET ARE IN NO FIGURE, where they are in none
            n = floor_count(f)
            why = ("the plan waits for its floors" if not n else
                   str(e.get("why") or "") if is_open else
                   "" if e["material"] == CONCRETE else "it is drawn one way and tagged another")
            if why == REASON[NOT_CONFIRMED]:
                why = "it waits for your answer"
            lf = e["lf"] * (n or 1)                         # (floors not known: the feet on the drawing, once)
            got["lf"] += lf
            if why:
                got["why"][why] = None
            else:
                got["counted"] += lf
            got["sheets"][str(o["sheet"] or "")] = None
    out = []
    for (track, wtype, arch, struct), got in sorted(seen.items()):
        who = "Concrete walls with no tag" if wtype == TYPE_NOT_SHOWN else f"{wtype} walls"
        sheets = _list_words([x for x in got["sheets"] if x])
        waiting = got["lf"] - got["counted"]
        why = "; ".join(got["why"])
        if not got["why"]:
            counted = f"They are counted at {arch} in."
        elif got["counted"] < 0.5:
            counted = f"Not counted yet, {why}."
        else:
            counted = (f"{got['counted']:,.0f} ft are counted at {arch} in; {waiting:,.0f} ft not counted yet, {why}.")
        out.append({"kind": "drawings_disagree_wall", "track": track, "sheet": None,
                    "key": f"wall-{track}-{wtype}-{arch}-{'-'.join(struct)}",
                    "sentence": f"{who}: the architect draws {arch} in and the structural plan"
                                f"{f' ({sheets})' if sheets else ''} draws {_list_words(struct)} in in the same place, "
                                f"{got['lf']:,.0f} ft. {counted} Ask the architect.",
                    "places": []})
    return out


# ── the legend's words ──────────────────────────────────────────────────────

#: THE CLOSED LIST of words that make a wall block (masonry). "MASONRY EQ." ("masonry equivalent", a fire rating) is not.
_BLOCK = re.compile(r"(?<![A-Z])(?:CMU|CONCRETE BLOCKS?|MASONRY UNITS?|BLOCKS?)(?![A-Z])(?!\s*EQ\b)")
_WORD_GAP_PT = 14.0
_CELL_REACH_PT = 170.0


def _mid(b: Sequence[Any]) -> float:
    return (float(b[2]) + float(b[4])) / 2.0


def _tag_of(word: str) -> Optional[str]:
    from lib.plan_walls_unlayered import is_wall_tag, norm_tag
    w = str(word).strip("()[],.:;")
    return norm_tag(w) if is_wall_tag(w) else None


def legend_words(boxes: Sequence[tuple], rows: Sequence[Dict[str, Any]]) -> Dict[str, List[str]]:
    """{"block": tags the legend's words make block walls, "tags": every tag word standing in the legend's tag column}.

    A block word that follows a tag's name ("(W-3 CMU)") is that tag's alone, also in a cell several tags share. One
    that names no tag is the tag's whose description cell it stands in."""
    words = [b for b in boxes if b[5] == "ltr"]
    block: set = set()
    named: set = set()                                   # block words already given to the tag written before them
    for k, b in enumerate(words):
        tag = _tag_of(b[0])
        if not tag:
            continue
        line = sorted((c for c in words if abs(_mid(c) - _mid(b)) <= 3 and 0 <= c[1] - b[3] <= _WORD_GAP_PT),
                      key=lambda c: c[1])
        if not line:
            continue
        said = [line[0]]
        said += sorted((c for c in words if abs(_mid(c) - _mid(b)) <= 3 and 0 <= c[1] - line[0][3] <= _WORD_GAP_PT),
                       key=lambda c: c[1])[:1]
        text = " ".join(str(c[0]).strip("()[],.:;").upper() for c in said)
        m = _BLOCK.match(text)
        if m:
            block.add(tag)
            named.add(id(said[0]))
            if " " in m.group(0):
                named.add(id(said[-1]))
    cols = [float(r["x"]) for r in rows]
    tags = {}
    if rows:
        lo, hi = min(float(r["y"]) for r in rows) - 80.0, max(float(r["y"]) for r in rows) + 80.0
        for b in words:
            tag = _tag_of(b[0])
            if tag and lo <= _mid(b) <= hi and any(abs((b[1] + b[3]) / 2.0 - x) <= 12.0 for x in cols):
                tags[tag] = None
    for r in rows:
        x, y = float(r["x"]), float(r["y"])
        below = [_mid(c) for c in words if _tag_of(c[0]) and abs((c[1] + c[3]) / 2.0 - x) <= 12.0 and _mid(c) > y + 6.0]
        end = min(below, default=y + 40.0)
        cell = [c for c in words if y - 6.0 <= _mid(c) < end - 4.0 and x + 10.0 <= c[1] <= x + _CELL_REACH_PT
                and id(c) not in named]
        said = " ".join(str(c[0]).strip("()[],:;").upper()
                        for c in sorted(cell, key=lambda c: (_mid(c) // 6, c[1])))
        if _BLOCK.search(said):
            block.add(str(r["tag"]))
    return {"block": sorted(block), "tags": sorted(tags)}


def row_words(row: Dict[str, Any]) -> str:
    """"10 in chase" - one legend row in a few words, from its own description (a closed list)."""
    up = str(row.get("says") or row.get("describes") or "").upper()
    up = re.split(r'(?<=\s)\d{1,2}"', up)[0]              # (the next row's words are not this row's)
    concrete = row.get("fill") == "concrete" or ("CONCRETE" in up and "CHASE" not in up)
    what = "chase wall" if "CHASE" in up else "concrete wall" if concrete else "wall"
    if "FURRING" in up:
        what += " with furring"
    return f"{float(row['thickness_in']):g} in {what}"


def rows_for(rows: Sequence[Dict[str, Any]], wall_kind: Any, thick_in: float) -> List[Dict[str, Any]]:
    """The legend rows of one tag a wall can be: its drawn fill (a row whose swatch was not read fits either) and its
    drawn thickness, both."""
    want = "concrete" if wall_kind == "concrete" else "framed"
    return [r for r in rows if (r.get("fill") or want) == want and abs(float(r["thickness_in"]) - float(thick_in)) <= 0.75]


def _list_words(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def legend_findings(wall_rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """ONE item for the architect per set of drawings: tags the legend gives to several walls, and tags the plan uses
    that the legend does not have (lib.plan_walls writes both on the wall rows)."""
    many: Dict[str, Dict[str, set]] = {}
    absent: Dict[str, Dict[str, None]] = {}
    for r in wall_rows or []:
        p = r.get("payload") or {}
        tag = p.get("wall_type")
        if not tag:
            continue
        track = str(p.get("track") or "filed")
        if p.get("legend_rows"):
            said = many.setdefault(track, {}).setdefault(str(tag), set())
            said.update((-float(x["thickness_in"]), row_words(x)) for x in p["legend_rows"])
        if p.get("legend_missing"):
            absent.setdefault(track, {})[str(tag)] = None
    out = []
    for track in sorted(set(many) | set(absent)):
        bits = []
        for tag, said in sorted((many.get(track) or {}).items()):
            words = [w for _t, w in sorted(said)]
            n = {2: "two", 3: "three", 4: "four"}.get(len(words), str(len(words)))
            bits.append(f"the legend uses {tag} for {n} different walls ({', '.join(words)})")
        gone = sorted(absent.get(track) or {})
        if gone:
            bits.append(f"the plan uses {_list_words(gone)}, which the legend does not have")
        said = ", and ".join(bits)
        out.append({"kind": "drawings_disagree_legend", "track": track, "sheet": None, "key": f"legend-{track}",
                    "sentence": said[:1].upper() + said[1:] + ". Ask the architect which wall each one is.",
                    "places": []})
    return out
