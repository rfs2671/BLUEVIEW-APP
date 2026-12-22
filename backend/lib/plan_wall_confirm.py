"""A PERSON CONFIRMS THE WALLS THE DRAWINGS COULD NOT PROVE (Roy, 2026-12-18).

On a drawing set with no CAD layers (Baily) the walls are traced from what the sheet draws, and a wall is
counted only where a printed room area or a chain of printed dimensions proves it (lib.plan_walls_unlayered).
The rest are traced but unproven. This module turns them into a few plain yes / no questions:

  ONE QUESTION PER APARTMENT PER DRAWING. "Do the blue lines cover every wall inside apartment 3M?" The picture
  is cropped to that apartment; every traced wall of it is ONE strong colour (proven or not: a person confirms
  the whole outline); neighbouring apartments are greyed. The typical 5-7 sheet is one drawing, so one answer
  per apartment on it covers floors 5, 6 and 7 and says so.
  ONE QUESTION PER DRAWING FOR THE CORRIDOR, CORE AND OUTER WALLS (every traced wall that is in no apartment).
  Nothing is asked of an apartment whose walls the drawings already prove.
  A piece drawn inside a window opening is a window, never a wall and never asked about
  (lib.plan_walls_unlayered, status "window").

THE ANSWER: yes | no | not_sure, stored with who gave it, their role and when, in its own collection, bound to a
hash of the traced wall geometry the picture showed. When a later read changes those walls the answer is kept but
no longer applies and the question comes back; a submit made against an old picture is refused (409).
  yes       the apartment is CONFIRMED by a person
  no        "a person said walls are missing" - not counted
  not_sure  "not confirmed" - not counted

THE TAKEOFF. A floor's wall LF (by wall type) is shown only when every apartment and the core of that floor is
proven by the drawings or confirmed by a person. Otherwise the floor says how many questions are left and gives NO
partial total. Pure: no database, no network, no PDF.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import OrderedDict, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

COLLECTION = "plan_wall_answers"


def answer_doc_id(project_id: Any, question_id: Any) -> str:
    """THE _id of a place's one answer document (ruling 2026-12-22, P1-8): a function of the project and the place only."""
    return "wallq:" + hashlib.sha1(f"{project_id}|{question_id}".encode()).hexdigest()[:24]


def doc_rev(a: Optional[Dict[str, Any]]) -> int:
    """A place's answer revision: 0 with no answer; an older document written before revisions counts as 1."""
    return 0 if not a else int(a.get("rev") or 1)


def evidence_hash(u: Dict[str, Any]) -> str:
    """What a question's picture showed and which answers stood when it was made: the walls (geometry hash) of it and of
    every place it covers, their answer revisions and the drawing's file. The screen echoes it back; any other is 409."""
    cov = [(c["id"], c["geometry_hash"], int(c.get("rev") or 0)) for c in (u.get("covers") or [])]
    return hashlib.sha1(repr([u["id"], u["geometry_hash"], int(u.get("rev") or 0), cov,
                              str(u.get("file_hash") or "")]).encode()).hexdigest()[:16]

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

APARTMENT, CORE = "apartment", "core"
#: a wall is in the apartment whose printed name is nearest, when one is within this many points
APARTMENT_REACH_PT = 330.0
#: a wall at least this thick is an outer wall (Baily's exterior walls are 11" to 13"; the 10" P1D party walls and the
#: legend's 4"/6"/8" partitions are thinner and belong to the apartments they border)
OUTER_IN = 10.5
#: a short thin piece whose faces look onto no printed room, no common room and no open air is a closet or chase wall
CLOSET_MAX_LF = 12.0
CLOSET_MAX_IN = 6.5

PROVEN, CONFIRMED, MISSING, NOT_CONFIRMED = "proven", "confirmed", "missing", "not_confirmed"
REASON = {MISSING: "a person said walls are missing", NOT_CONFIRMED: "not confirmed"}

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}

BUTTONS = {YES: "Yes, all walls are there", NO: "No, some are missing or wrong", NOT_SURE: "Not sure"}

_ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def _ordinal(n: int) -> str:
    return _ORD.get(n, f"{n}th")


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").title() or "Unknown")


# ── reading the stored rows ─────────────────────────────────────────────────

def _p(r: Dict[str, Any]) -> Dict[str, Any]:
    return r.get("payload") or {}


def is_unlayered_wall(r: Dict[str, Any]) -> bool:
    p = _p(r)
    return p.get("kind") == "wall" and p.get("source") == "unlayered"


def _centre(p: Dict[str, Any]) -> Tuple[float, float]:
    ps = p.get("pieces") or [p.get("rect")]
    ps = [q for q in ps if q]
    return (sum((q[0] + q[2]) / 2 for q in ps) / len(ps), sum((q[1] + q[3]) / 2 for q in ps) / len(ps))


def wall_type_of(r: Dict[str, Any]) -> str:
    """The type a wall is counted under: the tag's type, else the type measured for a wall the drawings could
    not prove (a person confirms the length; the type is the tag's, never guessed), else "no wall type"."""
    p = _p(r)
    return str(p.get("wall_type") or p.get("measured_type") or "type not shown")


def geometry_hash(pieces: Iterable[Dict[str, Any]]) -> str:
    """What a picture showed: the page, and every traced piece's rectangle, direction and thickness, rounded to a tenth
    of a point. Not the proof status (a better proof does not change the walls a person looked at), not row ids."""
    parts = []
    for pc in pieces:
        parts.append((str(pc.get("file_hash") or ""), pc.get("page_number"), pc.get("axis"), round(float(pc.get("thick_in") or 0), 1),
                      tuple(round(float(v), 1) for v in pc["rect"])))
    return hashlib.sha256(repr(sorted(parts)).encode()).hexdigest()[:32]


def _floors_of(names: Sequence[str]) -> List[int]:
    out = []
    for n in names:
        m = re.match(r"^(\d)", n)
        if m and int(m.group(1)) not in out:
            out.append(int(m.group(1)))
    return out


def floors_label(floors: Sequence[int]) -> str:
    fl = list(floors)
    if len(fl) > 1:
        return "floors " + ", ".join(str(f) for f in fl[:-1]) + " and " + str(fl[-1]) + " (typical)"
    return f"floor {fl[0]}" if fl else ""


