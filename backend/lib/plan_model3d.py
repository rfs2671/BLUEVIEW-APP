"""A 3D model of a building, built from a project's own stored plan rows.

For ANY project, one GLB per DRAWING TRACK (the filed set and the owner's
post-CO set are never merged, summed or chosen between: each track's file
says its track). The rows it reads are the ones the glyph pass already
stores, nothing is re-read from a PDF here:

    plan_walls        walls (pieces, type, the viewport's printed scale)
    plan_structural   shear walls, braced frames, bearing walls, posts, beams,
                      headers, joist bays, hold-down zones (polygon_a: the A
                      plan's own display frame)
    plan_stacks       plumbing stacks (footprint_arch: a circle in that frame)
    plan_areas        apartment / room printed-area labels (the label box)
    plan_model3d      one registration row per level's architectural sheet
                      against the track's base level (this module's own
                      pass step, `registration_rows`)

and the LEVEL ELEVATIONS A SECTION PRINTS (plan_floor_to_floor's derived row:
"SECOND FLOOR 112.50' +12'-6\"" ...). Nothing here knows a project.

THE RULES (operator brief 2026-12-14: "accurate means every number shown as
confirmed is provably right from the drawing, and anything not provable is
REFUSED by name with the reason"):

  HEIGHTS  A level's elevation is a printed mark; an element on a level spans
           from that mark to the next printed mark above it. A WALL, POST,
           SHEAR WALL, BRACED FRAME, BEARING WALL AND STACK is drawn level to
           level and its node says "height not confirmed": no stored row
           carries the member's own height, and that drawn height is NEVER a
           quantity. A wall height printed as such on a sheet (a note that
           names the walls' height - `printed_wall_heights`) replaces it for
           walls only, and the node cites the sheet. BEAMS, HEADERS, JOIST
           BAYS, HOLD-DOWN ZONES AND AREA LABELS have no depth in any row
           (a box beam's "10SW10" is a label, not a depth): they are drawn as
           flat outlines at their level's line, never given a thickness.
           A project that prints no level marks gets NO model: a named
           refusal.
  PLACEMENT Every element is in the frame of its own level's architectural
           plan. Levels are stacked by plan_sheet.register_offset (the one
           offset rule, with its confidence floors) between each level's
           plan and the track's base level plan. An element on a sheet whose
           registration is missing or refused is LEFT OUT and listed under
           "refused" with the reason; it is never placed approximately.
  SCALE    Feet come from the printed scale of the plan's viewport (a wall
           row's scale_text, 1/4" = 1'-0" is 18 pt per foot). A sheet with no
           single printed scale, or one that differs from the base sheet's,
           has its elements refused.

No database, no network, no PDF here except `registration_rows`, which the
glyph pass calls with its page opener while the PDFs are on disk.
"""
from __future__ import annotations

import json
import logging
import math
import re
import struct
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

log = logging.getLogger(__name__)

#: where the pass writes its registration rows
COLLECTION = "plan_model3d"
RECORD_REGISTRATION = "model3d_registration"
RECORD_PAIR = "model3d_pair"
RECORD_UNAVAILABLE = "model3d_unavailable"
MODEL_VERSION = 1

TRACK_LABELS = {"filed": "Filed set", "post_co": "Owner's set after the CO"}

# ── what is drawn, and in what plain colour ────────────────────────────────

#: kind -> (r, g, b, a). Plain colours by kind, nothing else.
COLOURS: Dict[str, Tuple[float, float, float, float]] = {
    "wall": (0.62, 0.62, 0.66, 1.0),
    "shear_wall": (0.85, 0.15, 0.15, 1.0),
    "braced_frame": (0.95, 0.45, 0.10, 1.0),
    "bearing_wall": (0.55, 0.30, 0.65, 1.0),
    "post": (0.10, 0.25, 0.80, 1.0),
    "beam": (0.10, 0.55, 0.55, 1.0),
    "header": (0.10, 0.70, 0.45, 1.0),
    "joist_bay": (0.90, 0.80, 0.25, 0.55),
    "hold_down": (0.75, 0.10, 0.50, 1.0),
    "stack": (0.15, 0.65, 0.25, 1.0),
    "area": (0.55, 0.80, 0.95, 0.45),
}
#: A wall is coloured by its type, one plain hue per type (walls are grey,
#: untyped walls a lighter grey); the node keeps the type as text.
WALL_UNTYPED = (0.80, 0.80, 0.80, 1.0)

#: the structural elements this module draws as SOLIDS level to level
SOLID_STRUCTURE = ("shear_wall", "braced_frame", "bearing_wall", "post")
#: and as FLAT outlines at the level line (no depth in any stored row)
FLAT_STRUCTURE = ("beam", "header", "joist_bay", "hold_down")

#: the names a person sees (node extras, element counts, the refused list)
PLAIN = {"wall": "wall", "shear_wall": "shear wall", "braced_frame": "braced frame",
         "bearing_wall": "bearing wall", "post": "structural post", "beam": "beam", "header": "header",
         "joist_bay": "joist bay", "hold_down": "hold-down zone", "stack": "plumbing stack",
         "area": "area label", "stack_tag": "stack tag"}


def plain(kind: str) -> str:
    return PLAIN.get(kind, str(kind).replace("_", " "))


HEIGHT_NOT_CONFIRMED = "height not confirmed"
LEVEL_TO_LEVEL = "drawn level to level - " + HEIGHT_NOT_CONFIRMED
FLOOR_TO_FLOOR = "drawn floor to floor, as confirmed - not a clear wall height"
FLOOR_TO_FLOOR_TOLERANCE_IN = 0.25


def read_floor_to_floor(doc: Any) -> Optional[dict]:
    """The project's confirmed floor-to-floor height from whatever settings
    document the caller found (the project row's `plan_settings`, or the
    settings row itself): {"inches", "confirmed_by", "confirmed_at"} or None.
    Read defensively - a missing, empty or non-numeric value is "unset"."""
    if not isinstance(doc, dict):
        return None
    node = doc.get("plan_settings") if isinstance(doc.get("plan_settings"), dict) else doc
    try:
        inches = float(node.get("floor_to_floor_in"))
    except (TypeError, ValueError):
        return None
    if not inches > 0:
        return None
    by = node.get("confirmed_by")
    if isinstance(by, dict):
        by = by.get("name") or by.get("email")
    return {"inches": inches, "confirmed_by": str(by) if by else None,
            "confirmed_at": str(node.get("confirmed_at")) if node.get("confirmed_at") else None}


def check_floor_to_floor(lv: dict, ftf: Optional[dict]) -> Dict[str, Any]:
    """{"state": "unset"|"agrees"|"disagrees", "reason"}: the confirmed value
    against the level-to-level spans the printed marks give. All must agree."""
    if not ftf:
        return {"state": "unset"}
    spans = {k: (v["top"] - v["bottom"]) * 12.0 for k, v in lv["levels"].items()}
    bad = {k: h for k, h in spans.items() if abs(h - ftf["inches"]) > FLOOR_TO_FLOOR_TOLERANCE_IN}
    if not bad:
        return {"state": "agrees"}
    return {"state": "disagrees",
            "reason": (f"the confirmed floor-to-floor height is {ftf['inches']:g} in, but the printed level marks "
                       f"({lv['basis']}) give " + ", ".join(f"{k} {h:g} in" for k, h in sorted(bad.items()))
                       + ": which is right is not decided here")}
