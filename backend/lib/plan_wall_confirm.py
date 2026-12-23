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

from lib.plan_dates import local_day

COLLECTION = "plan_wall_answers"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

APARTMENT, CORE = "apartment", "core"
#: a wall is in the apartment whose printed name is nearest, when one is within this many points
APARTMENT_REACH_PT = 330.0
#: a wall at least this thick is an outer wall (Baily's exterior walls are 11" to 13"; the 10" P1D party walls and the
#: legend's 4"/6"/8" partitions are thinner and belong to the apartments they border)
OUTER_IN = 10.5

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
    return str(p.get("wall_type") or p.get("measured_type") or "no wall type")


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
                           "apartments": [], "walls": [], "layered": False}
        d["floor"] = d["floor"] or p.get("floor")
        if p.get("kind") == "oracle_proof":
            d["apartments"] = list(p.get("apartments") or [])
            d["rooms"] = list(p.get("room_marks") or []) + list(p.get("shaft_marks") or [])
        elif p.get("source") == "unlayered":
            if r.get("status") != "window":
                d["walls"].append(r)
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
    lf = float(p.get("lf") or 0)
    rid = str(w.get("_id") or w.get("id") or "")
    quads = p.get("quads") or []                      # a wall drawn off the axes: its four corners (the rect is only its bounding box)
    looks = p.get("looks") or []                      # what each long face looks onto (see plan_walls_unlayered.piece_looks)
    return [{**({"quad": [list(map(float, c)) for c in quads[i]]} if i < len(quads) else {}),
             **({"looks": looks[i]} if i < len(looks) and not quads else {}),
             "id": f"{rid}#{i}", "row": rid, "i": i, "rect": q, "lf": lf * ln[i] / tot, "axis": axis,
             "thick_in": float(p.get("thick_in") or 0), "status": w.get("status"), "type": wall_type_of(w),
             "file_hash": file_hash if file_hash is not None else w.get("file_hash"),
             "page_number": page_number if page_number is not None else w.get("page_number")} for i, q in enumerate(rects)]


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
                            "pieces": [], "x": a["x"], "y": a["y"], "floors": _floors_of(a.get("names") or [a["name"]])}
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
    for w in d["walls"]:
        rows_by_id[str(w.get("_id") or w.get("id") or "")] = w
        for pc in pieces_of(w, d["page_number"], d["file_hash"]):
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
                if owners:
                    pc["n_units"] = len(owners)
                    for n in owners:
                        units[n]["pieces"].append(pc)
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
                   "lf": round(lf, 2), "lf_unproven": round(lf_un, 2), "share": round(share, 2),
                   "shared_pieces": sum(1 for pc in pcs if pc["n_units"] > 1), "needs_answer": lf_un > 0}
            rec.update(state_of(rec, answers))
            units.append(rec)
    qs = sorted((u for u in units if u["needs_answer"]), key=lambda u: (-u["lf_unproven"], u["id"]))
    return {"units": units, "questions": qs, "drawings": len({u["drawing"] for u in units})}


def state_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """{state, reason, answer, stale} for one unit. proven: nothing to ask. confirmed: a `yes` bound to the walls shown.
    missing: a `no` bound to them. not_confirmed: no answer, `not sure`, or an answer given about walls that have
    since changed (`stale`)."""
    if not u["needs_answer"]:
        return {"state": PROVEN, "reason": "", "answer": None, "stale": False}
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
    day = local_day(d)
    return day.strftime("%b %d, %Y").replace(" 0", " ") if day else str(d or "")[:10]


