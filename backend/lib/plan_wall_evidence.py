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

_CONCRETE_ELEMENTS = ("shear_wall", "bearing_wall", "wall")
#: rounding slack only (the measured registration error is added to it)
EPS_PT = 0.5


def concrete_walls(struct_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The structural plans' concrete walls that stand on an architectural page: placed, drawn at this level, under a
    registration that is proven (lib.plan_column_proof.stored_registration), with its worst residual in points."""
    from lib.plan_column_proof import stored_registration
    out: List[Dict[str, Any]] = []
    for r in struct_rows or []:
        a = r.get("attrs") or {}
        poly = r.get("polygon_a")
        if r.get("element") not in _CONCRETE_ELEMENTS or r.get("placement") != "placed" or not poly \
                or a.get("material") != "concrete" or a.get("drawn_as", "at_level") != "at_level":
            continue
        state, res, _why = stored_registration(r.get("registration"))
        m = re.match(r"FLOOR_(\d+)$", str(r.get("level") or ""))
        if state != "usable" or res is None or not m:
            continue
        xs, ys = [float(p[0]) for p in poly], [float(p[1]) for p in poly]
        box = [min(xs), min(ys), max(xs), max(ys)]
        # a wall turned off the axes has no across-band to compare: it settles nothing
        if abs(float(a.get("skew_deg") or 0.0)) > 0.5:
            continue
        sheet = r.get("a_sheet") or {}
        out.append({"box": box, "thick_in": float(a.get("thickness_in") or 0), "tol": res, "floor": int(m.group(1)),
                    "track": str(r.get("track") or "filed"), "page_id": sheet.get("page_id"),
                    "file_id": sheet.get("file_id"), "page_number": sheet.get("page_number"),
                    "sheet": (r.get("s_sheet") or {}).get("sheet_number")})
    return out


def _covers(rect: Sequence[float], walls: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The structural walls that together run the whole length of `rect` with their bands on its band, or []."""
    horizontal = (rect[2] - rect[0]) >= (rect[3] - rect[1])
    i, j = (0, 1) if horizontal else (1, 0)
    a0, a1, c0, c1 = rect[i], rect[i + 2], rect[j], rect[j + 2]
    on = []
    for w in walls:
        b, tol = w["box"], w["tol"]
        sa0, sa1, sc0, sc1 = b[i], b[i + 2], b[j], b[j + 2]
        over = min(c1, sc1 + tol) - max(c0, sc0 - tol)
        if over >= min(c1 - c0, sc1 - sc0) / 2.0 and min(a1, sa1 + tol) > max(a0, sa0 - tol):
            on.append((sa0 - tol, sa1 + tol, w))
    at = a0
    used = []
    for lo, hi, w in sorted(on, key=lambda t: (t[0], t[1])):
        if lo > at + EPS_PT:
            break
        if hi > at:
            at = hi
            used.append(w)
    return used if at >= a1 - EPS_PT else []


def shear_wall_at(walls: Sequence[Dict[str, Any]], drawing: Dict[str, Any], rect: Sequence[float]) -> Optional[Dict[str, Any]]:
    """{"thick_in", "sheet"} when the structural plans draw a concrete wall the whole way along `rect` on this drawing,
    on EVERY floor of the drawing the structure was read for; else None."""
    mine = [w for w in walls
            if w["track"] == drawing.get("track") and w["floor"] in (drawing.get("floors") or [])
            and ((w["page_id"] is not None and str(w["page_id"]) == str(drawing.get("page_id")))
                 or (w["file_id"] is not None and str(w["file_id"]) == str(drawing.get("file_id"))
                     and w["page_number"] == drawing.get("page_number")))]
    if not mine:
        return None
    found: List[Dict[str, Any]] = []
    for floor in sorted({w["floor"] for w in mine}):
        used = _covers(rect, [w for w in mine if w["floor"] == floor])
        if not used:
            return None
        found += used
    thick = {round(w["thick_in"]) for w in found}
    if len(thick) != 1 or not max(thick):
        return None                                        # two thicknesses along one wall: nothing is decided
    return {"thick_in": found[0]["thick_in"], "sheet": found[0]["sheet"]}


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