FLAT_OUTLINE = "flat outline at the level line - no depth printed"

#: a registered offset can only be taken between plans at one scale
_PPF_TOL = 1e-6


# ══════════════════════════════════════════════════════════════════════════
# scale
# ══════════════════════════════════════════════════════════════════════════

_SCALE = re.compile(
    r"(?P<n>\d+)(?:\s*/\s*(?P<d>\d+))?\s*(?:\"|”|''|IN\.?)?\s*=\s*"
    r"(?P<ft>\d+)\s*'\s*(?:-?\s*(?P<in>\d+)\s*(?:\"|”|'')?)?", re.I)


def points_per_foot(scale_text: Optional[str]) -> Optional[float]:
    """Page points per real foot from a printed scale note: 1/4" = 1'-0" is
    18. None when the text is not a plain inches-to-feet scale."""
    m = _SCALE.search(str(scale_text or "").replace("″", '"').replace("′", "'"))
    if not m:
        return None
    paper_in = int(m.group("n")) / (int(m.group("d")) if m.group("d") else 1)
    real_ft = int(m.group("ft")) + (int(m.group("in")) / 12.0 if m.group("in") else 0.0)
    if paper_in <= 0 or real_ft <= 0:
        return None
    return 72.0 * paper_in / real_ft


# ══════════════════════════════════════════════════════════════════════════
# levels: printed marks only
# ══════════════════════════════════════════════════════════════════════════

def resolve_levels(level_record: Optional[dict]) -> Dict[str, Any]:
    """{"ok": True, "levels": {token: {bottom, top, bottom_mark, top_mark,
    first_storey_from_datum}}, "marks": [...], "sheet": str, "basis": str} or
    {"ok": False, "reason": str}.

    `level_record` is plan_floor_to_floor's derived row (record_type
    "levels"): the marks a SECTION prints, already checked against every
    other page that prints the same names. A level's bottom is its own mark;
    its top is the next printed mark above. A first floor with no FIRST FLOOR
    mark is the storey from the lowest mark when that mark is a datum with no
    level of its own (ruling 48: "BASE PLANE to SECOND FLOOR", named as
    printed), and from nothing otherwise."""
    if not level_record:
        return {"ok": False, "reason": "no level marks are printed in the project's drawings "
                                       "(no section prints two named levels with elevations)"}
    p = level_record.get("payload") or {}
    if p.get("why"):
        return {"ok": False, "reason": "the printed level marks do not agree: " + str(p["why"])}
    marks = [m for m in p.get("levels") or [] if m.get("elevation_ft") is not None]
    if len(marks) < 2:
        return {"ok": False, "reason": "fewer than two level marks are printed"}
    marks = sorted(marks, key=lambda m: float(m["elevation_ft"]))
    sheet = str(level_record.get("sheet_number") or level_record.get("file_name") or "a section")
    out: Dict[str, Dict[str, Any]] = {}
    for i, m in enumerate(marks):
        tok = m.get("token")
        if not tok or i + 1 >= len(marks):
            continue
        nxt = marks[i + 1]
        out[tok] = {"bottom": float(m["elevation_ft"]), "top": float(nxt["elevation_ft"]),
                    "bottom_mark": _mark_text(m), "top_mark": _mark_text(nxt),
                    "first_storey_from_datum": False}
    first = marks[0]
    if (not first.get("token") and "FLOOR_1" not in out and len(marks) > 1
            and marks[1].get("token") == "FLOOR_2"):
        nxt = marks[1]
        out["FLOOR_1"] = {"bottom": float(first["elevation_ft"]), "top": float(nxt["elevation_ft"]),
                          "bottom_mark": _mark_text(first), "top_mark": _mark_text(nxt),
                          "first_storey_from_datum": True}
    basis = ("levels as printed on " + sheet + ": "
             + ", ".join(_mark_text(m) for m in marks))
    return {"ok": True, "levels": out, "marks": [_mark_text(m) for m in marks],
            "sheet": sheet, "basis": basis}


def _mark_text(m: dict) -> str:
    return f"{m.get('name')} {float(m['elevation_ft']):.2f}'"


_WALL_HEIGHT_NOTE = re.compile(
    r"(?:(?:WALLS?|PARTITIONS?)\s+(?:HEIGHT|HT\.?)|(?:HEIGHT|HT\.?)\s+OF\s+(?:ALL\s+)?(?:WALLS?|PARTITIONS?))"
    r"\s*(?:IS|ARE|=|:|-)?\s*(?P<tail>.{0,24})", re.I)


def printed_wall_heights(records: Iterable[dict]) -> Dict[str, Any]:
    """A wall height the drawings PRINT AS A WALL HEIGHT: a note that names
    "WALL HEIGHT" / "PARTITION HT." / "HEIGHT OF WALLS" with a dimension
    after it. {"inches": float, "sheets": [...], "text": ...} when every such
    note on every record agrees on one figure; {"inches": None, "why": ...}
    otherwise (none printed, or the notes differ - then none is used).
    Dimension parsing is plan_dimensions'. A ceiling height, a floor-to-floor
    or any other height is not a wall height and is never read here."""
    from lib import plan_dimensions as dims
    found: Dict[float, List[str]] = defaultdict(list)
    texts: Dict[float, str] = {}
    for r in records or []:
        q = str((r or {}).get("quote") or "")
        for m in _WALL_HEIGHT_NOTE.finditer(q):
            f = dims.find(m.group("tail"))
            if not f or not f[0].dims or f[0].dims[0].unit != "in":
                continue
            inches = float(f[0].dims[0].value)
            found[inches].append(str(r.get("sheet_number") or r.get("file_name") or "?"))
            texts.setdefault(inches, m.group(0).strip())
    if not found:
        return {"inches": None, "why": "no sheet prints a wall height"}
    if len(found) > 1:
        return {"inches": None, "why": "the sheets print different wall heights: " +
                "; ".join(f"{k:g} in on {', '.join(sorted(set(v)))}" for k, v in sorted(found.items()))}
    (inches, sheets), = found.items()
    return {"inches": inches, "sheets": sorted(set(sheets)), "text": texts[inches]}


# ══════════════════════════════════════════════════════════════════════════
# geometry -> meshes
# ══════════════════════════════════════════════════════════════════════════