def person_question(u: Dict[str, Any], number: int, of: int) -> Dict[str, Any]:
    w = question_words(u)
    a = u.get("answer")
    st = u["state"]
    return {"kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
            "name": u["name"], "unit": u["kind"], "title": u["title"], "floors": u["floors"], "typical": u["typical"],
            "sheet": u["sheet"], "lf": u["lf"], "lf_unproven": u["lf_unproven"], "geometry_hash": u["geometry_hash"],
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
        if not left:
            for pc in unique_pieces(us):                 # a party wall is two questions' picture and ONE wall of the floor
                by_type[pc["type"]] += pc["lf"]
        floors.append({"name": floor_name(all_floors if any(u["typical"] for u in us) else [], head["floor"], head["sheet_title"]),
                       "sheet": head["sheet"], "sheet_title": head["sheet_title"], "floors": all_floors,
                       "typical": any(u["typical"] for u in us), "state": "complete" if not left else "waiting",
                       "lf_by_type": ({k: round(v, 2) for k, v in sorted(by_type.items())} if not left else None),
                       "lf_total": round(sum(by_type.values()), 2) if not left else None,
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
        if deck and deck.get("no_slab"):
            from lib import plan_deck_height as dh
            said = []
            for fl in (f["floors"] or [None]):
                for x in deck.get("types") or []:
                    for ty in x.get("tags") or []:
                        why = (f.get("lf_by_type") is None or ty in f["lf_by_type"]) and dh.no_slab_reason(deck, _level_title(fl, f), ty)
                        if why and why not in said:
                            said.append(why)
            out += [f"{nm} wall square feet: not given. {w.replace('Square feet not given: the', 'The')}" for w in said]
        if f["state"] != "complete":
            n = f["left"]
            out.append(f"{nm}: no wall length yet. {n} of {f['units']} question{'s' if f['units'] != 1 else ''} still to answer "
                       f"({'; '.join(f['left_reasons'])}).")
            continue
        parts = ", ".join(f"{k} {v:,.1f} LF" for k, v in f["lf_by_type"].items())
        each = " on each of these floors" if f["typical"] else ""
        out.append(f"{nm}: {f['lf_total']:,.1f} LF of wall in all{each} ({parts}).")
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


def runs(pieces: Sequence[Dict[str, Any]]) -> List[List[float]]:
    """The rectangles to draw for `pieces`: each piece, plus the short gap between two pieces of the same wall."""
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
    return out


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


def render_crop(page: Any, unit: Dict[str, Any], others: Sequence[Dict[str, Any]], *, width_px: int = 1100):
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
    mine_r = runs(mine) + [list(pc["rect"]) for pc in mine if pc.get("quad")]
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
    if unit.get("typical") and unit["kind"] == APARTMENT:
        label += "  (floors " + ", ".join(str(f) for f in unit["floors"]) + ")"
    size = max(34, img.width // 14)
    fnt = _font(size)
    tw = dr.textbbox((0, 0), label, font=fnt)
    while tw[2] + 28 > img.width and size > 18:          # the name is large, but always whole
        size -= 3
        fnt = _font(size)
        tw = dr.textbbox((0, 0), label, font=fnt)
    dr.rectangle((0, 0, tw[2] + 28, tw[3] + 24), fill=(255, 255, 255))
    dr.text((14, 8), label, font=fnt, fill=BLUE)
    note = note_for(unit, outer_near)
    if note:
        nf = _font(max(20, img.width // 36))
        lines, cur = [], ""
        for word in note.split():                      # wrapped to the picture's width: never cut off
            t = (cur + " " + word).strip()
            if dr.textbbox((0, 0), t, font=nf)[2] + 24 > img.width and cur:
                lines.append(cur)
                cur = word
            else:
                cur = t
        lines.append(cur)
        lh = dr.textbbox((0, 0), "Ag", font=nf)[3] + 6
        top = img.height - lh * len(lines) - 16
        dr.rectangle((0, top - 6, img.width, img.height), fill=(255, 255, 255))
        for i, ln in enumerate(lines):
            dr.text((12, top + i * lh), ln, font=nf, fill=(90, 90, 90))
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), img.width, img.height


def note_for(unit: Dict[str, Any], outer_near: bool) -> str:
    """The grey line on the picture that says where the walls that are not blue are asked."""
    if unit["kind"] == APARTMENT:
        return ("Grey walls: a name beside one is the apartment that is asked about it; outside walls are asked separately"
                if outer_near else "Grey walls: a name beside one is the apartment that is asked about it")
    return "Grey walls are inside apartments: each apartment is asked on its own"