def drawings(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """One entry per traced drawing (page + track + viewport) of an unlayered set:
    {key, page_id, page_number, file_id, file_hash, sheet_number, sheet_title, track, viewport, floor, apartments, walls}.
    `apartments` are the names printed on it (the oracle row); `walls` its wall rows, windows left out."""
    by: "OrderedDict[tuple, Dict[str, Any]]" = OrderedDict()
    for r in sorted(rows, key=lambda r: (r.get("page_number") or 0, r.get("ordinal") or 0)):
        p = _p(r)
        if p.get("kind") not in ("wall", "oracle_proof"):
            continue
        key = (str(r.get("page_id")), str(p.get("track") or "filed"), str(p.get("viewport") or ""))
        d = by.get(key)
        if d is None:
            d = by[key] = {"key": ":".join(key), "page_id": r.get("page_id"), "page_number": r.get("page_number"),
                           "file_id": r.get("file_id"), "file_hash": r.get("file_hash"),
                           "sheet_number": r.get("sheet_number"), "sheet_title": r.get("sheet_title"),
                           "track": p.get("track") or "filed", "viewport": p.get("viewport"), "floor": p.get("floor"),
                           "apartments": [], "walls": [], "layered": False, "windows": [], "columns": [], "not_walls": [], "window_openings": [],
                           "room_marks": []}
        d["floor"] = d["floor"] or p.get("floor")
        if p.get("kind") == "oracle_proof":
            d["apartments"] = list(p.get("apartments") or [])
            d["rooms"] = list(p.get("room_marks") or []) + list(p.get("shaft_marks") or [])
            d["room_marks"] = list(p.get("room_marks") or [])
            d["columns"] = [list(map(float, c)) for c in p.get("columns") or []]
            d["not_walls"] = list(p.get("not_walls") or [])
            d["window_openings"] = [list(map(float, c)) for c in p.get("window_openings") or []]
            d["pt_per_in"] = p.get("pt_per_in")
        elif p.get("source") == "unlayered":
            if r.get("status") != "window":
                d["walls"].append(r)
            else:                                   # a window's frame: never asked about, but the blue of an outside wall runs through it
                d["windows"] += [list(map(float, q)) for q in (p.get("pieces") or [])]
        else:
            d["layered"] = True
    return [d for d in by.values() if d["walls"] and not d["layered"]]


#: a thin piece is in EVERY apartment whose printed name is within this many times the nearest one's distance (or this
#: many points more): a party wall is a wall of both apartments, and both questions show it
SHARE_RATIO = 1.25
SHARE_MARGIN_PT = 30.0
#: ...and in the apartment of any printed ROOM it stands within this many points of: the printed name of an apartment
#: can be far from the walls of its bathroom (3M's tag is in its living room), and a bathroom's back wall is the
#: bathroom's however far the tag is. A room belongs to the apartment whose name is nearest the room's label.
ROOM_REACH_PT = 75.0
#: only an apartment's own rooms count: not a stair, a corridor, a refuse room or an elevator (their walls are the core's)
APARTMENT_ROOM = re.compile(r"BED\s*ROOM|BATH|LIVING|KITCHEN|DINING|CLOSET|STUDIO|FOYER|ENTRY|HALL\b|PANTRY|LAUNDRY(?!\s*ROOM)|W/?D\b", re.I)


#: a printed room that is NOT part of an apartment: the walls that bound it are the core's (the building's), not an
#: apartment's, unless they also bound one of the apartment's own rooms
COMMON_ROOM = re.compile(r"STAIR|ELEV|SHAFT|CORRIDOR|LOBBY|REFUSE|TRASH|BICYCLE|BIKE|LAUNDRY\s*ROOM|MECH|ELECTRIC|METER|VESTIBULE|VEST\b", re.I)
COMMON_REACH_PT = 110.0
#: a SHAFT-like room (elevator, shaft, refuse room and its chute, a mechanical or electrical room): every wall whose NEAREST
#: printed room is one of these is the core's, even where an apartment shares it - one apartment's answer must never
#: cover the building's shaft. (A corridor or a stair keeps the softer rule above: its walls are often an apartment's own.)
SHAFT_ROOM = re.compile(r"ELEV|SHAFT|REFUSE|TRASH|CHUTE|MECH|ELECTRIC|METER", re.I)
SHAFT_REACH_PT = 90.0
#: a wall the nearest-name rule gives an apartment must also stand this near one of THAT apartment's own printed rooms
#: (when the drawing prints any): an elevator shaft's wall or a mechanical chase 150 pt from every room of the apartment
#: whose name is nearest is the building's
SUPPORT_REACH_PT = 130.0


def _near_rect(px: float, py: float, r: Sequence[float]) -> float:
    return math.hypot(max(r[0] - px, 0.0, px - r[2]), max(r[1] - py, 0.0, py - r[3]))


def _nearest_is_shaft(rect: Sequence[float], rooms: Sequence[Dict[str, Any]]) -> bool:
    """True when the printed room label nearest to `rect` (within SHAFT_REACH_PT) is a shaft-like room."""
    best, kind = None, False
    for r in rooms:
        nm = str(r.get("name") or "")
        try:
            dist = _near_rect(float(r["x"]), float(r["y"]), rect)
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or dist < best:
            best, kind = dist, bool(SHAFT_ROOM.search(nm)) and not APARTMENT_ROOM.search(nm)
    return best is not None and best <= SHAFT_REACH_PT and kind


def pieces_of(w: Dict[str, Any], page_number: Any = None, file_hash: Any = None) -> List[Dict[str, Any]]:
    """The pieces of one stored wall row, each with its own length: the row's lf split over its pieces by their length
    along the wall (a row's lf is the sum of what its pieces draw, plus the small joints between them)."""
    p = _p(w)
    rects = [list(map(float, q)) for q in (p.get("pieces") or ([p["rect"]] if p.get("rect") else []))]
    axis = p.get("axis") or "h"
    ln = [max(0.0, (q[2] - q[0]) if axis == "h" else (q[3] - q[1])) for q in rects]
    tot = sum(ln) or 1.0
    from lib.plan_walls import wall_lf
    lf = wall_lf(p)                                    # THE wall's length: with what it carries from column faces
    rid = str(w.get("_id") or w.get("id") or "")
    quads = p.get("quads") or []                      # a wall drawn off the axes: its four corners (the rect is only its bounding box)
    looks = p.get("looks") or []                      # what each long face looks onto (see plan_walls_unlayered.piece_looks)
    airs = p.get("open_air") or []                    # which long face looks onto open air (a facade): plan_walls_unlayered.piece_open_air
    return [{**({"quad": [list(map(float, c)) for c in quads[i]]} if i < len(quads) else {}),
             **({"looks": looks[i]} if i < len(looks) and not quads else {}),
             **({"open_air": airs[i]} if i < len(airs) and not quads else {}),
             "id": f"{rid}#{i}", "row": rid, "i": i, "rect": q, "lf": lf * ln[i] / tot, "axis": axis,
             "thick_in": float(p.get("thick_in") or 0), "status": w.get("status"), "type": wall_type_of(w),
             "proof_by": p.get("proof_by"), "wall_kind": p.get("wall_kind"), "type_by": p.get("type_by"),
             "type_options": p.get("type_options"),
             "file_hash": file_hash if file_hash is not None else w.get("file_hash"),
             "page_number": page_number if page_number is not None else w.get("page_number")} for i, q in enumerate(rects)]


#: THE PICTURE MUST NOT CONTAIN A FAULT THE APP CAN SEE ITSELF (Roy, 2026-12-21). These pieces are never blue, never asked
#: about, never counted; they are listed on the drawing (`excluded`) with the reason. (Rows written by the reader of
#: 2026-12-21 and later already leave them out; this is the same test on older rows and the last line of defence.)
LABEL_CLEAR_PT = 14.0
FIXTURE_MAX_IN = 36.0
FIXTURE_THICK_IN = 6.5
FIXTURE_TOUCH_PT = 3.0


def excluded_pieces(d: Dict[str, Any]) -> Dict[str, str]:
    """{piece id: reason} for the pieces of drawing `d` that are not walls on the face of the drawing itself:
    a band running through a printed room-area figure (a rail or a fixture under the label); a piece lying on a column's
    body; an UNPROVEN short thin piece touching no wall, window or column (a counter, a fixture, a chase edge)."""
    ppi = float(d.get("pt_per_in") or 1.125)
    marks = [(float(m["x"]), float(m["y"])) for m in d.get("room_marks") or [] if "x" in m and "y" in m]
    cols = [list(c) for c in d.get("columns") or []]
    allp: List[Tuple[str, List[float], Dict[str, Any]]] = []
    for w in d["walls"]:
        for pc in pieces_of(w, d["page_number"], d["file_hash"]):
            allp.append((pc["id"], list(pc["rect"]), pc))
    out: Dict[str, str] = {}
    for pid, r, pc in allp:
        if pc.get("quad"):
            continue
        if any(_near_rect(x, y, r) <= LABEL_CLEAR_PT for x, y in marks) and pc["thick_in"] < OUTER_IN:
            out[pid] = "its band runs through a printed room-area figure: a rail or a fixture under the label, not a wall"
            continue
        area = max((r[2] - r[0]) * (r[3] - r[1]), 1e-6)
        for a_, b_, c_, e_ in cols:
            ix = max(0.0, min(r[2], c_ + 1.0) - max(r[0], a_ - 1.0))
            iy = max(0.0, min(r[3], e_ + 1.0) - max(r[1], b_ - 1.0))
            if ix * iy >= 0.6 * area:
                out[pid] = "a concrete column drawn as a wall: a column is not a wall"
                break
    wins = [list(q) for q in d.get("windows") or []]
    for pid, r, pc in allp:
        # (only a drawing the 2026-12-21 reader wrote says what it measured with, `pt_per_in`: the free-standing test needs the scale)
        if not d.get("pt_per_in") or pid in out or pc.get("quad") or pc["status"] != "unproven":
            continue
        ln = max(r[2] - r[0], r[3] - r[1]) / ppi
        if ln >= FIXTURE_MAX_IN or pc["thick_in"] > FIXTURE_THICK_IN:
            continue

        def touches(q):
            return min(r[2], q[2]) - max(r[0], q[0]) >= -FIXTURE_TOUCH_PT and min(r[3], q[3]) - max(r[1], q[1]) >= -FIXTURE_TOUCH_PT
        if not any(touches(q) for i2, q, _pc in allp if i2 != pid) and not any(touches(q) for q in wins + cols):
            out[pid] = ("a short thin piece that touches no wall, window or column and that nothing proves: a counter, "
                        "a fixture or a chase edge, not a wall")
    return out


def _is_common_label(face: Sequence[Any]) -> bool:
    """True when a long face of a piece looks onto a printed COMMON room (corridor, stair, lobby, shaft...): the face's
    own label, or every candidate when its vote was tied."""
    if not face or len(face) < 3:
        return False
    cands = face[3] if len(face) > 3 and face[3] else [face]
    names = [str(c[0] or "") for c in cands if c]
    return bool(names) and all(COMMON_ROOM.search(n) and not APARTMENT_ROOM.search(n) for n in names)


def units_of(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Split one drawing's wall PIECES into the apartments and the core. Each unit: {kind, name, names, pieces, walls, floors}.
    A piece is in the apartment whose printed name is nearest AND in any other within SHARE_RATIO of that distance (a
    party wall is in both); an outer wall (thick), or a piece no apartment is near, is the core's. The pieces are the same
    dicts in every unit that shows them (`n_units` says how many)."""
    apts = d["apartments"]
    units: Dict[str, Dict[str, Any]] = OrderedDict()
    core = {"kind": CORE, "name": "core", "names": [], "pieces": [], "floors": []}
    for a in apts:
        units[a["name"]] = {"kind": APARTMENT, "name": a["name"], "names": list(a.get("names") or [a["name"]]),
                            "pieces": [], "x": a["x"], "y": a["y"], "floors": _floors_of(a.get("names") or [a["name"]]),
                            "rooms": []}
    rows_by_id: Dict[str, Dict[str, Any]] = {}
    room_owner: List[Tuple[float, float, str]] = []
    common: List[Tuple[float, float]] = [(float(r["x"]), float(r["y"])) for r in (d.get("rooms") or [])
                                         if COMMON_ROOM.search(str(r.get("name") or "")) and not APARTMENT_ROOM.search(str(r.get("name") or ""))]
    shafts = any(SHAFT_ROOM.search(str(r.get("name") or "")) and not APARTMENT_ROOM.search(str(r.get("name") or ""))
                 for r in d.get("rooms") or [])
    for r in d.get("rooms") or []:
        if apts and APARTMENT_ROOM.search(str(r.get("name") or "")):
            rx, ry = float(r["x"]), float(r["y"])
            near = min(apts, key=lambda a: math.hypot(a["x"] - rx, a["y"] - ry))
            if math.hypot(near["x"] - rx, near["y"] - ry) <= APARTMENT_REACH_PT:
                room_owner.append((rx, ry, near["name"]))
                units[near["name"]]["rooms"].append((str(r.get("name") or ""), r.get("value")))
    skip = excluded_pieces(d)
    d["excluded"] = []
    for w in d["walls"]:
        rows_by_id[str(w.get("_id") or w.get("id") or "")] = w
        for pc in pieces_of(w, d["page_number"], d["file_hash"]):
            if pc["id"] in skip:
                d["excluded"].append({"id": pc["id"], "rect": pc["rect"], "why": skip[pc["id"]]})
                continue
            pc["n_units"] = 1
            if apts and pc["thick_in"] < OUTER_IN and pc.get("looks") is not None and "looks" in pc:
                # THE FACE RULE: a piece is in apartment X's question only when a long face looks directly onto a room
                # that is X's. Two apartments' rooms on its two faces: both (a party wall). Faces that look onto nothing
                # labelled, a corridor, a stair, a shaft or a wall: the core's. The nearest name is no longer the test.
                owners: List[str] = []

                def owner_of(lab):
                    return next((n for rx, ry, n in room_owner if abs(rx - lab[1]) < 0.15 and abs(ry - lab[2]) < 0.15), None)
                for face in pc["looks"]:
                    if len(face) >= 3:
                        # a face is [name, x, y] (rows stored before the tie rule have only this), or [name, x, y, [candidates]]
                        # when its top vote was tied between different room names. A tie is harmless when every candidate is
                        # a room of ONE apartment; a candidate that is no apartment's room (a corridor, a stair, a refuse or
                        # bike room: room_owner holds only apartment rooms) or a second apartment's makes the face ambiguous.
                        cands = face[3] if len(face) > 3 and face[3] else [face[:3]]
                        who = {owner_of(c) for c in cands}
                        o = next(iter(who)) if len(who) == 1 else None
                        if o and o not in owners:
                            owners.append(o)
                # A WALL SHARED WITH THE CORRIDOR OR THE CORE IS ASKED IN BOTH PLACES (Roy, 2026-12-21): a person asked about
                # "the corridor" must see blue on every wall that bounds it, the apartments' walls on its other face
                # included. A face that looks onto a printed common room (a corridor, a stair, a lobby, a shaft) puts the
                # wall in the core's question as well as in the apartment's.
                onto_core = any(_is_common_label(f) for f in pc["looks"])
                # A FACE ONTO OPEN AIR IS THE BUILDING'S OUTSIDE: the wall is the outer wall of the core's question too
                # (and stays in the apartment that owns the room behind it).
                facade = any(pc.get("open_air") or [])
                if owners and facade:
                    onto_core = True
                if (not owners and not onto_core and not facade and all(len(f) == 0 for f in pc["looks"])
                        and pc["lf"] <= CLOSET_MAX_LF and pc["thick_in"] <= CLOSET_MAX_IN):
                    # no room the apartments own, no common room, no open air: a closet, a chase, a kitchenette back. It is
                    # the apartment whose room stands nearest (within reach); only a wall with no apartment near is the core's.
                    near_own = sorted((_near_rect(rx, ry, pc["rect"]), n) for rx, ry, n in room_owner)
                    if near_own and near_own[0][0] <= ROOM_REACH_PT:
                        owners = [near_own[0][1]]
                if owners:
                    pc["n_units"] = len(owners) + (1 if onto_core else 0)
                    for n in owners:
                        units[n]["pieces"].append(pc)
                    if onto_core:
                        core["pieces"].append(pc)
                else:
                    core["pieces"].append(pc)
                continue
            if apts and pc["thick_in"] < OUTER_IN:
                cx, cy = (pc["rect"][0] + pc["rect"][2]) / 2, (pc["rect"][1] + pc["rect"][3]) / 2
                ds = sorted((math.hypot(a["x"] - cx, a["y"] - cy), a["name"]) for a in apts)
                if ds[0][0] <= APARTMENT_REACH_PT:
                    lim = min(APARTMENT_REACH_PT, max(ds[0][0] * SHARE_RATIO, ds[0][0] + SHARE_MARGIN_PT))
                    names = [n for dist, n in ds if dist <= lim]
                    if room_owner:
                        names = [n for n in names if any(on == n and _near_rect(rx, ry, pc["rect"]) <= SUPPORT_REACH_PT
                                                        for rx, ry, on in room_owner)]
                    if shafts and _nearest_is_shaft(pc["rect"], d.get("rooms") or []):
                        core["pieces"].append(pc)          # the nearest printed room is a shaft / refuse room: the building's
                        continue
                    own = [n for rx, ry, n in room_owner if _near_rect(rx, ry, pc["rect"]) <= ROOM_REACH_PT]
                    if not own and any(_near_rect(cx_, cy_, pc["rect"]) <= COMMON_REACH_PT for cx_, cy_ in common):
                        core["pieces"].append(pc)          # bounds a stair, a shaft, a corridor and no room of an apartment
                        continue
                    names += [n for n in own if n not in names]
                    if not names:
                        core["pieces"].append(pc)          # no room of the apartment near it: the building's
                        continue
                    pc["n_units"] = len(names)
                    for n in names:
                        units[n]["pieces"].append(pc)
                    continue
            core["pieces"].append(pc)
    out = list(units.values()) + [core]
    for u in out:
        rid = OrderedDict((pc["row"], None) for pc in u["pieces"])
        u["walls"] = [rows_by_id[r] for r in rid if r in rows_by_id]
    return [u for u in out if u["pieces"]]


def _unproven(pc: Dict[str, Any]) -> bool:
    return pc.get("status") == "unproven"


def questions(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Every unit of every traced drawing with its state, and the questions to ask.

    -> {"units": [...], "questions": [...biggest first], "drawings": n}. A unit: {id, kind, name, state,
    walls (row ids), lf, lf_unproven, geometry_hash, drawing, floors, ...}. Only a unit with an unproven wall is
    ASKED (a unit whose walls are all proven already is state `proven` and has no question)."""
    units: List[Dict[str, Any]] = []
    for d in drawings([r for r in rows if _p(r).get("source") == "unlayered" or _p(r).get("kind") == "oracle_proof"]):
        for u in units_of(d):
            ws = u["walls"]
            pcs = u["pieces"]
            lf = sum(pc["lf"] for pc in pcs)
            lf_un = sum(pc["lf"] for pc in pcs if _unproven(pc))
            share = sum(pc["lf"] / pc["n_units"] for pc in pcs)
            uid = f"{d['key']}:{u['kind']}:{u['name']}"
            gh = geometry_hash(pcs)
            if u["kind"] == APARTMENT:
                floors = u["floors"]
                title = f"apartment {u['name']}"
            else:
                floors = _floors_of([n for a in d["apartments"] for n in (a.get("names") or [a["name"]])])
                title = "the corridor, stairs and outer walls"
            rec = {"id": uid, "kind": u["kind"], "name": u["name"], "names": u["names"], "title": title,
                   "drawing": d["key"], "page_id": d["page_id"], "page_number": d["page_number"], "file_id": d["file_id"],
                   "file_hash": d["file_hash"], "sheet": d["sheet_number"], "sheet_title": d["sheet_title"], "track": d["track"],
                   "floor": d["floor"], "floors": floors, "typical": len(floors) > 1,
                   "wall_ids": [str(w.get("_id") or "") for w in ws], "walls": ws, "pieces": pcs, "geometry_hash": gh,
                   "rooms": u.get("rooms") or [], "windows": list(d.get("windows") or []) + list(d.get("window_openings") or []), "columns": d.get("columns") or [],
                   "pt_per_in": d.get("pt_per_in") or 1.125, "excluded": d.get("excluded") or [],
                   "lf": round(lf, 2), "lf_unproven": round(lf_un, 2), "share": round(share, 2),
                   "shared_pieces": sum(1 for pc in pcs if pc["n_units"] > 1), "needs_answer": lf_un > 0}
            rec.update(state_of(rec, answers))
            rec["rev"] = doc_rev(answers.get(uid))
            units.append(rec)
    qs = group_questions(units)
    return {"units": units, "questions": qs, "drawings": len({u["drawing"] for u in units})}


# -- IDENTICAL APARTMENTS ARE ASKED ONCE (Roy, 2026-12-21) ---------------------

#: two apartments are identical when their traced walls match one to one - same direction, every corner of every piece
#: within this many inches after moving one onto the other - and they print the same rooms with the same areas
GROUP_TOL_IN = 2.0


def _rooms_sig(u: Dict[str, Any]) -> Tuple[Tuple[str, Any], ...]:
    return tuple(sorted((str(n or ""), None if v is None else round(float(v), 1)) for n, v in u.get("rooms") or []))


def _geometry_of(u: Dict[str, Any]) -> List[Tuple[str, Tuple[float, ...]]]:
    """The apartment's pieces, moved to its own corner: [(axis, (x0, y0, x1, y1))]."""
    pcs = u["pieces"]
    if not pcs:
        return []
    x0 = min(pc["rect"][0] for pc in pcs)
    y0 = min(pc["rect"][1] for pc in pcs)
    return [(pc["axis"], (pc["rect"][0] - x0, pc["rect"][1] - y0, pc["rect"][2] - x0, pc["rect"][3] - y0)) for pc in pcs]


def same_walls(a: Sequence[Tuple[str, Tuple[float, ...]]], b: Sequence[Tuple[str, Tuple[float, ...]]], tol_pt: float) -> bool:
    """True when `a` and `b` are the same walls: equal in number, and each piece of `a` has its own piece of `b` of the
    same direction with every coordinate within `tol_pt`."""
    if len(a) != len(b) or not a:
        return False
    used = set()
    for ax, r in sorted(a, key=lambda t: t[1]):
        for j, (bx, q) in enumerate(b):
            if j in used or ax != bx:
                continue
            if all(abs(r[i] - q[i]) <= tol_pt for i in range(4)):
                used.add(j)
                break
        else:
            return False
    return True


def _has_valid_answer(u: Dict[str, Any]) -> bool:
    return u["state"] in (CONFIRMED, MISSING) or bool(u.get("answer") and not u["stale"] and u["answer"].get("answer") == NOT_SURE)


def group_questions(units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions to ask. A unit that needs an answer is asked on its own, except that identical apartments (same
    printed rooms, same traced walls within GROUP_TOL_IN) are ONE question: its `covers` lists every place it answers.
    The question is shown on the first apartment that has no answer yet (the first of the group when all have one); every
    covered unit gets `group` = the question's id. Biggest first."""
    need = [u for u in units if u["needs_answer"]]
    for u in need:
        u["covers"] = [{"id": u["id"], "kind": u["kind"], "name": u["name"], "names": u["names"], "floors": u["floors"], "sheet": u["sheet"],
                        "geometry_hash": u["geometry_hash"], "state": u["state"], "rev": u.get("rev", 0)}]
        u["group"] = u["id"]
    groups: List[List[Dict[str, Any]]] = []
    keys: List[Tuple[Any, ...]] = []
    geos: List[Any] = []
    for u in sorted((x for x in need if x["kind"] == APARTMENT), key=lambda x: x["id"]):
        tol = GROUP_TOL_IN * float(u.get("pt_per_in") or 1.125)
        key = (_rooms_sig(u), u["pt_per_in"])
        geo = _geometry_of(u)
        for g, gk, gg in zip(groups, keys, geos):
            # no printed rooms to compare = no evidence the two apartments are the same place: never grouped
            if key[0] and gk == key and same_walls(gg, geo, tol):
                g.append(u)
                break
        else:
            groups.append([u])
            keys.append(key)
            geos.append(geo)
    qs: List[Dict[str, Any]] = [u for u in need if u["kind"] != APARTMENT]
    for g in groups:
        rep_ = next((m for m in g if not _has_valid_answer(m)), g[0])
        rep_["covers"] = [{"id": m["id"], "kind": m["kind"], "name": m["name"], "names": m["names"], "floors": m["floors"], "sheet": m["sheet"],
                           "geometry_hash": m["geometry_hash"], "state": m["state"], "rev": m.get("rev", 0)} for m in g]
        for m in g:
            m["group"] = rep_["id"]
        rep_["tolerance_in"] = GROUP_TOL_IN
        qs.append(rep_)
    # ONE SPOT, ONE QUESTION: a wall in doubt that stands between an apartment and the corridor is in both units. When every
    # piece in doubt of the corridor-and-outer-walls unit is also in doubt in an apartment's question (or the other way round),
    # the one question covers both: one answer is stored for each place, each bound to its own picture.
    def _doubt(u):
        return {pc["id"] for pc in u["pieces"] if _unproven(pc)}
    for c in [x for x in qs if x["kind"] != APARTMENT]:
        mine = _doubt(c)
        host = next((q for q in qs if q is not c and q["kind"] == APARTMENT and q["drawing"] == c["drawing"] and mine and mine <= _doubt(q)), None)
        if host is None:
            host = next((q for q in qs if q is not c and q["kind"] == APARTMENT and q["drawing"] == c["drawing"] and _doubt(q) and _doubt(q) <= mine), None)
            if host is not None:               # the corridor's question holds the apartment's doubt too: it is the host
                qs.remove(host)
                for m in host["covers"]:
                    c["covers"].append(m)
                for g in units:
                    if g.get("group") == host["id"]:
                        g["group"] = c["id"]
                continue
        if host is not None:
            host["covers"].append(c["covers"][0])
            c["group"] = host["id"]
            qs.remove(c)
    return sorted(qs, key=lambda u: (-u["lf_unproven"], u["id"]))


#: what a painted set's walls say they were proven by (plan_walls_ink.PROOF_BY)
PAINT_PROOF = "the architect's wall shading"


def paint_text(u: Dict[str, Any]) -> str:
    """The status line of a place proven by the architect's wall shading, or "" for any other proof. TRUE only when every
    wall piece of the place is proven by the paint and none is in doubt (an unproven piece makes the place a question, and
    this is not asked of it): the shading of the place is accounted for."""
    pcs = [pc for pc in u.get("pieces") or [] if pc.get("status") != "window"]
    if not pcs or any(pc.get("status") == "unproven" or pc.get("proof_by") != PAINT_PROOF for pc in pcs):
        return ""
    where = "this apartment" if u.get("kind") == APARTMENT else "the corridor, stairs and outer walls"
    return f"traced from the architect's wall shading; all wall shading in {where} is accounted for"


def state_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """{state, reason, answer, stale} for one unit. proven: nothing to ask. confirmed: a `yes` bound to the walls shown.
    missing: a `no` bound to them. not_confirmed: no answer, `not sure`, or an answer given about walls that have
    since changed (`stale`)."""
    if not u["needs_answer"]:
        return {"state": PROVEN, "reason": paint_text(u), "answer": None, "stale": False}
    a = answers.get(u["id"])
    if a and a.get("geometry_hash") == u["geometry_hash"]:
        if a.get("answer") == YES:
            return {"state": CONFIRMED, "reason": "", "answer": a, "stale": False}
        if a.get("answer") == NO:
            return {"state": MISSING, "reason": REASON[MISSING], "answer": a, "stale": False}
        return {"state": NOT_CONFIRMED, "reason": REASON[NOT_CONFIRMED], "answer": a, "stale": False}
    return {"state": NOT_CONFIRMED, "reason": ("the drawings were read again and these walls changed since the last answer"
                                                if a else REASON[NOT_CONFIRMED]),
            "answer": a, "stale": bool(a)}


# ── the words a person reads ────────────────────────────────────────────────

def question_words(u: Dict[str, Any]) -> Dict[str, str]:
    if u["kind"] == APARTMENT:
        q = f"Do the blue lines cover every wall inside apartment {u['name']}?"
        where = (f"Apartment {u['name']} on the {u['sheet_title'] or 'plan'}" if not u["typical"] else
                 f"Apartment {u['name']} on the typical plan, floors " + ", ".join(str(f) for f in u["floors"][:-1]) + f" and {u['floors'][-1]}")
        extra = (f" This one drawing is the typical plan for floors {', '.join(str(f) for f in u['floors'])}: "
                 f"your answer covers apartments {', '.join(u['names'])}.") if u["typical"] else ""
        help_ = ("Look at the picture. Every wall inside the apartment should have a blue line on it. Walls of the "
                 "neighbouring apartments are grey: a name beside a grey wall is the apartment that is asked about it, and the "
                 "outside walls are asked in their own question." + extra)
    else:
        q = f"Do the blue lines cover every wall in the corridor, stairs and outer walls of {u['sheet_title'] or 'this floor'}?"
        where = f"The corridor, stairs and outside walls, {u['sheet_title'] or ''}".strip()
        help_ = ("Look at the picture. The corridor, the stair and elevator walls and the outside walls should each have a "
                 "blue line. Walls inside apartments are grey: ignore them.")
    return {"question": q, "where": where, "help": help_}


def provenance(a: Dict[str, Any]) -> str:
    return (f"answered by {a.get('answered_by_name')}, {role_name(a.get('answered_by_role'))}, "
            f"{_when(a.get('answered_at'))}")


def _when(d: Any) -> str:
    try:
        return d.strftime("%b %d, %Y").replace(" 0", " ")
    except Exception:
        return str(d or "")[:10]


def person_question(u: Dict[str, Any], number: int, of: int) -> Dict[str, Any]:
    w = question_words(u)
    cov = u.get("covers") or []
    if len(cov) > 1:
        others = [c for c in cov if c["id"] != u["id"] and c.get("kind", APARTMENT) == APARTMENT]
        core_too = any(c.get("kind") == CORE and c["id"] != u["id"] for c in cov)
        places = "; ".join(f"{c['name']} (" + floors_label(c["floors"] or []) + ")" for c in cov)
        w = {**w, "question": w["question"] + (f" Your answer also covers {len(others)} identical apartment{'s' if len(others) != 1 else ''}." if others else "")
             + (" The wall in doubt is also one of the corridor, stairs and outer walls, so your answer settles that too." if core_too else ""),
             "help": w["help"] + (f" These {len(cov)} apartments print the same rooms and their traced walls match within "
                                  f"{u.get('tolerance_in', GROUP_TOL_IN):g} in: {places}. One answer is stored for each, marked as a group answer.")}
    a = u.get("answer")
    st = u["state"]
    return {"kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
            "name": u["name"], "unit": u["kind"], "title": u["title"], "floors": u["floors"], "typical": u["typical"],
            "covers": [{"id": c["id"], "kind": c.get("kind"), "name": c["name"], "floors": c["floors"], "sheet": c["sheet"], "state": c["state"]} for c in cov],
            "sheet": u["sheet"], "lf": u["lf"], "lf_unproven": u["lf_unproven"], "geometry_hash": u["geometry_hash"],
            "rev": int(u.get("rev") or 0), "evidence_hash": evidence_hash(u),
            **w, "buttons": dict(BUTTONS),
            "finishes": (f"The blue lines add up to {u['lf']:.0f} ft of wall. Yes puts that length in the takeoff"
                         + (" (a wall shared with a neighbouring apartment counts once)." if u.get("shared_pieces") else ".")),
            "answer": (YES if st == CONFIRMED else NO if st == MISSING else
                       NOT_SURE if (a and a.get("answer") == NOT_SURE and not u["stale"]) else None),
            "state": st, "reason": u["reason"], "stale": u["stale"],
            "provenance": provenance(a) if a and not u["stale"] else ""}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any, missing_taps: Optional[Sequence[Tuple[float, float]]] = None) -> Dict[str, Any]:
    """The stored answer. `missing_taps` ((x, y) as fractions of the picture) is what a person who said No tapped as
    "a wall is missing here". It is kept and counted nowhere: no total, no state reads it. Always written (an empty list
    after a later answer without taps) so a new answer replaces the old taps."""
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "geometry_hash": u["geometry_hash"], "unit": u["kind"], "name": u["name"], "floors": u["floors"],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now,
            "missing_taps": [[float(x), float(y)] for x, y in (missing_taps or [])]}


def make_group_answers(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                       role: str, now: Any, missing_taps: Optional[Sequence[Tuple[float, float]]] = None) -> List[Dict[str, Any]]:
    """The stored answers of one question: ONE PER PLACE it covers (`u["covers"]`), each bound to that place's own geometry
    hash. A place answered through a group carries `from_group` (the question's id) and `group_places` (every place the
    answer covered), so it is never mistaken for an answer given about that place's own picture. A question that covers
    only itself gives exactly make_answer's document."""
    cov = u.get("covers") or [{"id": u["id"], "name": u["name"], "floors": u["floors"], "geometry_hash": u["geometry_hash"]}]
    out = []
    for c in cov:
        place = {"id": c["id"], "kind": c.get("kind") or u["kind"], "name": c["name"], "floors": c.get("floors") or u["floors"],
                 "geometry_hash": c["geometry_hash"]}
        doc = make_answer(project_id, company_id, place, answer, user_id=user_id, name=name, role=role, now=now,
                          missing_taps=missing_taps if c["id"] == u["id"] else None)
        if len(cov) > 1:
            doc["from_group"] = u["id"]
            doc["group_places"] = [x["id"] for x in cov]
            doc["group_tolerance_in"] = u.get("tolerance_in", GROUP_TOL_IN)
        out.append(doc)
    return out


# ── the takeoff ─────────────────────────────────────────────────────────────

def floor_name(d_floors: Sequence[int], floor: Any, sheet_title: Any) -> str:
    if len(d_floors) > 1:
        return "floors " + ", ".join(str(f) for f in d_floors[:-1]) + " and " + str(d_floors[-1]) + " (typical plan)"
    m = re.match(r"FLOOR[_ ]?(\d+)", str(floor or ""), re.I)
    if m:
        return f"{_ordinal(int(m.group(1)))} floor"
    return str(sheet_title or "floor").strip().title()


def unique_pieces(units: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every piece of a drawing once, however many questions show it."""
    seen: Dict[str, Dict[str, Any]] = OrderedDict()
    for u in units:
        for pc in u["pieces"]:
            seen.setdefault(pc["id"], pc)
    return list(seen.values())


def counted_pieces(units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The pieces of a drawing that count NOW: one the drawings prove, or one every question that shows it has a person's
    yes for. A piece shown by an apartment that said no (or by one not yet answered) does not count, whatever the other
    apartment said. (The takeoff still prints a floor's total only when every question is settled.)"""
    shown: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for u in units:
        for pc in u["pieces"]:
            shown[pc["id"]].append(u)
    out = []
    for pc in unique_pieces(units):
        if not _unproven(pc) or all(u["state"] in (PROVEN, CONFIRMED) for u in shown[pc["id"]]):
            out.append(pc)
    return out


_KIND_WORDS = {"partition": "partitions", "concrete": "concrete walls", "chase": "chases", "furring": "furring"}


def not_shown_words(kind: str, thick: float, opts: Dict[str, str]) -> str:
    """"4 inch partitions, type P2 or P3" - what a wall whose type the drawing does not show IS, by thickness."""
    tags = sorted(opts)
    what = f"{thick:g} inch {_KIND_WORDS.get(kind, kind)}"
    if len(tags) > 1:
        return f"{what}, type {' or '.join(tags)}"
    if tags:
        return f"{what}, type {tags[0]} (the legend's only {thick:g} inch entry; not shown on the drawing)"
    return f"{what}, type not shown"


def takeoff(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The Walls takeoff of a layerless set, from the stored rows and the people's answers.

    -> {"floors": [{name, floors, state: complete|waiting, lf_by_type, lf_total, left, left_names, units}],
        "apartments": n, "apartments_settled": n, "by_drawings": n, "by_person": n, "questions_left": n}
    A floor's LF is given ONLY when every apartment and the core of the drawing is proven or confirmed; otherwise
    `lf_by_type` is None and `left` says how many questions are open for it. Never a partial total."""
    qd = questions(rows, answers)
    by_draw: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
    for u in qd["units"]:
        by_draw.setdefault(u["drawing"], []).append(u)
    floors = []
    for key, us in by_draw.items():
        all_floors = sorted({f for u in us for f in u["floors"]})
        head = us[0]
        left = [u for u in us if u["state"] not in (PROVEN, CONFIRMED)]
        by_type: Dict[str, float] = defaultdict(float)
        how: Dict[str, float] = defaultdict(float)
        not_shown: Dict[Tuple[str, float], Dict[str, Any]] = {}
        if not left:
            for pc in unique_pieces(us):                 # a party wall is two questions' picture and ONE wall of the floor
                by_type[pc["type"]] += pc["lf"]
                if pc.get("type_by") and pc["type"] != "type not shown":
                    how[pc["type_by"]] += pc["lf"]
                if pc["type"] == "type not shown" and pc.get("type_options") is not None:
                    ns = not_shown.setdefault((str(pc.get("wall_kind") or "partition"), round(pc["thick_in"] * 2) / 2.0), {"lf": 0.0, "opts": {}})
                    ns["lf"] += pc["lf"]
                    for o_ in pc["type_options"]:
                        ns["opts"].setdefault(o_["tag"], o_.get("says") or "")
        floors.append({"name": floor_name(all_floors if any(u["typical"] for u in us) else [], head["floor"], head["sheet_title"]),
                       "sheet": head["sheet"], "sheet_title": head["sheet_title"], "floors": all_floors,
                       "typical": any(u["typical"] for u in us), "state": "complete" if not left else "waiting",
                       "lf_by_type": ({k: round(v, 2) for k, v in sorted(by_type.items())} if not left else None),
                       # FURRING IS PAINTED ON A CONCRETE WALL: the same stretch of the same wall, its own work. It is never added to
                       # the length of wall (the concrete under it is already in it).
                       "lf_total": round(sum(v for k, v in by_type.items() if k != "furring"), 2) if not left else None,
                       "lf_furring": round(by_type.get("furring", 0.0), 2) if not left else None,
                       "lf_how_typed": {k: round(v, 2) for k, v in sorted(how.items())},
                       "lf_not_shown": [{"kind": k[0], "thickness_in": k[1], "lf": round(v["lf"], 2), "legend": dict(sorted(v["opts"].items())),
                                         "text": not_shown_words(k[0], k[1], v["opts"])} for k, v in sorted(not_shown.items())],
                       "left": len(left), "units": len(us), "drawing": key,
                       "left_reasons": sorted({u["reason"] or REASON[NOT_CONFIRMED] for u in left})})
    apts = [u for u in qd["units"] if u["kind"] == APARTMENT]
    ok = [u for u in apts if u["state"] in (PROVEN, CONFIRMED)]
    return {"floors": floors, "apartments": len(apts), "apartments_settled": len(ok),
            "by_drawings": sum(1 for u in apts if u["state"] == PROVEN),
            "by_person": sum(1 for u in apts if u["state"] == CONFIRMED),
            "questions_left": sum(1 for u in qd["units"] if u["state"] not in (PROVEN, CONFIRMED)),
            "core_left": sum(1 for u in qd["units"] if u["kind"] == CORE and u["state"] not in (PROVEN, CONFIRMED))}


def headline(t: Dict[str, Any]) -> str:
    """"Walls: 12 of 64 apartments confirmed (0 by the drawings, 12 by a person); 58 questions left." in plain words."""
    if not t["apartments"]:
        return ""
    s = (f"Walls: {t['apartments_settled']} of {t['apartments']} apartments confirmed "
         f"({t['by_drawings']} proven by the drawings, {t['by_person']} confirmed by a person)")
    left = t["questions_left"]
    return s + (f"; {left} question{'s' if left != 1 else ''} left, so a floor's wall length is shown only when all of its "
                "questions are done" if left else "; every floor's wall length is shown")


def takeoff_text(t: Dict[str, Any], deck: Optional[Dict[str, Any]] = None) -> List[str]:
    """The Walls lines of the takeoff, in plain words. Wall LF by floor and by wall type, only for a complete floor.
    `deck`: {"questions", "answers", "types"} (lib.plan_deck_height) - with a picked height the floor also gets the
    full-height wall SF, using the existing per-floor deck-height answer."""
    out = [headline(t)] if headline(t) else []
    for f in t["floors"]:
        nm = f["name"][:1].upper() + f["name"][1:]
        if f["state"] != "complete":
            n = f["left"]
            out.append(f"{nm}: no wall length yet. {n} of {f['units']} question{'s' if f['units'] != 1 else ''} still to answer "
                       f"({'; '.join(f['left_reasons'])}).")
            continue
        parts = ", ".join(f"{k} {v:,.1f} LF" for k, v in f["lf_by_type"].items())
        each = " on each of these floors" if f["typical"] else ""
        out.append(f"{nm}: {f['lf_total']:,.1f} LF of wall in all{each} ({parts}).")
        if f.get("lf_furring"):
            out[-1] = out[-1][:-2] + "; the furring is NOT in the wall length)."
        if f.get("lf_furring"):
            out.append(f"  Furring painted on concrete walls: {f['lf_furring']:,.1f} LF, its own work: the same stretch as the concrete "
                       "under it, so it is not added to the wall length.")
        if f.get("lf_how_typed") and any(k != "tag" for k in f["lf_how_typed"]):
            from lib.plan_walls import TYPE_BY_WORDS
            out.append(f"  How the types were got: " + "; ".join(
                f"{v:,.1f} LF {TYPE_BY_WORDS.get(k, k)}" for k, v in sorted(f["lf_how_typed"].items(), key=lambda kv: (kv[0] != "tag", kv[0]))) + ".")
        for ns in f.get("lf_not_shown") or []:
            leg = "; ".join(f"{t} {s_}".strip() for t, s_ in ns["legend"].items())
            out.append(f"  Type not shown on the drawing: {ns['text']}: {ns['lf']:,.1f} LF" + (f" (legend: {leg})" if leg else "") + ".")
        if deck:
            from lib import plan_deck_height as dh
            lines = []
            for ty, lf in f["lf_by_type"].items():
                for fl in (f["floors"] or [None]):
                    wl = [{"item": f"Wall type {ty}", "wall_type": ty, "level": _level_title(fl, f), "track": "filed",
                           "sheet": f["sheet"], "gross_lf": lf, "net_lf": lf}]
                    lines += dh.wall_square_feet(wl, deck.get("questions") or [], deck.get("answers") or {},
                                                 deck.get("types") or [])
            for g in lines:
                if g.get("qty") is not None:
                    out.append(f"  {nm} {g['item']}: {g['basis']}: {g['arithmetic']}; {g['provenance']}; "
                               "wall length counted without taking out door and window openings")
    return out


def _level_title(floor: Optional[int], f: Dict[str, Any]) -> str:
    return f"{_ordinal(floor).upper()} FLOOR PLAN" if floor else str(f.get("sheet_title") or "")


# ── the picture ─────────────────────────────────────────────────────────────

BLUE = (0, 84, 255)
GREY = (130, 130, 130)
FADE = 0.66


def _font(px: int):
    from PIL import ImageFont
    for name in ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=px)
    except Exception:
        return ImageFont.load_default()


#: gaps this short between two pieces of ONE wall are the drawing's own breaks (a label, a dimension tick), not an opening:
#: the blue is drawn through them. A door is never narrower than this (24 in = 27 pt)
BRIDGE_PT = 22.0


#: an outside wall's blue runs straight through a window or a column in it (a wall is measured along its face; the
#: openings are taken out later, in square feet): the gap between two pieces of one wall line is bridged when windows and
#: columns drawn there cover it, up to this long
THROUGH_MAX_PT = 150.0


def _largest_hole(ax: str, g0: float, g1: float, lo: float, hi: float, fills: Sequence[Sequence[float]]) -> Optional[float]:
    """The longest stretch of the gap [g0, g1] (along `ax`) that no fill rectangle covers, the fills being those whose band
    overlaps the wall's band [lo, hi]; None when none of them stands in the gap at all."""
    cov: List[Tuple[float, float]] = []
    for f in fills:
        a0, a1, c0, c1 = (f[0], f[2], f[1], f[3]) if ax == "h" else (f[1], f[3], f[0], f[2])
        if min(c1, hi) - max(c0, lo) <= 0:
            continue
        x, y = max(a0, g0), min(a1, g1)
        if y > x:
            cov.append((x, y))
    if not cov:
        return None
    cov.sort()
    at, hole = g0, 0.0
    for x, y in cov:
        hole = max(hole, x - at)
        at = max(at, y)
    return max(hole, g1 - at)


def _through(rects: List[List[float]], fills: Sequence[Sequence[float]]) -> Tuple[List[List[float]], List[List[float]]]:
    """(joined rectangles, the gaps that were crossed): collinear rectangles of one wall line - same direction, bands
    overlapping by half the thinner - joined where `fills` (window frames, columns) cover the gap between them."""
    if not fills or len(rects) < 2:
        return rects, []
    crossed: List[List[float]] = []
    for ax in ("h", "v"):
        sel = [r for r in rects if ((r[2] - r[0]) >= (r[3] - r[1])) == (ax == "h")]
        rest = [r for r in rects if r not in sel]
        cc = (lambda r: (r[1] + r[3]) / 2) if ax == "h" else (lambda r: (r[0] + r[2]) / 2)
        sel.sort(key=cc)
        lines: List[List[List[float]]] = []                # rectangles on one line (centres within 3 pt), then by start
        for r in sel:
            if lines and abs(cc(r) - cc(lines[-1][-1])) <= 3.0:
                lines[-1].append(r)
            else:
                lines.append([r])
        sel = [r for ln in lines for r in sorted(ln, key=lambda r: r[0] if ax == "h" else r[1])]
        out: List[List[float]] = []
        for r in sel:
            if out:
                cur = out[-1]
                lo, hi = (cur[1], cur[3]) if ax == "h" else (cur[0], cur[2])
                rlo, rhi = (r[1], r[3]) if ax == "h" else (r[0], r[2])
                ov = min(hi, rhi) - max(lo, rlo)
                g0, g1 = (cur[2], r[0]) if ax == "h" else (cur[3], r[1])
                if ov >= 0.5 * min(hi - lo, rhi - rlo) and 0 < g1 - g0 <= THROUGH_MAX_PT:
                    holes = _largest_hole(ax, g0, g1, lo, hi, fills)
                    if holes is not None and holes <= BRIDGE_PT:
                        crossed.append([cur[2], cur[1], r[0], cur[3]] if ax == "h" else [cur[0], cur[3], cur[2], r[1]])
                        out[-1] = [min(cur[0], r[0]), min(cur[1], r[1]), max(cur[2], r[2]), max(cur[3], r[3])]
                        continue
            out.append(list(r))
        rects = rest + out
    return rects, crossed


def runs(pieces: Sequence[Dict[str, Any]], fills: Sequence[Sequence[float]] = ()) -> List[List[float]]:
    """The rectangles to draw for `pieces`: each piece, plus the short gap between two pieces of the same wall, plus
    (given `fills`: window frames and columns) the gap a window or a column explains."""
    return runs_and_crossings(pieces, fills)[0]


def runs_and_crossings(pieces: Sequence[Dict[str, Any]], fills: Sequence[Sequence[float]] = ()):
    """(the rectangles, the gaps crossed through windows and columns): see runs."""
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for pc in pieces:
        if not pc.get("quad"):                         # a skewed wall is drawn as its own polygon (see quads_of)
            by[pc["row"]].append(pc)
    out: List[List[float]] = []
    for pcs in by.values():
        pcs = sorted(pcs, key=lambda q: q["rect"][0] if q["axis"] == "h" else q["rect"][1])
        cur = list(pcs[0]["rect"])
        for pc in pcs[1:]:
            r = pc["rect"]
            gap = (r[0] - cur[2]) if pc["axis"] == "h" else (r[1] - cur[3])
            if gap <= BRIDGE_PT:
                cur = [min(cur[0], r[0]), min(cur[1], r[1]), max(cur[2], r[2]), max(cur[3], r[3])]
            else:
                out.append(cur)
                cur = list(r)
        out.append(cur)
    return _through(out, fills)


def quads_of(pieces: Sequence[Dict[str, Any]]) -> List[List[List[float]]]:
    return [pc["quad"] for pc in pieces if pc.get("quad")]


def crop_clip(rects: Sequence[Sequence[float]], width: float, height: float) -> Tuple[float, float, float, float]:
    """The part of the page a question's picture shows: its blue runs and a margin, never smaller than 260 pt."""
    pad = 60.0
    x0 = min(q[0] for q in rects) - pad
    y0 = min(q[1] for q in rects) - pad
    x1 = max(q[2] for q in rects) + pad
    y1 = max(q[3] for q in rects) + pad
    if x1 - x0 < 260:
        c = (x0 + x1) / 2
        x0, x1 = c - 130, c + 130
    if y1 - y0 < 260:
        c = (y0 + y1) / 2
        y0, y1 = c - 130, c + 130
    return (max(0.0, x0), max(0.0, y0), min(width, x1), min(height, y1))


def render_crop(page: Any, unit: Dict[str, Any], others: Sequence[Dict[str, Any]], *, width_px: int = 1100,
                info: Optional[Dict[str, Any]] = None):
    """The picture of one question: a PNG of the part of the drawing round the unit's walls, FADED; EVERY piece whose
    length the question's Yes puts in the takeoff (proven or not) in ONE strong blue, as continuous runs (a gap only where
    the drawing leaves one wider than a label); every other wall grey; the unit's name large in the corner; and a grey note
    when the walls of the outside / of the apartments are asked elsewhere. -> (png bytes, width, height)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    mine = list(unit["pieces"])
    mine_ids = {pc["id"] for pc in mine}
    seen: Dict[str, Dict[str, Any]] = {}
    owner: Dict[str, List[str]] = defaultdict(list)       # which apartments ask about a grey piece
    for o in others:
        for pc in o["pieces"]:
            if pc["id"] not in mine_ids:
                seen.setdefault(pc["id"], pc)
                if o["kind"] == APARTMENT:
                    owner[pc["id"]].append(o["name"])
    theirs = list(seen.values())
    fills = list(unit.get("windows") or []) + list(unit.get("columns") or [])
    mine_r = runs(mine, fills) + [list(pc["rect"]) for pc in mine if pc.get("quad")]
    clip = crop_clip(mine_r, float(page.width), float(page.height))
    dpi = max(36, int(72 * width_px / max(1.0, clip[2] - clip[0])))
    img = page.render(clip, dpi).convert("RGB")
    img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), FADE)
    k = img.width / (clip[2] - clip[0])
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)

    def box(q, grow):
        return ((q[0] - clip[0]) * k - grow, (q[1] - clip[1]) * k - grow, (q[2] - clip[0]) * k + grow, (q[3] - clip[1]) * k + grow)

    def inside(q):
        return q[2] >= clip[0] and q[0] <= clip[2] and q[3] >= clip[1] and q[1] <= clip[3]
    outer_near = False
    def poly(c):
        return [((x - clip[0]) * k, (y - clip[1]) * k) for x, y in c]
    for pc in theirs:
        if inside(pc["rect"]):
            if pc.get("quad"):
                d.polygon(poly(pc["quad"]), fill=GREY + (150,))
            else:
                d.rectangle(box(pc["rect"], 1.0), fill=GREY + (150,))
            if not owner.get(pc["id"]):
                outer_near = True
    for q in mine_r:
        if not any(pc.get("quad") and list(pc["rect"]) == list(q) for pc in mine):
            d.rectangle(box(q, 2.0), fill=BLUE + (255,))
    for c in quads_of(mine):
        d.polygon(poly(c), fill=BLUE + (255,), outline=BLUE + (255,), width=3)
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    dr = ImageDraw.Draw(img)
    # a grey wall says WHERE it is asked: the name of the apartment whose question shows it in blue
    tag_font = _font(max(16, img.width // 55))
    by_row: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for pc in theirs:
        by_row[pc["row"]].append(pc)
    placed: List[Tuple[float, float]] = []
    for pcs in by_row.values():
        who = owner.get(pcs[0]["id"])
        if not who or unit["kind"] != APARTMENT:          # the core's picture is the whole floor: the note says it, no names
            continue
        for q in runs(pcs):
            if not inside(q) or max(q[2] - q[0], q[3] - q[1]) < 36:
                continue
            bx = box(q, 0)
            cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
            if any(abs(cx - px) < 60 and abs(cy - py) < 26 for px, py in placed):
                continue
            placed.append((cx, cy))
            t = who[0]
            tb = dr.textbbox((0, 0), t, font=tag_font)
            dr.rectangle((cx - 2, cy - 2, cx + tb[2] + 6, cy + tb[3] + 6), fill=(255, 255, 255))
            dr.text((cx + 1, cy), t, font=tag_font, fill=(95, 95, 95))
    label = (f"APT {unit['name']}" if unit["kind"] == APARTMENT else "CORRIDOR, STAIRS, OUTER WALLS")
    cov = unit.get("covers") or []
    if len(cov) > 1:
        label = f"APT {unit['name']}  (same as " + ", ".join(c["name"] for c in cov if c["id"] != unit["id"]) + ")"
    elif unit.get("typical") and unit["kind"] == APARTMENT:
        label += "  (floors " + ", ".join(str(f) for f in unit["floors"]) + ")"
    # THE NAME AND THE NOTE LIVE IN STRIPS ABOVE AND BELOW THE DRAWING, never on it (Roy, 2026-12-21: the name covered the
    # top of the building, so nobody could honestly say yes)
    W = img.width
    size = max(34, W // 14)
    fnt = _font(size)
    dr0 = ImageDraw.Draw(img)
    tw = dr0.textbbox((0, 0), label, font=fnt)
    while tw[2] + 28 > W and size > 18:                  # the name is large, but always whole
        size -= 3
        fnt = _font(size)
        tw = dr0.textbbox((0, 0), label, font=fnt)
    top_h = tw[3] + 28
    lines: List[str] = []
    note = note_for(unit, outer_near)
    nf = _font(max(20, W // 36))
    if note:
        cur = ""
        for word in note.split():                          # wrapped to the picture's width: never cut off
            t = (cur + " " + word).strip()
            if dr0.textbbox((0, 0), t, font=nf)[2] + 24 > W and cur:
                lines.append(cur)
                cur = word
            else:
                cur = t
        lines.append(cur)
    lh = dr0.textbbox((0, 0), "Ag", font=nf)[3] + 6
    bottom_h = lh * len(lines) + 20 if lines else 0
    if info is not None:                                   # where the page sits in the picture (a caller that draws on it)
        info.update(clip=list(clip), top=top_h, scale=k, width=W, drawing_height=img.height)
    canvas = Image.new("RGB", (W, top_h + img.height + bottom_h), (255, 255, 255))
    canvas.paste(img, (0, top_h))
    dr = ImageDraw.Draw(canvas)
    dr.text((14, 10), label, font=fnt, fill=BLUE)
    for i_, ln in enumerate(lines):
        dr.text((12, top_h + img.height + 10 + i_ * lh), ln, font=nf, fill=(90, 90, 90))
    img = canvas
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), img.width, img.height


def note_for(unit: Dict[str, Any], outer_near: bool) -> str:
    """The grey line on the picture that says where the walls that are not blue are asked."""
    if unit["kind"] == APARTMENT:
        return ("Grey walls: a name beside one is the apartment that is asked about it; outside walls are asked separately"
                if outer_near else "Grey walls: a name beside one is the apartment that is asked about it")
    return ("Blue = every wall of the corridor, stairs, elevators and the outside, including the ones apartments share. "
            "Outside walls are blue straight through windows and columns: a wall is measured along its face and the "
            "openings are taken out later. A facade drawn at an angle is the exception: it is shown piece by piece, "
            "with a gap at each window. Grey = inside an apartment, asked on its own.")