class Mesh:
    """Triangles of one element: positions (n,3) float32, normals, indices."""
    __slots__ = ("pos", "nrm", "idx")

    def __init__(self):
        self.pos: List[Tuple[float, float, float]] = []
        self.nrm: List[Tuple[float, float, float]] = []
        self.idx: List[int] = []

    def quad(self, a, b, c, d, n):
        """A quad whose triangles face along `n` (winding fixed to it)."""
        u = np.subtract(b, a)
        v = np.subtract(c, a)
        if float(np.dot(np.cross(u, v), n)) < 0:
            a, b, c, d = d, c, b, a
        k = len(self.pos)
        for p in (a, b, c, d):
            self.pos.append(tuple(float(x) for x in p))
            self.nrm.append(tuple(float(x) for x in n))
        self.idx += [k, k + 1, k + 2, k, k + 2, k + 3]

    def box(self, x0, x1, y0, y1, z0, z1):
        """glTF axes: x east, y up, z south."""
        P = lambda x, y, z: (x, y, z)  # noqa: E731
        self.quad(P(x1, y0, z0), P(x1, y0, z1), P(x1, y1, z1), P(x1, y1, z0), (1, 0, 0))
        self.quad(P(x0, y0, z0), P(x0, y0, z1), P(x0, y1, z1), P(x0, y1, z0), (-1, 0, 0))
        self.quad(P(x0, y1, z0), P(x1, y1, z0), P(x1, y1, z1), P(x0, y1, z1), (0, 1, 0))
        self.quad(P(x0, y0, z0), P(x1, y0, z0), P(x1, y0, z1), P(x0, y0, z1), (0, -1, 0))
        self.quad(P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1), (0, 0, 1))
        self.quad(P(x0, y0, z0), P(x1, y0, z0), P(x1, y1, z0), P(x0, y1, z0), (0, 0, -1))

    def cylinder(self, cx, cz, r, y0, y1, sides: int = 16):
        ring = [(cx + r * math.cos(2 * math.pi * i / sides), cz + r * math.sin(2 * math.pi * i / sides))
                for i in range(sides)]
        for i in range(sides):
            (xa, za), (xb, zb) = ring[i], ring[(i + 1) % sides]
            mx, mz = (xa + xb) / 2 - cx, (za + zb) / 2 - cz
            ln = math.hypot(mx, mz) or 1.0
            self.quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (mx / ln, 0, mz / ln))
        for y, ny in ((y1, 1), (y0, -1)):
            c = len(self.pos)
            self.pos.append((cx, y, cz))
            self.nrm.append((0, ny, 0))
            for x, z in ring:
                self.pos.append((x, y, z))
                self.nrm.append((0, ny, 0))
            for i in range(sides):
                a, b = c + 1 + i, c + 1 + (i + 1) % sides
                tri = (c, a, b)
                p0, p1, p2 = (np.array(self.pos[j]) for j in tri)
                if float(np.dot(np.cross(p1 - p0, p2 - p0), (0, ny, 0))) < 0:
                    tri = (c, b, a)
                self.idx += list(tri)

    def flat(self, pts_xz: Sequence[Tuple[float, float]], y: float):
        """A zero-thickness convex polygon at height y, visible from both sides."""
        n = len(pts_xz)
        for ny in (1, -1):
            k = len(self.pos)
            for x, z in pts_xz:
                self.pos.append((x, y, z))
                self.nrm.append((0, ny, 0))
            for i in range(1, n - 1):
                tri = (k, k + i, k + i + 1)
                p0, p1, p2 = (np.array(self.pos[j]) for j in tri)
                if float(np.dot(np.cross(p1 - p0, p2 - p0), (0, ny, 0))) < 0:
                    tri = (k, k + i + 1, k + i)
                self.idx += list(tri)


def _is_convex(pts: Sequence[Tuple[float, float]]) -> bool:
    n, sign = len(pts), 0
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        cx, cy = pts[(i + 2) % n]
        cr = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        if abs(cr) < 1e-9:
            continue
        s = 1 if cr > 0 else -1
        if sign and s != sign:
            return False
        sign = s
    return n >= 3 and sign != 0


def _signed_volume(m: Mesh) -> float:
    p = np.array(m.pos, dtype=float)
    t = np.array(m.idx, dtype=int).reshape(-1, 3)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


# ══════════════════════════════════════════════════════════════════════════
# the GLB file (standard library + numpy)
# ══════════════════════════════════════════════════════════════════════════

def write_glb(elements: Sequence[dict], meshes: Sequence[Mesh], *, name: str,
              extras: Dict[str, Any]) -> bytes:
    """glTF 2.0 binary: one node per element (name and extras say what it is),
    grouped under one "LAYER <kind>" node per kind, one material per kind.
    Units feet; X east, Y up (the printed elevation), Z south."""
    blob = bytearray()
    views: List[dict] = []
    accessors: List[dict] = []

    def add(arr: np.ndarray, target: int, ctype: int, typ: str, with_bounds: bool) -> int:
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": int(arr.nbytes), "target": target})
        blob.extend(arr.tobytes())
        acc = {"bufferView": len(views) - 1, "componentType": ctype, "count": int(len(arr)), "type": typ}
        if with_bounds:
            acc["min"] = [float(x) for x in arr.min(0)]
            acc["max"] = [float(x) for x in arr.max(0)]
        accessors.append(acc)
        return len(accessors) - 1

    kinds = sorted({e["kind"] for e in elements})
    materials = []
    for k in kinds:
        r, g, b, a = COLOURS.get(k, (0.7, 0.7, 0.7, 1.0))
        mat: Dict[str, Any] = {"name": k, "pbrMetallicRoughness": {
            "baseColorFactor": [r, g, b, a], "metallicFactor": 0.0, "roughnessFactor": 0.9},
            "doubleSided": True}
        if a < 1.0:
            mat["alphaMode"] = "BLEND"
        materials.append(mat)
    mat_of = {k: i for i, k in enumerate(kinds)}
    untyped_mat = len(materials)
    materials.append({"name": "wall_untyped", "pbrMetallicRoughness": {
        "baseColorFactor": list(WALL_UNTYPED), "metallicFactor": 0.0, "roughnessFactor": 0.9},
        "doubleSided": True})

    nodes: List[dict] = []
    meshes_j: List[dict] = []
    groups: Dict[str, List[int]] = {}
    for e, m in zip(elements, meshes):
        pos = np.array(m.pos, dtype="<f4")
        nrm = np.array(m.nrm, dtype="<f4")
        idx = np.array(m.idx, dtype="<u4")
        ap = add(pos, 34962, 5126, "VEC3", True)
        an = add(nrm, 34962, 5126, "VEC3", False)
        ai = add(idx, 34963, 5125, "SCALAR", False)
        mi = untyped_mat if (e["kind"] == "wall" and not e.get("wall_type")) else mat_of[e["kind"]]
        meshes_j.append({"name": e["name"], "primitives": [{
            "attributes": {"POSITION": ap, "NORMAL": an}, "indices": ai, "material": mi}]})
        nodes.append({"name": e["name"], "mesh": len(meshes_j) - 1, "extras": e["extras"]})
        groups.setdefault(e["extras"]["kind"], []).append(len(nodes) - 1)
    layer_ids = []
    for k in sorted(groups):
        nodes.append({"name": f"LAYER {k}", "children": groups[k],
                      "extras": {"layer": "kind", "kind": k, "count": len(groups[k])}})
        layer_ids.append(len(nodes) - 1)
    nodes.append({"name": name, "children": layer_ids, "extras": extras})
    root = len(nodes) - 1
    js = {"asset": {"version": "2.0", "generator": f"lib.plan_model3d v{MODEL_VERSION}", "extras": extras},
          "scene": 0, "scenes": [{"name": name, "nodes": [root]}], "nodes": nodes, "meshes": meshes_j,
          "materials": materials, "accessors": accessors, "bufferViews": views,
          "buffers": [{"byteLength": len(blob)}]}
    jb = json.dumps(js, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    jb += b" " * (-len(jb) % 4)
    while len(blob) % 4:
        blob.append(0)
    total = 12 + 8 + len(jb) + 8 + len(blob)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(jb), b"JSON") + jb
            + struct.pack("<I4s", len(blob), b"BIN\x00") + bytes(blob))


def read_glb(data: bytes) -> Tuple[dict, bytes]:
    """(json, bin) of a GLB - the independent reader the checks use."""
    magic, ver, total = struct.unpack("<4sII", data[:12])
    if magic != b"glTF" or ver != 2 or total != len(data):
        raise ValueError("not a glTF 2.0 binary of its stated length")
    n, t = struct.unpack("<I4s", data[12:20])
    js = json.loads(data[20:20 + n])
    off = 20 + n
    bn, bt = struct.unpack("<I4s", data[off:off + 8])
    return js, data[off + 8:off + 8 + bn]


def element_nodes(js: dict) -> List[dict]:
    """The element nodes (those carrying a mesh) of a parsed GLB."""
    return [n for n in js["nodes"] if "mesh" in n]


def node_bounds(js: dict, node: dict) -> Tuple[np.ndarray, np.ndarray]:
    """(min, max) of one element node's positions, from its accessor."""
    acc = js["accessors"][js["meshes"][node["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    return np.array(acc["min"]), np.array(acc["max"])


# ══════════════════════════════════════════════════════════════════════════
# the model
# ══════════════════════════════════════════════════════════════════════════

def _walls(rows):
    return [r for r in rows if (r.get("record_type") == "wall" and (r.get("payload") or {}).get("kind") == "wall")]


def _page_of(row: dict) -> Optional[str]:
    rt = row.get("record_type")
    if rt == "structure":
        return str((row.get("a_sheet") or {}).get("page_id") or "") or None
    if rt == "stack":
        return str(row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id") or "") or None
    return str(row.get("page_id") or "") or None


def _sheet_of(row: dict) -> str:
    rt = row.get("record_type")
    if rt == "structure":
        return str((row.get("a_sheet") or {}).get("sheet_number") or row.get("s_sheet", {}).get("sheet_number") or "")
    if rt == "stack":
        return str(row.get("arch_sheet") or "")
    return str(row.get("sheet_number") or "")


def _level_of(row: dict) -> Optional[str]:
    from lib import plan_walls
    rt = row.get("record_type")
    if rt == "structure":
        return row.get("level")
    if rt == "stack":
        if row.get("level"):
            return row.get("level")
        return plan_walls.floor_of((row.get("a_sheet") or {}).get("sheet_title"))
    if rt == "wall":
        return (row.get("payload") or {}).get("floor") or plan_walls.floor_of(row.get("sheet_title"))
    return plan_walls.floor_of(row.get("sheet_title"))


_COLLECTION_OF = {"wall": "plan_walls", "structure": "plan_structural", "stack": "plan_stacks",
                  "area": "plan_areas"}


def _rid(row: dict) -> str:
    """The stored row's id, prefixed with its collection: plan_walls:<oid>."""
    oid = row.get("_id") or row.get("id")
    if oid is None:
        oid = f"ordinal{row.get('ordinal')}"
    return f"{_COLLECTION_OF.get(row.get('record_type'), 'row')}:{oid}"


class _Refusals:
    """Refusals, grouped by (kind, why); the per-element detail is kept."""

    def __init__(self):
        self.items: List[Dict[str, Any]] = []

    def add(self, kind: str, row_id: str, sheet: str, level: Optional[str], why: str, what: str = ""):
        self.items.append({"kind": kind, "id": row_id, "sheet": sheet, "level": level,
                           "what": what or kind, "why": why})

    def grouped(self) -> List[Dict[str, str]]:
        g: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        for it in self.items:
            g[(it["kind"], it["why"])].append(it)
        out = []
        for (kind, why), its in sorted(g.items()):
            sheets = sorted({str(i["sheet"]) for i in its if i["sheet"]})
            out.append({"what": f"{len(its)} {plain(kind)}"
                                + (f" on {', '.join(sheets)}" if sheets else ""),
                        "why": why})
        return out


def build_track(track: str, *, wall_rows: Sequence[dict], structure_rows: Sequence[dict],
                stack_rows: Sequence[dict], area_rows: Sequence[dict],
                level_record: Optional[dict], registrations: Sequence[dict],
                wall_height: Optional[dict] = None, label: Optional[str] = None,
                floor_to_floor: Optional[dict] = None) -> Dict[str, Any]:
    """One track's model: {"track", "label", "status": "ready"|"refused",
    "reason", "elements": [...], "refused": [...] (grouped), "refused_detail":
    [...], "counts": {kind: n}, "rows": {...}, "heights_basis", "glb": bytes}.

    Every row handed in ends in exactly one of two places - a node in the
    file, or a refusal that names it - and `rows` counts both."""
    label = label or TRACK_LABELS.get(track) or track
    res: Dict[str, Any] = {"track": track, "label": label, "status": "refused", "reason": None,
                           "elements": [], "refused": [], "refused_detail": [], "counts": {},
                           "rows": {}, "heights_basis": "", "glb": None, "levels": {},
                           "registrations": []}
    walls = [r for r in wall_rows if (r.get("payload") or {}).get("kind") == "wall"]
    structure = [r for r in structure_rows if r.get("record_type") == "structure"]
    stacks = [r for r in stack_rows if r.get("record_type") == "stack"]
    areas = [r for r in area_rows if r.get("record_type") == "area"]
    if not (walls or structure or stacks or areas):
        res["reason"] = "no plan rows are stored for this track: the glyph pass has not read it"
        return res
    lv = resolve_levels(level_record)
    if not lv["ok"]:
        res["reason"] = lv["reason"]
        return res
    ftf_check = check_floor_to_floor(lv, floor_to_floor)
    if ftf_check["state"] == "disagrees":
        res["reason"] = ftf_check["reason"]
        return res
    ftf_ok = ftf_check["state"] == "agrees"
    ltl = FLOOR_TO_FLOOR if ftf_ok else LEVEL_TO_LEVEL
    res["levels"] = lv["levels"]
    regs = {str(r.get("page_id")): r for r in registrations
            if r.get("record_type") == RECORD_REGISTRATION and r.get("track") == track}
    base = next((r for r in regs.values() if r.get("is_base")), None)
    if not regs or base is None:
        res["reason"] = ("no level-to-level registration is stored for this track: the model step "
                         "of the glyph pass has not run (it registers each level's plan to the base plan)")
        return res

    pairs = {(r.get("track"), str(r.get("other_page_id")), str(r.get("a_page_id"))): r for r in registrations
             if r.get("record_type") == RECORD_PAIR and r.get("track") == track}

    def pair_problem(row) -> Optional[str]:
        """Why the S->A (or P->A) registration this row stands on is not
        trusted, or None. The model step re-registers each pair with the one
        offset rule and its confidence floors; an element rests on its pair
        only when that pair is usable AND lands where the stored row put it."""
        if row.get("record_type") == "structure":
            other = str((row.get("s_sheet") or {}).get("page_id"))
        else:
            other = str(row.get("plumbing_page_id"))
        pr = pairs.get((track, other, _page_of(row) or ""))
        if pr is None:
            return "the model step has not re-registered the sheet this element was read from"
        if not pr.get("usable"):
            return ("its source sheet does not register to the architectural plan: "
                    + str(pr.get("refused") or "refused"))
        if not pr.get("agrees_with_stored"):
            return ("its source sheet registers to the architectural plan at "
                    f"{pr.get('dx'):.1f}, {pr.get('dy'):.1f} pt but the row was placed at "
                    f"{pr.get('stored_dx'):.1f}, {pr.get('stored_dy'):.1f}")
        return None

    refused = _Refusals()
    # ── the scale each A page prints (a verified wall viewport's note) ───
    page_ppf: Dict[str, set] = defaultdict(set)
    for w in walls:
        ppf = points_per_foot((w.get("payload") or {}).get("scale_text"))
        if ppf:
            page_ppf[str(w.get("page_id"))].add(round(ppf, 6))
    base_ppf_set = page_ppf.get(str(base.get("page_id")), set())
    base_ppf = next(iter(base_ppf_set)) if len(base_ppf_set) == 1 else None
    if base_ppf is None:
        res["reason"] = (f"the base plan {base.get('sheet_number')} prints no single scale in the wall rows, "
                         "so no length can be stated in feet")
        return res

    wall_h = wall_height or {}
    printed_h_in = wall_h.get("inches")

    elements: List[Dict[str, Any]] = []     # in BASE-frame points, before the origin shift

    def place(row, kind, ppf_override=None):
        """(dx, dy, ppf, level_info) for a row, or None after recording why."""
        pid, sheet, level = _page_of(row), _sheet_of(row), _level_of(row)
        what = kind
        if level is None:
            refused.add(kind, _rid(row), sheet, None, "the sheet's title names no level", what)
            return None
        if level not in lv["levels"]:
            refused.add(kind, _rid(row), sheet, level,
                        f"no level mark is printed for {level} (or none above it)", what)
            return None
        reg = regs.get(pid or "")
        if reg is None:
            refused.add(kind, _rid(row), sheet, level,
                        "this sheet has no stored registration to the base plan", what)
            return None
        if not reg.get("usable"):
            refused.add(kind, _rid(row), sheet, level,
                        "the sheet does not register to the base plan: " + str(reg.get("refused") or "refused"), what)
            return None
        s = page_ppf.get(pid or "", set())
        ppf = ppf_override if ppf_override else (next(iter(s)) if len(s) == 1 else None)
        if ppf is None:
            refused.add(kind, _rid(row), sheet, level, "the sheet prints no single scale", what)
            return None
        if abs(ppf - base_ppf) > _PPF_TOL:
            refused.add(kind, _rid(row), sheet, level,
                        f"the sheet's scale ({ppf:g} pt/ft) is not the base plan's ({base_ppf:g})", what)
            return None
        return (float(reg.get("dx") or 0.0), float(reg.get("dy") or 0.0), ppf, lv["levels"][level], level)

    def rect_pts(x0, y0, x1, y1, dx, dy):
        return (x0 - dx, y0 - dy, x1 - dx, y1 - dy)

    # walls ----------------------------------------------------------------
    for w in walls:
        p = w["payload"]
        ppf = points_per_foot(p.get("scale_text"))
        if ppf is None:
            refused.add("wall", _rid(w), _sheet_of(w), _level_of(w), "the wall's viewport prints no scale", "wall")
            continue
        got = place(w, "wall", ppf_override=ppf)
        if not got:
            continue
        dx, dy, _ppf, li, level = got
        shapes = [("rect",) + rect_pts(*pc, dx, dy) for pc in p.get("pieces") or [p.get("rect")] if pc]
        if not shapes:
            refused.add("wall", _rid(w), _sheet_of(w), level, "the row stores no geometry", "wall")
            continue
        if printed_h_in:
            z0, z1 = li["bottom"], li["bottom"] + printed_h_in / 12.0
            hs = f"printed wall height {printed_h_in:g} in ({', '.join(wall_h.get('sheets') or [])})"
        else:
            z0, z1, hs = li["bottom"], li["top"], ltl
        elements.append({"row": w, "kind": "wall", "shapes": shapes, "z0": z0, "z1": z1,
                         "level": level, "sheet": _sheet_of(w), "status": w.get("status"),
                         "height_status": hs, "wall_type": p.get("wall_type"),
                         "label": f"{p.get('wall_type') or 'untyped'} wall", "ppf": ppf})
    # structure ------------------------------------------------------------
    for s in structure:
        kind = s.get("element")
        if kind not in SOLID_STRUCTURE + FLAT_STRUCTURE:
            refused.add(str(kind), _rid(s), _sheet_of(s), s.get("level"),
                        "no model of this kind of element exists", str(kind))
            continue
        if s.get("placement") != "placed" or not s.get("polygon_a"):
            refused.add(kind, _rid(s), _sheet_of(s), s.get("level"),
                        "not placed on the architectural plan: " + str(s.get("refused") or "no registered polygon"), kind)
            continue
        got = place(s, kind)
        if not got:
            continue
        pp = pair_problem(s)
        if pp:
            refused.add(kind, _rid(s), _sheet_of(s), got[4], pp, kind)
            continue
        dx, dy, ppf, li, level = got
        poly = [(x - dx, y - dy) for x, y in s["polygon_a"]]
        if len(poly) < 3:
            refused.add(kind, _rid(s), _sheet_of(s), level, "a line, not an outline", kind)
            continue
        if kind in SOLID_STRUCTURE:
            z0, z1, hs = li["bottom"], li["top"], ltl
            if len(poly) == 4 and _axis_rect(poly):
                shapes = [("rect",) + _bbox(poly)]
            elif _is_convex(poly):
                shapes = [("prism", poly)]
            else:
                refused.add(kind, _rid(s), _sheet_of(s), level, "the outline is not convex", kind)
                continue
        else:
            if not _is_convex(poly):
                refused.add(kind, _rid(s), _sheet_of(s), level, "the outline is not convex", kind)
                continue
            z0, z1, hs = li["bottom"], None, FLAT_OUTLINE
            shapes = [("flat", poly)]
        elements.append({"row": s, "kind": kind, "shapes": shapes, "z0": z0, "z1": z1,
                         "level": level, "sheet": _sheet_of(s), "status": s.get("placement"),
                         "height_status": hs, "tag": s.get("tag"), "size": (s.get("attrs") or {}).get("size"),
                         "label": s.get("label") or kind, "ppf": ppf})
    # stacks ---------------------------------------------------------------
    for s in stacks:
        if s.get("status") != "located":
            refused.add("stack_tag", _rid(s), _sheet_of(s), None,
                        "no pipe circle was found for the tag: " + str(s.get("reason") or s.get("status")), "stack tag")
            continue
        if s.get("level") == "BELOW_SLAB":
            refused.add("stack", _rid(s), _sheet_of(s), "BELOW_SLAB",
                        "below the slab: no level elevation is printed for it", "stack")
            continue
        fp = s.get("footprint_arch")
        if not fp:
            refused.add("stack", _rid(s), _sheet_of(s), _level_of(s),
                        "not placed on the architectural plan: " + str(s.get("placement_refused") or "no footprint"), "stack")
            continue
        got = place(s, "stack")
        if not got:
            continue
        pp = pair_problem(s)
        if pp:
            refused.add("stack", _rid(s), _sheet_of(s), got[4], pp, "stack")
            continue
        dx, dy, ppf, li, level = got
        elements.append({"row": s, "kind": "stack", "shapes": [("circle", fp["x"] - dx, fp["y"] - dy, float(fp["r"]))],
                         "z0": li["bottom"], "z1": li["top"], "level": level, "sheet": _sheet_of(s),
                         "status": s.get("status"), "height_status": ltl, "tag": s.get("tag_id"),
                         "label": f"stack {s.get('tag_id')}", "ppf": ppf})
    # areas ----------------------------------------------------------------
    for a in areas:
        box = (a.get("payload") or {}).get("printed_box")
        if not box:
            refused.add("area", _rid(a), _sheet_of(a), _level_of(a),
                        "the sheet prints no area for it: there is no label position", "area")
            continue
        got = place(a, "area")
        if not got:
            continue
        dx, dy, ppf, li, level = got
        x0, y0, x1, y1 = rect_pts(*box, dx, dy)
        elements.append({"row": a, "kind": "area", "shapes": [("flat", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])],
                         "z0": li["bottom"], "z1": None, "level": level, "sheet": _sheet_of(a),
                         "status": a.get("status"),
                         "height_status": "the printed label's box at the floor line - not the room's outline",
                         "tag": a.get("unit"), "label": f"area {a.get('unit') or (a.get('payload') or {}).get('name') or ''}".strip(),
                         "ppf": ppf})

    if not elements:
        res.update(reason="no element could be placed: " + "; ".join(
            f"{g['what']}: {g['why']}" for g in refused.grouped()[:3]),
            refused=refused.grouped(), refused_detail=refused.items)
        res["rows"] = _row_counts(walls, structure, stacks, areas, [], refused.items)
        return res

    # ── the origin: the base level's wall outline, SW corner ──────────────
    bw = [e for e in elements if e["kind"] == "wall" and _page_of(e["row"]) == str(base.get("page_id"))]
    pool = bw or [e for e in elements if _page_of(e["row"]) == str(base.get("page_id"))] or elements
    xs = [v for e in pool for sh in e["shapes"] for v in _xs(sh)]
    ys = [v for e in pool for sh in e["shapes"] for v in _ys(sh)]
    x_min, x_max, y_min, y_max = min(xs), max(xs), min(ys), max(ys)
    ppf = base_ppf
    outline = {"x0": 0.0, "x1": (x_max - x_min) / ppf, "z0": (y_min - y_max) / ppf, "z1": 0.0,
               "from": "the base level's walls" if bw else "the base level's elements"}

    meshes: List[Mesh] = []
    outs: List[Dict[str, Any]] = []
    for e in elements:
        m = Mesh()
        fx = lambda x: (x - x_min) / ppf          # noqa: E731
        fz = lambda y: (y - y_max) / ppf          # noqa: E731
        y0, y1 = e["z0"], e["z1"]
        for sh in e["shapes"]:
            if sh[0] == "rect":
                _, a, b, c, d = sh
                m.box(fx(min(a, c)), fx(max(a, c)), y0, y1, fz(min(b, d)), fz(max(b, d)))
            elif sh[0] == "circle":
                _, cx, cy, r = sh
                m.cylinder(fx(cx), fz(cy), r / ppf, y0, y1)
            elif sh[0] == "prism":
                pts = [(fx(x), fz(y)) for x, y in sh[1]]
                m.flat(pts, y0)
                m.flat(pts, y1)
                for i in range(len(pts)):
                    (xa, za), (xb, zb) = pts[i], pts[(i + 1) % len(pts)]
                    nx, nz = (zb - za), -(xb - xa)
                    ln = math.hypot(nx, nz) or 1.0
                    m.quad((xa, y0, za), (xb, y0, zb), (xb, y1, zb), (xa, y1, za), (nx / ln, 0, nz / ln))
            elif sh[0] == "flat":
                m.flat([(fx(x), fz(y)) for x, y in sh[1]], y0)
        meshes.append(m)
        row = e["row"]
        rid = _rid(row)
        status = e["status"] or ""
        name = f"{plain(e['kind'])} | {e['sheet']} | {e['level']} | {status} | {rid}"
        ex = {"id": rid, "row_id": rid, "kind": plain(e["kind"]), "class": plain(e["kind"]), "track": track, "sheet": e["sheet"],
              "level": e["level"], "status": status, "height_status": e["height_status"],
              "label": e.get("label"), "tag": e.get("tag"), "size": e.get("size"),
              "wall_type": e.get("wall_type"),
              "z_bottom_ft": round(e["z0"], 4), "z_top_ft": None if e["z1"] is None else round(e["z1"], 4),
              "height_confirmed": e["height_status"].startswith("printed wall height")}
        e["name"], e["extras"] = name, ex
        outs.append(e)

    counts: Dict[str, int] = defaultdict(int)
    for e in outs:
        counts[plain(e["kind"])] += 1
    manifest = []
    for e in outs:
        manifest.append({k: e["extras"][k] for k in ("id", "kind", "sheet", "level", "status", "height_status",
                                                      "label", "tag", "z_bottom_ft", "z_top_ft", "height_confirmed")})
    gmeta = {"track": track, "track_label": label, "units": "feet (1 scene unit = 1 ft)",
             "axes": "glTF X=east, Y=up (printed elevation, ft), Z=south; origin at the base level's south-west corner",
             "tracks_never_summed": True, "model_version": MODEL_VERSION,
             "heights_basis": _heights_basis(lv, printed_h_in, wall_h, floor_to_floor if ftf_ok else None),
             "outline_ft": outline, "base_sheet": base.get("sheet_number")}
    glb = write_glb(outs, meshes, name=f"model_{track}", extras=gmeta)
    res.update({"status": "ready", "reason": None, "elements": manifest, "counts": dict(counts),
                "refused": refused.grouped(), "refused_detail": refused.items,
                "rows": _row_counts(walls, structure, stacks, areas, outs, refused.items),
                "heights_basis": gmeta["heights_basis"], "glb": glb, "outline_ft": outline,
                "origin_pt": {"x": x_min, "y": y_max, "pt_per_ft": ppf, "frame": f"{base.get('sheet_number')} display points"},
                "registrations": [{k: r.get(k) for k in ("sheet_number", "level", "is_base", "usable", "dx", "dy",
                                                         "anchors", "margin", "anchor_fraction", "refused")}
                                  for r in regs.values()]})
    return res


def _row_counts(walls, structure, stacks, areas, drawn, refusals) -> Dict[str, Dict[str, int]]:
    out = {}
    drawn_by = defaultdict(int)
    for e in drawn:
        drawn_by[e["row"].get("record_type")] += 1
    ref_by = defaultdict(int)
    for r in refusals:
        ref_by[r["kind"]] += 1
    for name, rt, rows in (("walls", "wall", walls), ("structure", "structure", structure),
                           ("stacks", "stack", stacks), ("areas", "area", areas)):
        out[name] = {"rows": len(rows), "drawn": drawn_by.get(rt, 0), "refused": len(rows) - drawn_by.get(rt, 0)}
    return out


def _heights_basis(lv: dict, printed_in, wall_h, ftf=None) -> str:
    s = lv["basis"] + ". "
    first = [k for k, v in lv["levels"].items() if v.get("first_storey_from_datum")]
    if first:
        s += "The first storey runs from the lowest printed mark, as printed. "
    if printed_in:
        s += (f"Walls are {printed_in:g} in high as printed ({', '.join(wall_h.get('sheets') or [])}). ")
    elif ftf:
        who = ftf.get("confirmed_by") or "the project's operator"
        when = f" on {ftf['confirmed_at']}" if ftf.get("confirmed_at") else ""
        s = (f"Floor to floor, printed on {lv['sheet']} ({ftf['inches']:g} in between every pair of marks) and "
             f"confirmed by {who}{when}. " + s +
             "Walls, posts, shear walls, braced frames, bearing walls and stacks are drawn the full floor to floor: "
             "that is not a clear wall height and is never a quantity. ")
    else:
        s += ("No sheet prints a wall height: walls are drawn level to level and marked 'height not confirmed'; "
              "that drawn height is never a quantity. ")
    if not ftf:
        s += ("Posts, shear walls, braced frames, bearing walls and stacks are also drawn level to level, "
              "height not confirmed. ")
    s += ("Beams, headers, joist bays, hold-down zones and area labels have no printed "
          "depth: flat outlines at the level line.")
    return s


def _axis_rect(poly) -> bool:
    xs = sorted({round(p[0], 3) for p in poly})
    ys = sorted({round(p[1], 3) for p in poly})
    return len(xs) == 2 and len(ys) == 2


def _bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return (min(xs), min(ys), max(xs), max(ys))


def _xs(sh):
    if sh[0] == "rect":
        return (sh[1], sh[3])
    if sh[0] == "circle":
        return (sh[1] - sh[3], sh[1] + sh[3])
    return tuple(p[0] for p in sh[1])


def _ys(sh):
    if sh[0] == "rect":
        return (sh[2], sh[4])
    if sh[0] == "circle":
        return (sh[2] - sh[3], sh[2] + sh[3])
    return tuple(p[1] for p in sh[1])


def build_all(*, wall_rows: Sequence[dict], structure_rows: Sequence[dict], stack_rows: Sequence[dict],
              area_rows: Sequence[dict], level_records: Dict[str, Optional[dict]],
              registrations: Sequence[dict], wall_heights: Optional[Dict[str, dict]] = None,
              labels: Optional[Dict[str, str]] = None, floor_to_floor: Optional[dict] = None) -> Dict[str, Dict[str, Any]]:
    """{track: build_track(...)} for every track that has a stored row. The
    tracks are built from their own rows only: a row is never read for a
    track that does not carry it. `level_records` / `wall_heights`: by track."""
    def track_of(r):
        return r.get("track") or (r.get("payload") or {}).get("track")

    tracks = sorted({track_of(r) for rows in (wall_rows, structure_rows, stack_rows, area_rows)
                     for r in rows if track_of(r) in ("filed", "post_co")})
    out = {}
    for t in tracks:
        out[t] = build_track(
            t, wall_rows=[r for r in wall_rows if track_of(r) == t],
            structure_rows=[r for r in structure_rows if track_of(r) == t],
            stack_rows=[r for r in stack_rows if track_of(r) == t],
            area_rows=[r for r in area_rows if track_of(r) == t],
            level_record=(level_records or {}).get(t), registrations=registrations,
            wall_height=(wall_heights or {}).get(t), label=(labels or {}).get(t),
            floor_to_floor=floor_to_floor)
    return out


def summary(models: Dict[str, Dict[str, Any]], project_id: str) -> Dict[str, Any]:
    """The route's JSON (GET .../plan-model3d). The contract:
    {"status": "ready"|"not_ready", "reason", "tracks": [{"track", "label",
    "url", "elements": {kind: n}, "refused": [{"what", "why"}],
    "heights_basis"}]}. A track that could not be built is not in `tracks`;
    when none could, the status is not_ready and the reasons are named."""
    tracks = []
    why = []
    for t, m in models.items():
        if m["status"] != "ready":
            why.append(f"{m['label']}: {m['reason']}")
            continue
        tracks.append({"track": t, "label": m["label"],
                       "url": f"/api/projects/{project_id}/plan-model3d/{t}.glb",
                       "elements": m["counts"], "refused": m["refused"],
                       "heights_basis": m["heights_basis"]})
    if not tracks:
        return {"status": "not_ready", "reason": "; ".join(why) or "no plan rows are stored for this project",
                "tracks": []}
    return {"status": "ready", "reason": ("; ".join(why) or None), "tracks": tracks}


# ══════════════════════════════════════════════════════════════════════════
# the glyph pass's step: register every level's plan to the base plan
# ══════════════════════════════════════════════════════════════════════════

def _level_key(level: Optional[str]) -> Tuple[int, int]:
    from lib.plans.level_suggestion import floor_number
    if not level:
        return (9, 0)
    n = floor_number(level)
    if n is not None:
        return (1, n)
    return {"CELLAR": (0, 0), "GROUND": (0, 1), "MEZZANINE": (2, 0), "ROOF": (3, 0),
            "BULKHEAD": (4, 0)}.get(level, (8, 0))


def level_pages(rows: Iterable[dict]) -> Dict[Tuple[str, str], dict]:
    """{(track, page_id): page dict} - the architectural plan pages the
    stored rows stand on, with the level their title names."""
    out: Dict[Tuple[str, str], dict] = {}
    for r in rows:
        rt = r.get("record_type")
        track = r.get("track") or (r.get("payload") or {}).get("track")
        if rt == "wall" and (r.get("payload") or {}).get("kind") != "wall":
            continue
        if rt == "structure":
            pg = dict(r.get("a_sheet") or {})
        elif rt == "stack":
            pg = dict(r.get("a_sheet") or {})
        elif rt in ("wall", "area"):
            pg = {k: r.get(k) for k in ("page_id", "file_id", "file_name", "page_number", "sheet_number",
                                        "sheet_title", "file_hash")}
        else:
            continue
        if not (track and pg.get("page_id") and pg.get("file_id") and pg.get("page_number")):
            continue
        pg["level"] = _level_of(r)
        pg["track"] = track
        out.setdefault((track, str(pg["page_id"])), pg)
    return out


def pair_requests(rows: Iterable[dict], pages: Optional[Dict[str, dict]] = None) -> Dict[Tuple[str, str, str, str], dict]:
    """{(track, kind, other_page_id, a_page_id): {"other": page, "a": page,
    "stored": {dx, dy}}} - the S->A and P->A pairs the stored structure and
    stack rows stand on. `pages` (page_id -> the pass's page dict) supplies
    a page's file id, which the stack rows do not carry for the P sheet."""
    pages = pages or {}
    out: Dict[Tuple[str, str, str, str], dict] = {}
    for r in rows:
        rt = r.get("record_type")
        track = r.get("track")
        reg = r.get("registration") or {}
        if rt == "structure" and r.get("s_sheet") and r.get("a_sheet"):
            other, a, kind = dict(r["s_sheet"]), dict(r["a_sheet"]), "structure"
        elif rt == "stack" and r.get("plumbing_page_id") and r.get("a_sheet") and r.get("status") == "located":
            other = {"page_id": r["plumbing_page_id"], "file_name": r.get("plumbing_file"),
                     "page_number": r.get("plumbing_page"), "sheet_number": r.get("plumbing_sheet")}
            a, kind = dict(r["a_sheet"]), "stack"
        else:
            continue
        if reg.get("dx") is None or not other.get("page_id") or not a.get("page_id"):
            continue
        other = {**pages.get(str(other["page_id"]), {}), **{k: v for k, v in other.items() if v is not None}}
        a = {**pages.get(str(a["page_id"]), {}), **{k: v for k, v in a.items() if v is not None}}
        out.setdefault((track, kind, str(other["page_id"]), str(a["page_id"])),
                       {"other": other, "a": a, "stored": {"dx": reg.get("dx"), "dy": reg.get("dy")}})
    return out


def registration_rows(rows: Sequence[dict], open_page: Callable[[dict], Any], *,
                      project_id: str, company_id: Optional[str],
                      pages: Optional[Dict[str, dict]] = None) -> List[dict]:
    """THE PASS STEP: for each track, load each level's architectural plan
    and register it to the track's base plan (the lowest numbered floor) with
    plan_sheet.register_offset - the one offset rule, its confidence floors
    unchanged. One stored row per plan, usable or refused with the reason;
    the base plan's row is `is_base` with a zero offset. Heavy (it reads the
    PDFs); the glyph pass holds the pages open."""
    from lib import plan_registration as reg
    from lib import plan_sheet as PS
    all_pages = pages or {}
    pages = level_pages(rows)
    by_track: Dict[str, List[dict]] = defaultdict(list)
    for (t, _pid), pg in pages.items():
        by_track[t].append(pg)
    out: List[dict] = []
    loaded: Dict[str, dict] = {}

    def sheet_of(pg: dict) -> dict:
        """One page, read once however many registrations use it."""
        key = str(pg.get("page_id"))
        if key not in loaded:
            op = open_page({**all_pages.get(key, {}), **pg})
            try:
                loaded[key] = PS.load_sheet(op)
            finally:
                op.close()
        return loaded[key]

    for t in sorted(by_track):
        pgs = sorted((p for p in by_track[t] if p.get("level")), key=lambda p: (_level_key(p["level"]), str(p.get("sheet_number"))))
        for p in by_track[t]:
            if not p.get("level"):
                out.append(_reg_row(t, p, None, False, refused="the sheet's title names no level",
                                    project_id=project_id, company_id=company_id))
        if not pgs:
            continue
        base = pgs[0]
        bsheet = sheet_of(base)
        out.append(_reg_row(t, base, base, True, usable=True, dx=0.0, dy=0.0,
                            project_id=project_id, company_id=company_id))
        for p in pgs[1:]:
            r = PS.register_offset(bsheet, sheet_of(p))
            out.append(_reg_row(t, p, base, False, usable=bool(r.get("usable")), dx=r.get("dx"), dy=r.get("dy"),
                                reg=r, refused=r.get("refused"), project_id=project_id, company_id=company_id))
    # the pairs the structure and stack rows stand on, re-registered by the
    # same rule: usable under the floors AND where the stored row put it
    tol = PS._pts(reg.ANCHOR_MATCH_RADIUS_IN)
    for (t, kind, opid, apid), want in sorted(pair_requests(rows, all_pages).items(), key=str):
        apg = {**all_pages.get(apid, {}), **want["a"]}
        opg = {**all_pages.get(opid, {}), **want["other"]}
        try:
            r = PS.register_offset(sheet_of(apg), sheet_of(opg))
        except Exception as e:                        # a sheet that will not open is a refusal, not a crash
            r = {"usable": False, "dx": None, "dy": None, "refused": f"could not be read: {type(e).__name__}: {e}"[:300]}
        sdx, sdy = want["stored"]["dx"], want["stored"]["dy"]
        agrees = bool(r.get("usable") and r.get("dx") is not None
                      and abs(r["dx"] - sdx) <= tol and abs(r["dy"] - sdy) <= tol)
        out.append({"record_type": RECORD_PAIR, "model_version": MODEL_VERSION, "project_id": str(project_id),
                    "company_id": company_id, "track": t, "kind": kind,
                    "other_page_id": opid, "other_sheet": opg.get("sheet_number"),
                    "a_page_id": apid, "a_sheet": apg.get("sheet_number"),
                    "usable": bool(r.get("usable")), "agrees_with_stored": agrees,
                    "dx": r.get("dx"), "dy": r.get("dy"), "stored_dx": sdx, "stored_dy": sdy,
                    "anchors": r.get("anchors"), "best_peak_anchors": r.get("best_peak_anchors"),
                    "second_peak_anchors": r.get("second_peak_anchors"), "margin": r.get("margin"),
                    "anchor_fraction": r.get("anchor_fraction"), "refused": r.get("refused")})
    return out


def _reg_row(track, page, base, is_base, *, usable=False, dx=None, dy=None, reg=None, refused=None,
             project_id, company_id) -> dict:
    reg = reg or {}
    return {"record_type": RECORD_REGISTRATION, "model_version": MODEL_VERSION,
            "project_id": str(project_id), "company_id": company_id, "track": track,
            "page_id": str(page.get("page_id")), "sheet_number": page.get("sheet_number"),
            "sheet_title": page.get("sheet_title"), "file_name": page.get("file_name"),
            "level": page.get("level"), "is_base": bool(is_base),
            "base_page_id": str((base or {}).get("page_id")) if base else None,
            "base_sheet": (base or {}).get("sheet_number"),
            "usable": bool(usable), "dx": None if dx is None else float(dx), "dy": None if dy is None else float(dy),
            "anchors": reg.get("anchors"), "best_peak_anchors": reg.get("best_peak_anchors"),
            "second_peak_anchors": reg.get("second_peak_anchors"), "margin": reg.get("margin"),
            "anchor_fraction": reg.get("anchor_fraction"), "rms_in": reg.get("rms_in"),
            "refused": refused}


def unavailable(error: BaseException, when, *, project_id: str) -> dict:
    """The one row a failed step writes: an empty collection only ever means
    "not yet run"."""
    return {"record_type": RECORD_UNAVAILABLE, "project_id": str(project_id), "model_version": MODEL_VERSION,
            "error": f"{type(error).__name__}: {error}"[:500], "at": when}


__all__ = ["COLLECTION", "RECORD_REGISTRATION", "RECORD_PAIR", "pair_requests", "RECORD_UNAVAILABLE", "points_per_foot", "resolve_levels",
           "printed_wall_heights", "read_floor_to_floor", "check_floor_to_floor", "build_track", "build_all", "summary", "registration_rows", "write_glb",
           "read_glb", "element_nodes", "node_bounds", "level_pages", "unavailable"]
