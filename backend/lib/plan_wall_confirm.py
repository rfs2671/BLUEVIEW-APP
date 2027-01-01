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
hash of everything that changes the number the picture stood for: each piece's place, length (with what it carries
from column faces), type, thickness and scale. When a later read changes any of them the answer is kept but no longer
applies, the question comes back and shows it; a submit made against an old picture is refused (409). Every earlier
answer of a place is kept in its document's `history`.

ONE CARD FOR THE CORRIDOR, STAIRS AND OUTER WALLS OF A SET (2026-12-31): every plan of it is a picture in the card, one yes is
stored for each of them, and a no is about the plan it was marked on. A floor whose walls change afterwards is asked again.

A YES COVERS EXACTLY WHAT THE PICTURE DRAWS BLUE (panels(): one panel per place the question covers). A "no" is
never overwritten by an answer given on another place's picture. Identical apartments whose answers differ are a
DISPUTE: both are named, both pictured, neither counted until somebody answers the question that shows both.

ONE RESULT. takeoff(rows, answers) is the only place a layerless floor's wall length is decided; the takeoff
screen, the summary, the export (xlsx and PDF), the questions screen and the 3D model all read it (takeoff_rows()
is the stored rows as that result says to read them).
  yes       the apartment is CONFIRMED by a person
  no        what the drawings do not prove is not counted. A NO WAS SAID OF THE PICTURE SHOWN THEN (2026-12-31): a wall the
            drawings prove counts all the same, the floor stays "at least", and the places marked with the no are held
            against the walls read since (mark_places)
  not_sure  "not confirmed" - not counted

THE TAKEOFF. A floor's wall LF (by wall type) is shown only when every apartment and the core of that floor is
proven by the drawings or confirmed by a person. Otherwise the floor says how many questions are left and gives NO
partial total - or, when every wall read on it counts and only a person's no is open, "at least" its length. Pure: no database, no network, no PDF.
"""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections import OrderedDict, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_dates import local_day
from lib.plan_words import entry_words
from lib.question_links import link_id
from lib import plan_wall_evidence as ev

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
    cov = [(c["id"], c["geometry_hash"], int(c.get("rev") or 0), c.get("state"), c.get("proof"))
           for c in (u.get("covers") or [])]
    return hashlib.sha1(repr([u["id"], u["geometry_hash"], int(u.get("rev") or 0), cov, u.get("proof"),
                              str(u.get("file_hash") or "")]).encode()).hexdigest()[:16]

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

APARTMENT, CORE = "apartment", "core"
#: the question "which floors is this plan for", asked when the drawing's title and the floors the pass stamped on its
#: rows disagree. Neither is ever picked by the program.
FLOORS = "floors"
#: the question "these N inch walls have no tag, what type are they": one per thickness per drawing set
WALL_TYPE = "wall_type"
MAX_TYPE_QUESTIONS = 8
#: A SET IS ASKED EIGHT WALL QUESTIONS AT MOST, of every kind together (ruled 2026-12-25): those about its layers and its legend
#: (lib.plan_layer_questions, its own MAX_PER_SET) and those of this module, the ones that decide the most feet first
MAX_WALL_QUESTIONS = 8
WALLS_NOT_ASKED = f"not proven, and not asked: a set is asked {MAX_WALL_QUESTIONS} wall questions at most"
#: what a wall is MADE of, said once by the wall result and read by everything (ruling 2026-12-23). A wall filled as
#: concrete on the drawing is the concrete trade's; a tag and a fill that disagree leave it in neither trade's total
FRAMED, CONCRETE, CONFLICT = "framed", "concrete", "conflict"
#: block (masonry) walls, where the legend's words say so: their own material, whatever their swatch is filled with
BLOCK = "block"
TYPE_NOT_SHOWN = "type not shown"


def material_of(p: Dict[str, Any]) -> Tuple[str, str, str]:
    """(material, wall type, note) of a stored wall row's payload.

    `wall_kind` is the drawing's own fill. `legend_fill` is the fill of the type's swatch in the legend ("concrete":
    speckled; "framed": not; None: no swatch of it was read, and the drawing's fill stands). A tag that the legend
    gives as concrete at another thickness is that type, at the drawn thickness."""
    typ = str(p.get("wall_type") or p.get("measured_type") or TYPE_NOT_SHOWN)
    fill = p.get("legend_fill")
    if p.get("legend_block"):
        return BLOCK, typ, ""
    if p.get("wall_kind") != CONCRETE:
        if fill == CONCRETE and typ not in ("furring", TYPE_NOT_SHOWN):
            return CONFLICT, typ, f"{typ}: the legend draws it concrete and this wall is not. Ask the architect"
        return FRAMED, typ, ""
    tc = p.get("tag_conflict")
    if tc:
        tag = str(tc.get("tag"))
        if tc.get("legend_kind") == CONCRETE:
            said = "/".join(f"{x:g}" for x in tc.get("legend_in") or []) or "another size"
            return CONCRETE, tag, (f"{tag}: Legend says {said} in, drawn {thickness_group(tc.get('measured_in'))} in. "
                                   "Ask the architect")
        return CONFLICT, tag, f"{tag}: the legend draws it framed and this wall is drawn as concrete. Ask the architect"
    if typ != TYPE_NOT_SHOWN and fill == FRAMED:
        return CONFLICT, typ, f"{typ}: the legend draws it framed and this wall is drawn as concrete. Ask the architect"
    return CONCRETE, typ, ""


def thickness_group(thick_in: Any) -> int:
    return int(float(thick_in or 0) + 0.5)


def _sig(pc: Dict[str, Any]) -> str:
    """A piece as raw evidence of an answer: its file, page and rectangle (whole points), never a row id."""
    return f"{pc.get('file_hash') or ''}:{pc.get('page_number')}:" + ",".join(str(int(round(v))) for v in pc["rect"])
#: a wall is in the apartment whose printed name is nearest, when one is within this many points
APARTMENT_REACH_PT = 330.0
#: a wall at least this thick is an outer wall (Baily's exterior walls are 11" to 13"; the 10" P1D party walls and the
#: legend's 4"/6"/8" partitions are thinner and belong to the apartments they border)
OUTER_IN = 10.5
#: a short thin piece whose faces look onto no printed room, no common room and no open air is a closet or chase wall
CLOSET_MAX_LF = 12.0
CLOSET_MAX_IN = 6.5

PROVEN, CONFIRMED, MISSING, NOT_CONFIRMED = "proven", "confirmed", "missing", "not_confirmed"
DISPUTED = "disputed"
#: a No was said of the picture shown THEN: it never takes a wall out that the drawings prove today (2026-12-31)
READ_ANEW = "the app has read these walls anew since"
REASON = {MISSING: "a person said that walls are missing or wrong", NOT_CONFIRMED: "not confirmed",
          DISPUTED: "two answers about identical apartments disagree"}
#: what a floor's walls ARE (takeoff()["floors"][i]["status"])
BY_PERSON, FROM_DRAWINGS, NOT_FINISHED = "confirmed", "read", "not_finished"

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}

BUTTONS = {YES: "Yes, all walls are there", NO: "No, some are missing or wrong", NOT_SURE: "Not sure"}
#: WHAT ONE MARK OF A NO MEANS, as the person picked it under the picture (2026-12-31). A No without it (an old one) says that walls are
#: missing or wrong, and nobody knows which
NOT_THERE, NOT_A_WALL = "missing", "not_wall"
_NO_SAYS = {NOT_THERE: "walls are missing", NOT_A_WALL: "a line here isn't a wall", "": "walls are missing or wrong"}
#: a length that can turn out too long as well as too short is never "at least"
SO_FAR = "counted so far, not settled"

def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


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


def type_as_it_stands(r: Dict[str, Any], read: Any) -> str:
    """The type the wall list prints for a row: what the one place that decides types says (lib.plan_wall_type.Read, the order
    list's own, 2026-12-25). A wall whose tag is not settled is "tagged S1, being asked", never "type not shown"."""
    s = read.of(r)
    if s.held or s.why:
        tag = (s.held or {}).get("tag") or s.type
        return (f"{TAGGED}{tag}, " + ("being asked" if (s.held or {}).get("open") else "type not settled")) if tag else wall_type_of(r)
    return str(s.type) if s.status == "typed" and s.type else wall_type_of(r)


#: how a line of the wall list begins whose tag is known and whose type is not settled
TAGGED = "tagged "


def geometry_hash(pieces: Iterable[Dict[str, Any]]) -> str:
    """What a picture stood for: the page, and every traced piece's rectangle, direction, thickness (to a tenth of a
    point), LENGTH (with what it carries from column faces), TYPE and SCALE. Not the proof status (a better proof does
    not change what a person looked at), not row ids."""
    parts = []
    for pc in pieces:
        parts.append((str(pc.get("file_hash") or ""), pc.get("page_number"), pc.get("axis"), round(float(pc.get("thick_in") or 0), 1),
                      tuple(round(float(v), 1) for v in pc["rect"]), round(float(pc.get("lf") or 0), 2), str(pc.get("type") or ""),
                      str(pc.get("scale") or ""), round(float(pc.get("ppi") or 0), 4)))
    return hashlib.sha256(repr(sorted(parts)).encode()).hexdigest()[:32]


#: AN APARTMENT'S NAME, the one rule (lib.plan_walls_unlayered.apartment_marks finds the names on the plan with it, and
#: the floor below is read from it): a floor number and a letter, "3M", "12B", "10-A", or a BARE floor-and-unit number,
#: "101", "1203". A name may be a list, "5A,6A,7A": each part is a name. The plan reader asks more proof of a bare
#: number (it can be a room number, a dimension or a column).
APARTMENT_NAME = re.compile(r"^\s*(?:(\d{1,2})\s*-?\s*[A-Z]|(\d{1,2})\d{2})(?:\s*,\s*(?:\d{1,2}\s*-?\s*[A-Z]|\d{3,4}))*\s*$")
_ONE_NAME = re.compile(r"^\s*(?:(\d{1,2})\s*-?\s*[A-Z]|(\d{1,2})\d{2})\s*$")


def apartment_floor(name: Any) -> Optional[int]:
    """The floor ONE apartment name says ("12C" -> 12, "1203" -> 12, "101" -> 1), or None when it is no apartment name."""
    m = _ONE_NAME.match(str(name or "").upper())
    if not m:
        return None
    return int(m.group(1) or m.group(2)) or None


def is_bare_number(name: Any) -> bool:
    """True for a name that is digits only ("101"): an apartment only with more proof from the drawing."""
    return bool(re.fullmatch(r"\s*\d{3,4}\s*", str(name or "")))


def _floors_of(names: Sequence[str]) -> List[int]:
    out: List[int] = []
    for n in names:
        f = apartment_floor(n)
        if f and f not in out:
            out.append(f)
    return out


def title_floors(sheet_title: Any) -> List[int]:
    """The floors a sheet's TITLE names (the shared parser, lib.plan_title_floors), or []."""
    from lib import plan_title_floors as tf
    got = tf.parse(str(sheet_title or ""))
    if got.get("status") != "named":
        return []
    return [int(t[6:]) for t in got.get("tokens") or [] if re.fullmatch(r"FLOOR_\d+", t)]


def drawing_floors(sheet_title: Any, floor: Any, names: Sequence[str]) -> List[int]:
    """The floors one drawing stands for: what its title names; else the reader's one floor; else its apartment names."""
    got = title_floors(sheet_title)
    if got:
        return got
    m = re.match(r"FLOOR[_ ]?(\d+)$", str(floor or ""), re.I)
    return [int(m.group(1))] if m else sorted(_floors_of(names))


def floors_label(floors: Sequence[int]) -> str:
    fl = list(floors)
    if len(fl) > 1:
        return "floors " + ", ".join(str(f) for f in fl[:-1]) + " and " + str(fl[-1]) + " (typical)"
    return f"floor {fl[0]}" if fl else ""


def drawings(rows: Sequence[Dict[str, Any]], *, empty: bool = False) -> List[Dict[str, Any]]:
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
                           "apartments": [], "walls": [], "layered": False, "windows": [], "window_rows": [], "columns": [], "not_walls": [], "window_openings": [],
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
                d["window_rows"].append(r)
        else:
            d["layered"] = True
    out = [d for d in by.values() if (d["walls"] or empty) and not d["layered"]]
    # what the pass wrote on the sheet's rows (plan_glyph_pass.mark_typical): payload.typical_levels
    stamped: Dict[Tuple[str, str, str], set] = defaultdict(set)
    for r in rows:
        nums = tuple(sorted({int(str(n)) for n in _p(r).get("typical_levels") or [] if str(n).strip().isdigit()}))
        if nums:                                             # (one floor is a list of one, and it is evidence too)
            stamped[(str(r.get("page_id")), str(_p(r).get("track") or "filed"),
                     str(_p(r).get("viewport") or ""))].add(nums)
    on_page: Dict[Tuple[str, str], int] = defaultdict(int)
    for d in out:
        on_page[(str(d["page_id"]), d["track"])] += 1
    for d in out:
        # THE FLOORS A DRAWING STANDS FOR, decided here once: every screen, download and the 3D read this list.
        # Its own title first; then the sheet's title, unless the sheet holds several drawings (a sheet titled for
        # floors 2 and 3 with one plan of each is not two floors per plan); then the reader's floor; then its
        # apartments' names.
        titled = title_floors(d["viewport"]) or ([] if on_page[(str(d["page_id"]), d["track"])] > 1
                                                 else title_floors(d["sheet_title"]))
        names = [n for a in d["apartments"] for n in (a.get("names") or [a["name"]])]
        d["title_floors"] = titled
        d["floors"] = titled or drawing_floors(d["sheet_title"] if on_page[(str(d["page_id"]), d["track"])] == 1 else "",
                                               d["floor"], names)
        # (a sheet with one drawing: every row of the sheet speaks for it; with several, each drawing's own rows)
        page = (str(d["page_id"]), d["track"])
        d["stamped"] = sorted(set().union(*[v for k, v in stamped.items() if k[:2] == page
                                            and (on_page[page] == 1 or k[2] == str(d["viewport"] or ""))] or [set()]))
    return out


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
    material, wtype, mat_note = material_of(p)
    quads = p.get("quads") or []                      # a wall drawn off the axes: its four corners (the rect is only its bounding box)
    looks = p.get("looks") or []                      # what each long face looks onto (see plan_walls_unlayered.piece_looks)
    airs = p.get("open_air") or []                    # which long face looks onto open air (a facade): plan_walls_unlayered.piece_open_air
    return [{**({"quad": [list(map(float, c)) for c in quads[i]]} if i < len(quads) else {}),
             **({"looks": looks[i]} if i < len(looks) and not quads else {}),
             **({"open_air": airs[i]} if i < len(airs) and not quads else {}),
             "id": f"{rid}#{i}", "row": rid, "i": i, "rect": q, "lf": lf * ln[i] / tot, "axis": axis,
             "thick_in": float(p.get("thick_in") or 0), "status": w.get("status"), "type": wtype,
             "material": material, "material_note": mat_note, "type_choices": p.get("type_choices") or p.get("type_options"),
             "tag_conflict": p.get("tag_conflict"), "legend_rows": p.get("legend_rows"),
             # its tag is the legend's name for several walls and none of them fits how it is drawn: a person is asked which
             "which": bool(p.get("legend_rows") and p.get("wall_type") and material != BLOCK
                           and not ev.rows_for(p["legend_rows"], p.get("wall_kind"), p.get("thick_in") or 0)),
             "proof_by": p.get("proof_by"), "wall_kind": p.get("wall_kind"), "type_by": p.get("type_by"),
             "type_options": p.get("type_options"),
             "scale": p.get("scale_text"), "proof": p.get("proof_by"),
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


#: a strip no thicker than this, painted against a thicker wall with no more than FLUSH_IN between them and along at least this share of its
#: own length, is that wall's stretch once more
STRIP_MAX_IN, FLUSH_IN, FLUSH_SHARE = 4.5, 0.75, 0.9


def flush_strips(d: Dict[str, Any]) -> Dict[str, str]:
    """{piece id: reason}: A STRETCH OF WALL IS COUNTED ONCE (2026-12-26; lib.plan_wall_once says the same of walls on layers). A thin strip with no type
    of its own that nothing proves, painted flat against a thicker wall, is a layer of that wall or a wall of its own: the drawing does not say. Its feet
    are the thicker wall's already, so no answer adds them a second time and no question asks its type. It stays in the pictures, and its feet and
    this reason are listed with what is left out."""
    if "_strips" in d:
        return d["_strips"]
    ppi, skip = float(d.get("pt_per_in") or 1.125), excluded_pieces(d)
    allp = [pc for w in d["walls"] for pc in pieces_of(w, d["page_number"], d["file_hash"]) if pc["id"] not in skip and not pc.get("quad")]
    out: Dict[str, str] = {}
    for pc in allp:
        if pc["status"] != "unproven" or pc["type"] != TYPE_NOT_SHOWN or pc["material"] != FRAMED or not 0 < pc["thick_in"] <= STRIP_MAX_IN:
            continue
        i, j = (0, 1) if pc["axis"] == "h" else (1, 0)
        r, hosts = pc["rect"], []
        for o in allp:
            q = o["rect"]
            if o["axis"] == pc["axis"] and o["thick_in"] > STRIP_MAX_IN and abs(max(q[j] - r[j + 2], r[j] - q[j + 2])) <= FLUSH_IN * ppi:
                a, b = max(r[i], q[i]), min(r[i + 2], q[i + 2])
                if b > a:
                    hosts.append((a, b, o))
        covered, at = 0.0, float("-inf")
        for a, b, _o in sorted(hosts, key=lambda h: h[:2]):
            covered, at = covered + max(0.0, b - max(a, at)), max(at, b)
        if hosts and covered >= FLUSH_SHARE * (r[i + 2] - r[i]):
            host = max(hosts, key=lambda h: h[1] - h[0])[2]
            named = f", type {host['type']}" if host["type"] != TYPE_NOT_SHOWN else ""
            out[pc["id"]] = (f"drawn flat against a {thickness_group(host['thick_in'])} inch wall{named}: a layer of it or a wall of its own, the drawing "
                             "does not say. The stretch is counted once, with that wall")
    d["_strips"] = out
    return out


def _is_common_label(face: Sequence[Any]) -> bool:
    """True when a long face of a piece looks onto a printed COMMON room (corridor, stair, lobby, shaft...): the face's
    own label, or every candidate when its vote was tied."""
    if not face or len(face) < 3:
        return False
    cands = face[3] if len(face) > 3 and face[3] else [face]
    names = [str(c[0] or "") for c in cands if c]
    return bool(names) and all(COMMON_ROOM.search(n) and not APARTMENT_ROOM.search(n) for n in names)


#: a doorway: the gap between two stretches of one wall, this wide
DOOR_IN = (26.0, 52.0)


def _doorways(d: Dict[str, Any]) -> List[Tuple[float, float, float, float]]:
    """The doorways of a drawing as rectangles: the gaps DOOR_IN wide between two stretches of ONE line of wall (the same two faces). The
    mouth of a corridor can be as wide as a door: it has a side wall of the corridor at both ends, and is no doorway."""
    if "_doorways" in d:
        return d["_doorways"]
    ppi = float(d.get("pt_per_in") or 1.125)
    allp = [(pc["axis"], pc["rect"]) for w in d["walls"] for pc in pieces_of(w, d["page_number"], d["file_hash"]) if not pc.get("quad")]
    out: List[Tuple[float, float, float, float]] = []

    def side_wall(ax: str, at: float, lo: float, hi: float) -> bool:       # a wall across this one, with a face where the gap ends
        i, j = (0, 1) if ax == "h" else (1, 0)
        return any(bx != ax and min(abs(q[i] - at), abs(q[i + 2] - at)) <= 2.0 and q[j] <= hi + 2.0 and q[j + 2] >= lo - 2.0
                   and max(lo - q[j], q[j + 2] - hi) >= 12.0 * ppi for bx, q in allp)
    for ax, r in allp:
        i, j = (0, 1) if ax == "h" else (1, 0)
        end, lo, hi = r[i + 2], r[j], r[j + 2]
        mid, two = (lo + hi) / 2, j + 2
        ahead = [(bx, q) for bx, q in allp if q[j] <= mid <= q[two]]
        for back in (False, True):
            # the nearest wall met going on from this end, in the band of this wall
            gap, same = min(((g, bx == ax and abs(q[j] - lo) <= 1.5 and abs(q[two] - hi) <= 1.5)
                             for bx, q in ahead for g in (r[i] - q[i + 2] if back else q[i] - end,) if g > 1.0), default=(0.0, False))
            if same and DOOR_IN[0] * ppi <= gap <= DOOR_IN[1] * ppi:
                a, b = (r[i] - gap, r[i]) if back else (end, end + gap)
                if side_wall(ax, a, lo, hi) and side_wall(ax, b, lo, hi):
                    continue
                out.append((a, lo, b, hi) if ax == "h" else (lo, a, hi, b))
    d["_doorways"] = out
    return out


def _crosses(x0: float, y0: float, x1: float, y1: float, r: Sequence[float]) -> bool:
    """True when the straight line from (x0, y0) to (x1, y1) passes through the rectangle."""
    lo, hi = 0.0, 1.0
    for at, by, a, b in ((x0, x1 - x0, r[0], r[2]), (y0, y1 - y0, r[1], r[3])):
        if abs(by) < 1e-9:
            if not a <= at <= b:
                return False
            continue
        t0, t1 = sorted(((a - at) / by, (b - at) / by))
        lo, hi = max(lo, t0), min(hi, t1)
    return lo < hi


def _through_a_doorway(pc: Dict[str, Any], n: int, face: Sequence[Any], doors: Sequence[Sequence[float]]) -> bool:
    """True when long face `n` of a piece sees that common room's printed name only through a doorway, from every place along the
    face: the wall stands in the room behind the door, and bounds nothing of the common room."""
    r = pc["rect"]
    for c in (face[3] if len(face) > 3 and face[3] else [face]):
        for f in (0.1, 0.3, 0.5, 0.7, 0.9):
            x, y = ((r[0] + f * (r[2] - r[0]), r[1] if n == 0 else r[3]) if pc["axis"] == "h" else
                    (r[0] if n == 0 else r[2], r[1] + f * (r[3] - r[1])))
            if not any(_crosses(x, y, float(c[1]), float(c[2]), q) for q in doors):
                return False
    return True


def units_of(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Split one drawing's wall PIECES into the apartments and the core. Each unit: {kind, name, names, pieces, walls, floors}.
    A piece is in the apartment whose printed name is nearest AND in any other within SHARE_RATIO of that distance (a
    party wall is in both); an outer wall (thick), or a piece no apartment is near, is the core's. The pieces are the same
    dicts in every unit that shows them (`n_units` says how many)."""
    apts = d["apartments"]
    units: Dict[str, Dict[str, Any]] = OrderedDict()
    core = {"kind": CORE, "name": "core", "names": [], "pieces": [], "floors": [], "through_a_door": []}
    for a in apts:
        units[a["name"]] = {"kind": APARTMENT, "name": a["name"], "names": list(a.get("names") or [a["name"]]),
                            "pieces": [], "x": a["x"], "y": a["y"],
                            "floors": d.get("title_floors") or _floors_of(a.get("names") or [a["name"]]),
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
    skip, strips = excluded_pieces(d), flush_strips(d)
    d["excluded"] = []
    for w in d["walls"]:
        rows_by_id[str(w.get("_id") or w.get("id") or "")] = w
        for pc in pieces_of(w, d["page_number"], d["file_hash"]):
            if pc["id"] in skip:
                d["excluded"].append({"id": pc["id"], "rect": pc["rect"], "why": skip[pc["id"]]})
                continue
            if pc["id"] in strips:
                pc["strip_of"] = strips[pc["id"]]
            pc["n_units"] = 1
            pc["ppi"] = d.get("pt_per_in")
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
                # (seen only through a doorway, that room is not what the wall bounds: a wall inside an apartment, 2026-12-31)
                sees = [n for n, f in enumerate(pc["looks"]) if _is_common_label(f)]
                onto_core = any(not _through_a_doorway(pc, n, pc["looks"][n], _doorways(d)) for n in sees)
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
                    elif sees:
                        core["through_a_door"].append(pc)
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


def _when_key(e: Dict[str, Any]) -> str:
    d = e.get("answered_at")
    return d.strftime("%Y-%m-%dT%H:%M:%S.%f") if hasattr(d, "strftime") else str(d or "")


def _said_no(a: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every No this answer document holds, its history included, oldest first."""
    return [e for e in list((a or {}).get("history") or []) + [a or {}] if e.get("answer") == NO]


def _same_page(a: Optional[Dict[str, Any]], b: Optional[Dict[str, Any]]) -> bool:
    """True when two places were given on one page of one file (an answer from before that was kept: on the page it is held against)."""
    return not a or not b or all(str(a.get(k) or "") == str(b.get(k) or "") for k in ("file_hash", "page_number"))


def open_noes(a: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every No nobody has answered since, oldest first. A YES ANSWERS THEM ALL, but for one said of another place that came here later (`of`; `also`
    of a Yes names the places whose answers stood here when it was given: _carry; a Yes from before that was stored names none). Short of it a No is answered place by place: a mark, by a later
    mark of the same meaning at that place; one of which nobody knows the meaning, by any later mark there that says it, or by the line there
    being taken out. A No without a mark is about the whole picture, so only a Yes answers it. One that only says which line isn't a wall
    complains of nothing else: its lines are words of their own (open_words)."""
    if not a:
        return []
    said = list(a.get("history") or []) + [a]

    def by_a_yes(no, later):
        return any(e.get("answer") == YES and no.get("of") in (None, e.get("of"), *(e.get("also") or [])) for e in later)
    since = [e for n, e in enumerate(said) if e.get("answer") == NO and not by_a_yes(e, said[n + 1:])]

    def marks(no):
        taps, says, at = no.get("missing_taps") or [], no.get("missing_says") or [], no.get("missing_at") or []
        return [(at[n] if n < len(at) else None, says[n] if n < len(says) else None) for n in range(len(taps))]

    def answered(at, says, no, later):
        if says == NOT_A_WALL:
            return True
        if at is None:
            return False
        if not says and _explained(at, no.get("reach"), a.get("not_walls"), no.get("on_page")):
            return True
        return any(at2 and says2 != NOT_A_WALL and (says2 or None) in ({says} if says else {None, NOT_THERE}) and _same_page(no.get("on_page"), e.get("on_page"))
                   and math.hypot(at[0] - at2[0], at[1] - at2[1]) <= float(no.get("reach") or 0.0) for e in later for at2, says2 in marks(e))
    return [no for n, no in enumerate(since) if not marks(no) or not all(answered(at, says, no, since[n + 1:]) for at, says in marks(no))]


def _explained(at: Sequence[float], reach: Any, lines: Optional[Iterable[Dict[str, Any]]], page: Optional[Dict[str, Any]] = None) -> bool:
    """True when a line was taken out at a place marked with a No of which nobody knows the meaning: that was the complaint."""
    return any(_same_page(page, e) and _near_rect(at[0], at[1], e["rect"]) <= float(reach or 0.0) for e in _standing_lines(lines or []))


def _with_places(u: Dict[str, Any], a: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """`a` with the places of its old marks worked out from their picture, where that can be put back: a line taken out since is held against
    them (open_noes). Only for a place a line was taken out of; the stored answer itself is left as it is."""
    if not a or not a.get("not_walls"):
        return a

    def known(no: Dict[str, Any]) -> Dict[str, Any]:
        taps = no.get("missing_taps") or []
        frame = _picture_then(u, no) if no.get("answer") == NO and taps and not no.get("missing_at") else None
        return no if frame is None else {**no, "missing_at": [page_point(t, frame) for t in taps], "reach": TAP_REACH * frame["width"] / frame["scale"],
                                         "on_page": {k: u.get(k) for k in ("file_hash", "page_number")}}
    return {**known(a), "history": [known(e) for e in a.get("history") or []]}


def meaning(no: Dict[str, Any]) -> str:
    """What a No says: NOT_THERE when one of its marks says a wall is missing, NOT_A_WALL when each of them is on a line that isn't a wall,
    "" when a mark does not say (or there is none): then nobody knows whether the length is too short or too long."""
    taps, says = no.get("missing_taps") or [], no.get("missing_says") or []
    if not taps or len(says) != len(taps) or not set(says) <= {NOT_THERE, NOT_A_WALL}:
        return ""
    return NOT_THERE if NOT_THERE in says else NOT_A_WALL


def said_no(no: Dict[str, Any]) -> str:
    """"a person said on Dec 21 that walls are missing or wrong"."""
    return f"a person said on {_when(no.get('answered_at')).split(',')[0]} that {_NO_SAYS[meaning(no)]}"


def _is_card(q: Dict[str, Any]) -> bool:
    """True for the one question about the corridor, stairs and outer walls of several plans."""
    return q.get("kind") == CORE and bool(q.get("plans"))


# -- THE PLACES A PERSON MARKED WITH A NO ---------------------------------------

#: a finger on the picture of a whole floor: this share of the picture's width (measured on real answers: the places marked on the walls
#: of three floors lie within 1.9% of one)
TAP_REACH = 0.02
#: pictures sent before this moment had their name and note ON the drawing; since then these stand in strips above and below it
STRIPS_SINCE = "2026-12-26T21:53"


def walls_near(at: Sequence[float], pieces: Iterable[Dict[str, Any]], reach: float) -> List[List[int]]:
    """The walls within `reach` points of a place on the page, as whole-point rectangles."""
    return sorted([int(round(v)) for v in pc["rect"]] for pc in pieces if _near_rect(at[0], at[1], pc["rect"]) <= reach)


def page_point(tap: Sequence[float], frame: Dict[str, Any]) -> List[float]:
    """The place on the page of a tap (a share of the picture's width and height)."""
    return [round(frame["clip"][0] + tap[0] * frame["width"] / frame["scale"], 1),
            round(frame["clip"][1] + (tap[1] * frame["height"] - frame["top"]) / frame["scale"], 1)]


def _drawn(u: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The walls a place's picture is cut to: the blue ones, and those a person took out of it (they stay on it, crossed out)."""
    return list(u.get("pieces") or []) + list(u.get("out_pieces") or [])


def _picture_then(u: Dict[str, Any], no: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Where the page stood in the picture an old No was tapped on (answers of today carry the places themselves), or None. That picture
    was cut to the walls it drew: for the building's own walls these are the outside walls, when nothing else reaches past them now. An
    apartment's picture cannot be put back."""
    if u["kind"] != CORE:
        return None
    pcs = _drawn(u)
    outer = [pc["rect"] for pc in pcs if pc["thick_in"] >= OUTER_IN]
    ends = lambda rs: [min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)]     # noqa: E731
    if not outer or any(abs(a - b) > 2.0 for a, b in zip(ends(outer), ends([pc["rect"] for pc in pcs]))):
        return None
    return picture_frame({**u, "pieces": pcs, "out_pieces": []}, float("inf"), float("inf"),
                         strips=_when_key(no)[:16].replace(" ", "T") >= STRIPS_SINCE)


#: two readings of one stretch of wall: every side within this many points
SAME_PT = 3.0


def _same_stretch(a: Sequence[float], b: Sequence[float]) -> bool:
    return all(abs(x - y) <= SAME_PT for x, y in zip(a, b))


def _on_the_same_line(a: Sequence[float], b: Sequence[float]) -> bool:
    """True when two stretches run the same way, on one another, along at least half of the shorter."""
    ways = [r[2] - r[0] >= r[3] - r[1] for r in (a, b)]
    if ways[0] != ways[1]:
        return False
    i, j = (0, 1) if ways[0] else (1, 0)
    along = min(a[i + 2], b[i + 2]) - max(a[i], b[i])
    return min(a[j + 2], b[j + 2]) >= max(a[j], b[j]) and along >= 0.5 * min(a[i + 2] - a[i], b[i + 2] - b[i]) and along > 0


#: what stands at a marked place now: a wall that was not there then; one that is there, and nobody knows since when; the one that stood
#: there then; none
SINCE, THERE, STOOD, NONE = "since", "there", "stood", "none"


def mark_places(u: Dict[str, Any], no: Dict[str, Any], pieces: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """What became of the places marked with a No: {"places_marked": n, "places_known", "marks": {what stands there now: how many},
    "open_places": [[x, y] on the page] where no wall is read since, "rings": every marked place, "marked": the pieces standing at a mark
    of which nobody knows what it said, "reach_ft"}. A mark on a line that isn't a wall is no place to look at: the line is out. A picture
    that cannot be put back leaves its places not known, never guessed."""
    taps, said = no.get("missing_taps") or [], meaning(no)
    says = no.get("missing_says") if said else None
    at, reach, then = no.get("missing_at"), no.get("reach"), no.get("near_then")
    if taps and not at:
        frame = _picture_then(u, no)
        if frame is not None:
            at, reach = [page_point(t, frame) for t in taps], TAP_REACH * frame["width"] / frame["scale"]
    if at and no.get("on_page"):                              # (kept on the page as it stood then: they go along with a plan that moved)
        by = moved_by(no["on_page"], pieces, u)
        if by is None:
            at = None
        elif max(map(abs, by)) > SAME_PT:
            at = [p and [p[0] + by[0], p[1] + by[1]] for p in at]
            then = [[[r[0] + by[0], r[1] + by[1], r[2] + by[0], r[3] + by[1]] for r in had or []] for had in then or []]
    n_marks = sum(1 for n in range(len(taps)) if not says or says[n] == NOT_THERE)
    none = {"open_places": [], "rings": [], "marks": {}, "marked": []}
    if not at or not taps:
        return {"places_marked": n_marks, "places_known": not n_marks, **none}
    reach = float(reach or 0.0)
    left, rings, marks, marked = [], [], {k: 0 for k in (SINCE, THERE, STOOD, NONE)}, set()
    for n, p in enumerate(at):
        if p is None or says and n < len(says) and says[n] != NOT_THERE:          # (a tap on the words round the drawing is no place)
            continue
        if not said and _explained(p, reach, u.get("not_walls"), {k: u.get(k) for k in ("file_hash", "page_number")}):                 # (the line there was taken out since)
            continue
        here = [pc for pc in pieces if _near_rect(p[0], p[1], pc["rect"]) <= reach]
        had = then[n] if then and n < len(then) else None
        if not here:
            now = NONE
        elif had is None or any(any(_on_the_same_line(pc["rect"], r) for r in had) and not any(_same_stretch(pc["rect"], r) for r in had) for pc in here):
            now = THERE
        else:
            now = STOOD if all(any(_same_stretch(pc["rect"], r) for r in had) for pc in here) else SINCE
        marks[now] += 1
        spot = [round(float(v), 1) for v in p]
        rings.append(spot)
        if now in (NONE, STOOD):
            left.append(spot)
        if not said:
            marked.update(pc["id"] for pc in here)
    return {"places_marked": len(rings), "places_known": bool(rings), "open_places": left, "rings": rings,
            "marks": {k: v for k, v in marks.items() if v}, "marked": sorted(marked),
            "reach_ft": round(reach / float(u.get("pt_per_in") or 1.125) / 6.0) / 2.0} if rings else \
        {"places_marked": n_marks, "places_known": not n_marks, **none}


# -- A LINE THAT ISN'T A WALL, TAKEN OUT BY A PERSON (2026-12-31) ----------------
# `not_walls` of a place's answer document: one entry per line, kept for good. It is carried from answer to answer, so that a later Yes does
# not bring the line back; "Put it back" marks it undone.

def wall_key(pc: Dict[str, Any]) -> str:
    """One traced stretch of wall by where it is drawn: its file, page, direction and rectangle, never a row id."""
    return hashlib.sha1(repr((str(pc.get("file_hash") or ""), pc.get("page_number"), pc.get("axis"),
                              [round(float(v), 1) for v in pc["rect"]])).encode()).hexdigest()[:12]


#: a page is told by its longest walls, this many
PAGE_WALLS = 60
#: a whole plan has MOVED when at least this many of the walls kept of it, and this share, stand one same step away, and no other step has half as many
MOVE_LEAST, MOVE_SHARE = 4, 0.6


def page_of(pieces: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """What is kept of a page with a place on it: its file, its number and where its longest walls stood. By them the place is found again when the
    plan was drawn or read anew (moved_by)."""
    pcs = sorted(pieces, key=lambda pc: (min(pc["rect"][0] - pc["rect"][2], pc["rect"][1] - pc["rect"][3]), pc["rect"]))
    return {"file_hash": pcs[0].get("file_hash") if pcs else None, "page_number": pcs[0].get("page_number") if pcs else None,
            "rects": [[round(float(v), 1) for v in pc["rect"]] for pc in pcs[:PAGE_WALLS]]}


def moved_by(then: Dict[str, Any], pieces: Sequence[Dict[str, Any]], page: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    """How far the plan `then` (page_of) stands from where it stood, in points, or None when that cannot be told. On the same page it stands still
    unless more of its walls say otherwise; any other step has to be proven by most of its walls (MOVE_LEAST, MOVE_SHARE)."""
    same, rects = _same_page(then, page), then.get("rects") or []
    if not rects:
        return (0.0, 0.0) if same else None
    steps: Dict[Tuple[int, int], List[Tuple[int, float, float]]] = defaultdict(list)
    for n, r in enumerate(rects):
        for pc in pieces:
            q = pc["rect"]
            dx, dy = q[0] - r[0], q[1] - r[1]
            if abs(q[2] - r[2] - dx) <= 1.0 and abs(q[3] - r[3] - dy) <= 1.0:
                steps[(round(dx / SAME_PT), round(dy / SAME_PT))].append((n, dx, dy))
    every = [x for xs in steps.values() for x in xs]

    def held(dx, dy):
        return len({n for n, x, y in every if abs(x - dx) <= 2.0 and abs(y - dy) <= 2.0})
    best = []
    for xs in sorted(steps.values(), key=lambda xs: -len({n for n, _x, _y in xs}))[:12]:
        mid = [sorted(x[k] for x in xs)[len(xs) // 2] for k in (1, 2)]
        best.append((held(*mid), mid[0], mid[1]))
    best.sort(key=lambda b: (-b[0], abs(b[1]) + abs(b[2])))
    if same and held(0.0, 0.0) >= max(1, best[0][0] if best else 1):
        return 0.0, 0.0
    if not best or best[0][0] < max(MOVE_LEAST, MOVE_SHARE * len(rects)):
        return None
    n, dx, dy = best[0]
    if any(2 * m > n for m, x, y in best[1:] if abs(x - dx) > 2 * SAME_PT or abs(y - dy) > 2 * SAME_PT):
        return None
    return round(dx, 1), round(dy, 1)


def not_a_wall(pc: Dict[str, Any], sheet: Any, tap: Sequence[float], *, user_id: str, name: str, role: str, now: Any,
               plan: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """The entry of a stretch a person says is no wall. `plan`: every wall of its drawing, by which it is found again (page_of). `key` is the place
    it was said at; `id` is the removal itself (removal_id)."""
    return {"id": uuid.uuid4().hex[:16], "key": wall_key(pc), "rect": [float(v) for v in pc["rect"]], "axis": pc["axis"], "file_hash": pc.get("file_hash"),
            "page_number": pc.get("page_number"), "sheet": sheet, "lf": round(float(pc["lf"]), 2), "type": pc["type"], "thick_in": pc["thick_in"],
            "tap": [float(v) for v in tap], "said_by": user_id, "said_by_name": name, "said_by_role": role, "said_at": now,
            **({"on_page": page_of(plan)} if plan else {})}


def removal_id(e: Dict[str, Any]) -> str:
    """WHAT A REMOVAL IS CALLED, given once with the word that took the line out and never again: no order, reading, move or carry changes it, and no
    other removal ever gets it, one that was put back included. "Put it back" names it. An entry stored without one is called by what never
    changes of it: its place, and who said it when."""
    if e.get("id"):
        return str(e["id"])
    return hashlib.sha1(repr((_place_key(e), _when_key({"answered_at": e.get("said_at")})[:23], str(e.get("said_by") or ""))).encode()).hexdigest()[:16]


def _place_key(e: Dict[str, Any]) -> str:
    """The place a line was taken out at (wall_key): two walls can stand there one after the other, so it names a place and never a removal."""
    return str(e["key"]).split("~")[0]


def _with_ids(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [e if e.get("id") else {**e, "id": removal_id(e)} for e in entries]


def _same_wall(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """True when two removals were said of one wall: of the same place, on a plan that stood where it stood. Nobody can tell: False."""
    if _place_key(a) != _place_key(b):
        return False
    then, now = a.get("on_page"), b.get("on_page")
    if not then or not now:
        return True
    by = moved_by(then, [{"rect": r} for r in now.get("rects") or []], now)
    return by is not None and max(map(abs, by)) <= SAME_PT


def put_back(entries: Sequence[Dict[str, Any]], called: str, now: Any, user_id: str, name: str) -> Tuple[Optional[Dict[str, Any]], Optional[List[Dict[str, Any]]]]:
    """(the removal `called` so, the entries once it is undone). (None, None): it is not among them. (the removal, None): that line counts already, so
    nothing changes. Another removal of the SAME wall goes with it, or the wall would stay out; another wall is never touched."""
    line = next((e for e in entries if removal_id(e) == called), None)
    if line is None or not _standing_lines([line]):
        return line, None
    return line, [{**e, "undone_at": now, "undone_by": user_id, "undone_by_name": name} if e is line or _standing_lines([e]) and _same_wall(e, line) else e
                  for e in entries]


def _standing_lines(entries: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The lines still taken out: not put back, and not looked at again since the drawings read them otherwise."""
    return [e for e in entries if not e.get("undone_at") and not e.get("closed_at")]


def _line_moved(e: Dict[str, Any], pieces: Sequence[Dict[str, Any]]) -> Optional[Tuple[float, float]]:
    """How far the plan a line was taken out of stands from where it stood then (moved_by), None when that cannot be told. An entry without its
    plan (`on_page`) is held against the place itself."""
    page = {k: pieces[0].get(k) for k in ("file_hash", "page_number")} if pieces else {}
    by = moved_by({"file_hash": e.get("file_hash"), "page_number": e.get("page_number"), **(e.get("on_page") or {})}, pieces, page)
    return (0.0, 0.0) if by is None and not e.get("on_page") else by


def _lines_out(entries: Sequence[Dict[str, Any]], pieces: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{piece id: entry}: the lines that are out (of two removals of one wall, the later said). A line is out where the same stretch of the same
    page of the same file is read, AND THE PLAN STANDS
    WHERE IT STOOD: on a page read at another position the wall at that place is another wall (the line is an open word then: _lines_open)."""
    out: Dict[str, Dict[str, Any]] = {}
    for e in _standing_lines(entries):
        by = _line_moved(e, pieces)
        if by is None or max(map(abs, by)) > SAME_PT:
            continue
        same = [pc for pc in pieces if pc["axis"] == e.get("axis") and _same_page(pc, e) and _same_stretch(pc["rect"], e["rect"])]
        if same:
            out[min(same, key=lambda pc: sum(abs(a - b) for a, b in zip(pc["rect"], e["rect"])))["id"]] = e
    return out


#: why a line a person took out isn't out now: its place holds a longer, a shorter or a split wall; the whole plan moved, or is another drawing, and
#: the line went along; no wall is found where it stood
OTHERWISE, MOVED, NOT_FOUND = "otherwise", "moved", "not_found"


def _lines_open(entries: Sequence[Dict[str, Any]], pieces: Sequence[Dict[str, Any]], out: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{"entry", "how", "ids", "keys"}]: the lines taken out that are not out in this reading (`out`: those that are, on the whole drawing). NONE OF
    THEM IS LEFT UNSAID. The walls that stand there count (`ids`; `keys` are their wall_key), and a person is asked again; one whose every
    wall was taken out by a later word is answered."""
    got = []
    for e in _standing_lines(entries):
        by = _line_moved(e, pieces)
        # (a wall between two places is out by the word said at either; where the plan moved, what is out at that place is another wall)
        if any(x is e or _place_key(x) == _place_key(e) and by is not None and max(map(abs, by)) <= SAME_PT for x in out.values()):
            continue
        r = [v + (by or (0.0, 0.0))[n % 2] for n, v in enumerate(e["rect"])]
        same = [] if by is None else [pc for pc in pieces if pc["axis"] == e.get("axis") and _same_stretch(pc["rect"], r)]
        here = same or ([] if by is None else [pc for pc in pieces if _on_the_same_line(pc["rect"], r)])
        left = [pc for pc in here if pc["id"] not in out or _line_when(out[pc["id"]]) < _line_when(e)]
        if here and not left:
            continue
        how = NOT_FOUND if not here else MOVED if same and max(map(abs, by)) > SAME_PT else OTHERWISE
        got.append({"entry": e, "how": how, "ids": [pc["id"] for pc in left if pc["id"] not in out], "keys": [wall_key(pc) for pc in left if pc["id"] not in out]})
    return got


def line_words(o: Dict[str, Any]) -> str:
    """An open line in words: "59 ft P1A taken out on Dec 31 is not found in this reading"."""
    e = o["entry"]
    if o["how"] == OTHERWISE:
        return f"{said_not_a_wall(e)}, and it is read differently now"
    feet = f"{float(e['lf']):,.1f}".removesuffix(".0")
    head = f"{feet} ft {e.get('type') or TYPE_NOT_SHOWN} taken out on {_when(e.get('said_at')).split(',')[0]}"
    return f"{head} is not found in this reading" if o["how"] == NOT_FOUND else f"{head} stands elsewhere now, because the plan moved, and has to be looked at again"


def open_words(a: Optional[Dict[str, Any]], lines: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """WHAT PEOPLE SAID OF A PLACE THAT NOBODY HAS ANSWERED, the one list of it: [{"text", "unsure", "no" | "line"}], the Nos first, oldest first.
    `lines`: its lines that are not out in this reading (_lines_open). A word leaves this list by a Yes to the whole question from somebody who
    saw it, by an answer about that same line or place, or by "Put it back"; no other answer, no new reading and no moved sheet takes it off.
    A place is settled, and its floor final, only when the list is empty. `unsure`: the length can be too long as well as too short."""
    return [{"text": said_no(no), "unsure": not meaning(no), "no": no} for no in open_noes(a)] + \
        [{"text": line_words(o), "unsure": True, "line": o} for o in lines]


def _texts(words: Iterable[Dict[str, Any]]) -> List[str]:
    return list(OrderedDict.fromkeys(w["text"] for w in words))


def said_not_a_wall(e: Dict[str, Any]) -> str:
    return f"a person said on {_when(e.get('said_at')).split(',')[0]} that a line here isn't a wall"


def taken_out_words(e: Dict[str, Any], typ: Any = None) -> str:
    """"taken out: a person said this isn't a wall, 12.4 ft, P1A"."""
    return f"taken out: a person said this isn't a wall, {float(e['lf']):,.1f} ft, {typ or e.get('type') or TYPE_NOT_SHOWN}"


def picture_walls(shown: Sequence[Tuple[Dict[str, Any], Dict[str, Any], Sequence[Dict[str, Any]]]], gap: int = 24) -> Dict[str, Any]:
    """{"width", "height", "reach", "walls": [...]}: every wall drawn on a question's picture, where a finger finds it. `shown`: [(the place,
    its picture_frame, the walls of its drawing)], one above the other as stack_pictures puts them. A wall is {key, place, at: [x0, y0, x1,
    y1] as shares of the picture's width and height, lf, type}; one drawn at an angle also has its `turn` in degrees, and `long` and `thick`
    as shares of the width. `reach`: how far off a finger can be, as a share of the width."""
    W = max(f["width"] for _u, f, _p in shown)
    H = sum(f["height"] for _u, f, _p in shown) + gap * (len(shown) - 1)
    out, y = [], 0.0
    for u, f, pieces in shown:
        c, k = f["clip"], f["scale"]
        for pc in pieces:
            r = pc["rect"]
            if r[2] < c[0] or r[0] > c[2] or r[3] < c[1] or r[1] > c[3]:
                continue
            w = {"key": wall_key(pc), "place": u["id"], "lf": round(pc["lf"], 2), "type": pc["type"],
                 "at": [round(v, 5) for v in ((r[0] - c[0]) * k / W, ((r[1] - c[1]) * k + f["top"] + y) / H,
                                              (r[2] - c[0]) * k / W, ((r[3] - c[1]) * k + f["top"] + y) / H)]}
            if pc.get("quad"):
                q = pc["quad"]
                sides = sorted((math.hypot(b[0] - a[0], b[1] - a[1]), math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
                               for a, b in zip(q, q[1:] + q[:1]))
                w.update({"turn": round(sides[-1][1], 2), "long": round(sides[-1][0] * k / W, 5), "thick": round(sides[0][0] * k / W, 5)})
            out.append(w)
        y += f["height"] + gap
    return {"width": W, "height": H, "reach": TAP_REACH, "walls": out}


def under(x: float, y: float, w: Dict[str, Any], reach: float, width: float, height: float) -> bool:
    """True when a finger at (x, y) can mean wall `w` of picture_walls."""
    x0, y0, x1, y1 = (v * (height if n % 2 else width) for n, v in enumerate(w["at"]))
    px, py = x * width, y * height
    if w.get("turn") is not None:
        cx, cy, a = (x0 + x1) / 2, (y0 + y1) / 2, math.radians(-w["turn"])
        px, py = cx + (px - cx) * math.cos(a) - (py - cy) * math.sin(a), cy + (px - cx) * math.sin(a) + (py - cy) * math.cos(a)
        x0, x1, y0, y1 = cx - w["long"] * width / 2, cx + w["long"] * width / 2, cy - w["thick"] * width / 2, cy + w["thick"] * width / 2
    return _near_rect(px, py, (x0, y0, x1, y1)) <= reach * width


def _line_when(e: Dict[str, Any]) -> str:
    return max(_when_key({"answered_at": e.get(k)}) for k in ("said_at", "undone_at", "closed_at"))


def _carried_answers(units: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]],
                     elsewhere: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Dict[str, Any]]:
    """{unit id: answer}. A STORED NO ALWAYS COUNTS: one given under an id the new reading no longer has (the drawing was
    titled differently, the apartment is gone) goes to the place that stands for it now - the same apartment, else the
    corridor of the same floors, else of every plan with one of its floors - so somebody can settle it. One whose floors are on no plan of
    this reading is added to `elsewhere`."""
    ids = {u["id"] for u in units}
    answers = _one_word_per_removal(answers)
    out = {u["id"]: answers[u["id"]] for u in units if u["id"] in answers}
    for qid, a in answers.items():
        # (a Yes that answered such words, or closed a line, goes along with them)
        if qid in ids or not (_said_no(a) or a.get("not_walls") or a.get("also")) or a.get("unit") in (FLOORS, WALL_TYPE):
            continue
        bits = str(qid).split(":")
        track = bits[1] if len(bits) > 3 else "filed"
        same = [u for u in units if u["track"] == track]
        u = next((u for u in same if u["kind"] == a.get("unit") == APARTMENT and u["name"] == a.get("name")), None)
        if u is None:
            on = [u for u in same if list(u["floors"]) == list(a.get("floors") or [])]
            u = next((u for u in on if u["kind"] == CORE), on[0] if on else None)
        if u is not None:
            to = [u]
        else:
            by_plan: Dict[str, List[Dict[str, Any]]] = OrderedDict()
            for x in same:
                if set(x["floors"]) & set(a.get("floors") or []):
                    by_plan.setdefault(x["id"].rsplit(":", 2)[0], []).append(x)
            to = [next((x for x in on if x["kind"] == CORE), on[0]) for on in by_plan.values()]
        if not to and elsewhere is not None:
            elsewhere.append({**a, "track": track})
        for u in to:
            _carry(out, u, a)
    return out


def _one_word_per_removal(answers: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """The answers with every removal called by its id, and put back in all of them when it was put back in one: an answer that was carried to
    another place keeps its own document, and the place may come back."""
    mine = {qid: _with_ids(a["not_walls"]) for qid, a in answers.items() if a.get("not_walls")}
    undone = {e["id"]: {k: e[k] for k in ("undone_at", "undone_by", "undone_by_name") if k in e} for es in mine.values() for e in es if e.get("undone_at")}
    return {qid: {**a, "not_walls": [{**e, **undone.get(e["id"], {})} for e in mine[qid]]} if qid in mine else a for qid, a in answers.items()}


def _carry(out: Dict[str, Dict[str, Any]], u: Dict[str, Any], a: Dict[str, Any]) -> None:
    """The answer `a`, given under another id, joins what is said of `u` in `out`."""
    entries = [{**e, "of": e.get("of") or (u["id"] if x is not a else a.get("question_id"))}
               for x in (out.get(u["id"]), a) if x for e in list(x.get("history") or []) + [x]]
    for e in entries:
        if e.get("name") and e.get("name") != u["name"]:
            e.setdefault("about", e.get("name"))
    entries.sort(key=_when_key)
    newest = {**entries[-1], "carried_from": list(OrderedDict.fromkeys([*((out.get(u["id"]) or {}).get("carried_from") or []), a.get("question_id")]))}
    # (the lines taken out go along, each once: where both answers have it, with the later word)
    lines: Dict[str, Dict[str, Any]] = {}
    for e in (e for x in (a, out.get(u["id"])) if x for e in x.get("not_walls") or []):
        if e["id"] not in lines or _line_when(e) >= _line_when(lines[e["id"]]):
            lines[e["id"]] = e
    newest["not_walls"] = sorted(lines.values(), key=lambda e: (_when_key({"answered_at": e.get("said_at")}), e["id"]))
    newest["history"] = [{k: v for k, v in e.items() if k != "history"} for e in entries[:-1]]
    out[u["id"]] = newest


def _floor_words(floors: Sequence[int]) -> str:
    fl = [str(f) for f in floors]
    if len(fl) > 1:
        return "floors " + ", ".join(fl[:-1]) + " and " + fl[-1]
    return f"floor {fl[0]}" if fl else "no floor"


def floors_question(d: Dict[str, Any], pcs: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The question of a drawing whose two floor lists disagree (its title's, and what is stamped on its rows), or None.
    `yes` takes the title's list, `no` the stamped one. Unanswered, only the floors BOTH name are counted, as
    "at least"."""
    mine = list(d["floors"])
    other = next((list(x) for x in d["stamped"] if list(x) != mine), None)
    if other is None:
        return None
    uid = f"{d['key']}:{FLOORS}:{FLOORS}"
    gh = hashlib.sha256(repr((uid, mine, other, d["file_hash"])).encode()).hexdigest()[:32]
    a = answers.get(uid)
    chosen = None
    if a and a.get("geometry_hash") == gh and a.get("answer") in (YES, NO):
        chosen = mine if a["answer"] == YES else other
    return {"id": uid, "kind": FLOORS, "name": FLOORS, "names": [], "title": "which floors this plan is for",
            "drawing": d["key"], "page_id": d["page_id"], "page_number": d["page_number"], "file_id": d["file_id"],
            "file_hash": d["file_hash"], "sheet": d["sheet_number"], "sheet_title": d["sheet_title"], "track": d["track"],
            "floor": d["floor"], "floors": chosen if chosen is not None else sorted(set(mine) & set(other)),
            "typical": True, "title_list": mine, "stamped_list": other, "chosen": chosen, "pieces": list(pcs), "walls": [],
            "windows": list(d.get("windows") or []) + list(d.get("window_openings") or []), "columns": d.get("columns") or [],
            "pt_per_in": d.get("pt_per_in") or 1.125, "rooms": [], "geometry_hash": gh, "rev": doc_rev(a),
            "lf": 0.0, "lf_unproven": 0.0, "shared_pieces": 0, "needs_answer": True, "answer": a,
            "stale": bool(a) and a.get("geometry_hash") != gh,
            "state": CONFIRMED if chosen is not None else NOT_CONFIRMED,
            "reason": "" if chosen is not None else
            f"the sheet's title says {_floor_words(mine)} and the reading of the sheet says {_floor_words(other)}"
            + ("" if set(mine) & set(other) else ", which have no floor in common, so nothing on this plan is counted")}


def _choices_of(pc: Dict[str, Any]) -> Tuple[int, List[Dict[str, Any]]]:
    """(thickness group, legend types to offer) of a piece with no tag: the LEGEND's thickness it matches, and the
    types the legend draws at that thickness, a concrete-filled one left out (this wall is not drawn as concrete)."""
    opts = [o for o in pc.get("type_choices") or [] if o.get("fill") != CONCRETE]
    sized = [o for o in opts if o.get("thickness_in")]
    if not sized:
        return thickness_group(pc["thick_in"]), opts
    at = min((float(o["thickness_in"]) for o in sized), key=lambda x: (abs(x - pc["thick_in"]), x))
    return thickness_group(at), [o for o in sized if float(o["thickness_in"]) == at]


def _offered(pc: Dict[str, Any]) -> Tuple[int, str, List[Dict[str, Any]]]:
    """(thickness group, tag, the choices) a piece's type question offers: the legend's walls of its tag (`which`), or
    the legend's types of its thickness."""
    if pc.get("which"):
        tag = pc["type"]
        return thickness_group(pc["thick_in"]), tag, [
            {"tag": f"{tag}|{float(o['thickness_in']):g}|{o.get('fill') or ''}", "says": f"{tag}: {ev.row_words(o)}"}
            for o in pc["legend_rows"]]
    thick, offered = _choices_of(pc)
    return thick, "", offered


def _askable(pc: Dict[str, Any]) -> bool:
    if pc.get("status") == "window":
        return False
    return bool(pc.get("which")) or (pc["type"] == TYPE_NOT_SHOWN and pc["material"] == FRAMED and not pc.get("strip_of")
                                     and pc.get("wall_kind") != "furring")


def basis_of(pc: Dict[str, Any]) -> str:
    """WHAT A TYPE ANSWER IS ABOUT: how thick the piece reads, what it reads as made of, and the types that were on
    offer. A reading that changes any of them is a different question."""
    _thick, _tag, offered = _offered(pc)
    return (f"{thickness_group(pc['thick_in'])}|{pc['material'] if _askable(pc) else 'not asked: ' + str(pc['material'])}|"
            + ",".join(sorted(str(o["tag"]) for o in offered)))


def _type_words(e: Dict[str, Any]) -> str:
    if e.get("answer") == NO:
        return "said they are different types"
    c = str(e.get("choice") or "")
    return f"picked type {c.split('|')[0]}" + (f" ({c.split('|')[1]} in)" if "|" in c else "")


def type_states(pieces: Iterable[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{piece: what the stored type answers leave it as}: {"answer", "choice", "who" (the standing answer, "" none),
    "disputed", "sides" [the answers that disagree, in words], "stale" [answers given when the piece read otherwise]}.

    One person's type against another's, or against "they are different types", is a DISPUTE: nothing is a type until
    somebody answers from a screen that showed it (`settles`). An answer given when the piece's thickness, material or
    offered types were others is shown and not counted."""
    basis = {_sig(pc): basis_of(pc) for pc in pieces}
    entries = [e for a in answers.values() if a.get("unit") == WALL_TYPE for e in list(a.get("history") or []) + [a]]
    out: Dict[str, Dict[str, Any]] = {}
    for e in sorted(entries, key=_when_key):
        for s in e.get("pieces") or []:
            if s not in basis:
                continue
            st = out.setdefault(s, {"answer": "", "choice": None, "who": "", "uid": "", "disputed": False, "sides": [],
                                    "stale": []})
            said = f"{_who(e)} {_type_words(e)} on {_when(e.get('answered_at'))}"
            if (e.get("basis") or {}).get(s) != basis[s]:
                if e.get("answer") != NOT_SURE:
                    st["stale"].append(said)
                continue
            if e.get("answer") == NOT_SURE:
                if not st["disputed"] and st["uid"] in ("", e.get("answered_by")):
                    st.update(answer=NOT_SURE, choice=None, who=_who(e), uid=e.get("answered_by"))
                continue
            mine = (e.get("answer"), e.get("choice"))
            if e.get("settles") and st["disputed"]:
                st["disputed"] = False
                st["settled_by"] = said
            elif st["disputed"] or (st["answer"] in (YES, NO) and st["uid"] != e.get("answered_by")
                                    and (st["answer"], st["choice"]) != mine):
                if not st["disputed"]:
                    st["sides"] = [st["said"]]
                st["disputed"] = True
                st["sides"] = st["sides"] + [said]
                st.pop("settled_by", None)
            st.update(answer=e.get("answer"), choice=e.get("choice"), who=_who(e), uid=e.get("answered_by"), said=said)
    return out


def type_questions(units: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """ONE QUESTION PER THICKNESS PER SET for the walls with no tag (the concrete ones are the concrete trade's): the
    choices are the legend's types of that thickness. It names how many feet on how many plans it is for, and carries a
    picture of every one of those plans. An answer covers the pieces it was given about; a piece read later, or one
    that now reads otherwise, is asked on its own."""
    said = type_states([pc for u in units for pc in u["pieces"]], answers)
    groups: Dict[Tuple[str, int], Dict[str, Any]] = OrderedDict()
    for u in units:
        for pc in u["pieces"]:
            if not _askable(pc):
                continue
            thick_, tag, offered = _offered(pc)
            g = groups.setdefault((u["track"], thick_, tag),
                                  {"pieces": OrderedDict(), "units": {}, "opts": OrderedDict()})
            g["pieces"].setdefault(pc["id"], (pc, u["drawing"]))
            g["units"].setdefault(u["drawing"], u)
            for o in offered:
                g["opts"].setdefault(str(o["tag"]), o.get("says") or "")
    by_set: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for (track, thick, tag), g in groups.items():
        if not g["opts"]:
            continue                                     # the legend has no type of this thickness to offer
        every = list(g["pieces"].values())
        of = lambda pc: said.get(_sig(pc)) or {}                                           # noqa: E731
        fought = [(pc, d) for pc, d in every if of(pc).get("disputed")]
        new = [(pc, d) for pc, d in every if not of(pc).get("disputed") and of(pc).get("answer") not in (YES, NO)]
        shown = (fought + new) or every
        on: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for pc, d in shown:
            on[d].append(pc)
        order = sorted(on, key=lambda d: (-sum(pc["lf"] for pc in on[d]), d))
        plans = [{**{k: g["units"][d].get(k) for k in ("drawing", "page_id", "page_number", "file_id", "file_hash", "sheet",
                                                       "sheet_title", "floor", "floors", "typical", "columns", "windows",
                                                       "pt_per_in")}, "pieces": on[d], "walls": [], "rooms": []}
                 for d in order]
        head = plans[0]
        uid = f"set:{track}:{WALL_TYPE}:{tag + ':' if tag else ''}{thick}"
        a = answers.get(uid)
        gh = hashlib.sha256(repr((uid, sorted(basis_of(pc) + _sig(pc) for pc, _d in shown), sorted(g["opts"]))).encode()
                            ).hexdigest()[:32]
        state = DISPUTED if fought else NOT_CONFIRMED if new else CONFIRMED
        callout: List[str] = []
        for side in dict.fromkeys("; ".join(of(pc)["sides"]) for pc, _d in fought):
            callout.append(f"{side}. These disagree, so nothing is counted as a type until it is settled: look at every "
                           "plan, then answer.")
        for old in dict.fromkeys(x for pc, _d in new for x in of(pc).get("stale") or []):
            callout.append(f"{old}, when these walls read differently. That answer is not counted: you are asked again.")
        by_set[track].append({
            "id": uid, "kind": WALL_TYPE, "name": f"{thick} in {tag} walls" if tag else f"{thick} in walls", "names": [],
            "tag": tag, "title": f"{thick} inch walls tagged {tag}" if tag else f"{thick} inch walls with no tag",
            "thickness_in": thick, "drawing": head["drawing"], "track": track, "page_id": head["page_id"],
            "page_number": head["page_number"], "file_id": head["file_id"], "file_hash": head["file_hash"],
            "sheet": head["sheet"], "sheet_title": head["sheet_title"], "floor": head["floor"], "floors": head["floors"],
            "typical": head["typical"], "pieces": head["pieces"], "walls": [], "plans": plans,
            "covered": sorted(_sig(pc) for pc, _d in shown), "basis": {_sig(pc): basis_of(pc) for pc, _d in shown},
            "windows": head.get("windows") or [], "columns": head.get("columns") or [], "rooms": [],
            "pt_per_in": head.get("pt_per_in") or 1.125, "callout": " ".join(callout),
            "options": dict(g["opts"] if tag else sorted(g["opts"].items())), "geometry_hash": gh, "rev": doc_rev(a),
            "lf": round(sum(pc["lf"] for pc, _d in shown), 2), "lf_unproven": 0.0, "shared_pieces": 0,
            # the same feet as the takeoff counts them: what moves on the order page when this is answered (`lf_now`), and
            # what moves when the apartments still to be confirmed are (`lf_waiting`); a plan for several floors counts
            # once for each, a plan whose floors are not known not at all
            "lf_now": round(sum(pc["lf"] * g["units"][d]["floor_n"] for pc, d in shown
                                if pc["id"] in g["units"][d]["counted_ids"]), 2),
            "lf_waiting": round(sum(pc["lf"] * g["units"][d]["floor_n"] for pc, d in shown
                                    if pc["id"] in g["units"][d]["open_ids"]), 2),
            "waiting_kinds": sorted({u["kind"] for u in units for pc in u["pieces"]
                                     if u["state"] not in (PROVEN, CONFIRMED)
                                     and any(pc["id"] == q["id"] and pc["id"] in g["units"][d]["open_ids"] for q, d in shown)}),
            "floor_wait": [g["units"][d]["sheet"] for d in order if not g["units"][d]["floor_n"]],
            "needs_answer": True, "answer": a,
            "stale": bool(a) and bool(new) and not fought and a.get("answer") != NOT_SURE,
            "state": state, "reason": "" if state == CONFIRMED else
            "the answers about the type of these walls disagree" if fought else
            "the type of these walls has not been answered"})
    out: List[Dict[str, Any]] = []
    for track in sorted(by_set):
        out += sorted(by_set[track], key=lambda q: (-q["lf"], q["id"]))       # (how many are asked: _ask_at_most)
    for q in out:
        q["covers"] = [_cover(q)]
        q["group"] = q["id"]
    return out


def _ask_at_most(qs: Sequence[Dict[str, Any]], units: Sequence[Dict[str, Any]], rows: Sequence[Dict[str, Any]],
                 layer_answers: Optional[Dict[str, Dict[str, Any]]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(the questions asked, [{id, kind, track, what, lf}] of those that are not). At most MAX_WALL_QUESTIONS per set, together with
    the layer questions of the set, which come first; a plan's floors before anything (all of its walls hang on them), then the most
    feet. An answered question stays on the list, and takes no other's place. What is not asked says so on the place itself."""
    if not qs:
        return [], []
    from lib import plan_layer_questions as lq
    beside: Dict[str, int] = defaultdict(int)
    if any(_p(r).get("source") != "unlayered" for r in rows):
        for u in lq._ranked(rows, layer_answers or {}, False)[0]:
            beside[str(u.get("track"))] += 1

    def feet(q: Dict[str, Any]) -> float:
        if q["kind"] == FLOORS:
            return float("inf")
        if q["kind"] == WALL_TYPE:
            return float(q["lf_now"] + q["lf_waiting"] or q["lf"])
        return float(q["lf_unproven"]) * (1 if _is_card(q) else max(1, sum(1 for c in q["covers"] if c["kind"] == q["kind"])))
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for q in qs:
        by[str(q["track"])].append(q)
    gone: Dict[str, float] = {}
    for track, mine in by.items():
        room, types = max(0, MAX_WALL_QUESTIONS - beside[track]), 0
        for n, q in enumerate(sorted(mine, key=lambda q: (-feet(q), q["id"]))):
            types += q["kind"] == WALL_TYPE
            if (n >= room or q["kind"] == WALL_TYPE and types > MAX_TYPE_QUESTIONS) \
                    and not (q.get("answer") or any(c.get("doc") for c in q["covers"])):
                gone[q["id"]] = round(feet(q), 2)
    for u in units:
        if u.get("group") in gone and u["state"] == NOT_CONFIRMED:
            u.update({"reason": WALLS_NOT_ASKED, "not_asked": True})
    left = []
    for q in sorted((q for q in qs if q["id"] in gone), key=lambda q: (-gone[q["id"]], q["id"])):
        q["not_asked"] = True
        left.append({"id": q["id"], "kind": q["kind"], "track": str(q["track"]), "lf": None if q["kind"] == FLOORS else gone[q["id"]],
                     "what": f"{q['title']} on {q['sheet']}"})
    return [q for q in qs if q["id"] not in gone], left


def questions(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]],
              layer_answers: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Every unit of every traced drawing with its state, and the questions to ask.

    -> {"units": [...], "questions": [...biggest first], "drawings": n}. A unit: {id, kind, name, state,
    walls (row ids), lf, lf_unproven, geometry_hash, drawing, floors, ...}. Only a unit with an unproven wall is
    ASKED (a unit whose walls are all proven already is state `proven` and has no question), and a set is asked
    MAX_WALL_QUESTIONS at most: `not_asked` names the others with their feet."""
    units: List[Dict[str, Any]] = []
    asked_floors: List[Dict[str, Any]] = []
    read: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]] = []
    for d in drawings([r for r in rows if _p(r).get("source") == "unlayered" or _p(r).get("kind") == "oracle_proof"]):
        us = units_of(d)
        fq = floors_question(d, unique_pieces(us), answers) if us else None
        if fq is not None:
            d["floors"] = fq["floors"]
            fq["covers"] = [_cover(fq)]
            fq["group"] = fq["id"]
            asked_floors.append(fq)
        read.append((d, us))
        for u in us:
            u.update({"id": f"{d['key']}:{u['kind']}:{u['name']}", "track": d["track"], "floors": u["floors"] if u["kind"] == APARTMENT else d["floors"]})
    elsewhere: List[Dict[str, Any]] = []
    carried = _carried_answers([u for _d, us in read for u in us], answers, elsewhere)
    out_of: Dict[str, Dict[str, Dict[str, Any]]] = {}               # drawing -> the pieces a person took out
    marked: Dict[str, Dict[str, List[str]]] = defaultdict(lambda: defaultdict(list))        # drawing -> the pieces in doubt, and why
    for d, us in read:
        everywhere, lines = unique_pieces(us), {}
        gone: Dict[str, Dict[str, Any]] = {}
        for u in us:
            lines[u["id"]] = _lines_out((carried.get(u["id"]) or {}).get("not_walls") or [], everywhere)
            gone.update({i: {**e, "place": u["id"]} for i, e in lines[u["id"]].items()})
        for u in us:
            u["lines_open"] = _lines_open((carried.get(u["id"]) or {}).get("not_walls") or [], everywhere, gone)
            for o in u["lines_open"]:
                for i in o["ids"]:
                    marked[d["key"]][i].append(line_words(o))
        out_of[d["key"]] = gone
        for u in us:
            # A LINE TAKEN OUT IS IN NO QUESTION AND NO TOTAL, whoever's wall it was: it stays on the pictures, crossed out
            mine = [pc for pc in u["pieces"] if pc["id"] in gone]
            uid, whole, pcs = u["id"], u["pieces"], [pc for pc in u["pieces"] if pc["id"] not in gone]
            left = {pc["row"] for pc in pcs}
            ws = [w for w in u["walls"] if not mine or str(w.get("_id") or w.get("id") or "") in left]
            seen = {geometry_hash(pcs)}
            # (an answer holds that was given while a line taken out since was still in the picture: it only lost that line)
            for n in range(len(mine)):
                late = {pc["id"] for pc in sorted(mine, key=lambda pc: _when_key({"answered_at": gone[pc["id"]].get("said_at")}))[n:]}
                seen.add(geometry_hash([pc for pc in whole if pc["id"] not in gone or pc["id"] in late]))
            lf = sum(pc["lf"] for pc in pcs)
            lf_un = sum(pc["lf"] for pc in pcs if _unproven(pc) and not pc.get("strip_of"))       # (a strip on another wall is counted by no answer)
            share = sum(pc["lf"] / pc["n_units"] for pc in pcs)
            gh, floors = geometry_hash(pcs), u["floors"]
            title = f"apartment {u['name']}" if u["kind"] == APARTMENT else "the corridor, stairs and outer walls"
            rec = {"id": uid, "kind": u["kind"], "name": u["name"], "names": u["names"], "title": title,
                   "drawing": d["key"], "page_id": d["page_id"], "page_number": d["page_number"], "file_id": d["file_id"],
                   "file_hash": d["file_hash"], "sheet": d["sheet_number"], "sheet_title": d["sheet_title"], "track": d["track"],
                   "floor": d["floor"], "floors": floors, "typical": len(floors) > 1,
                   "wall_ids": [str(w.get("_id") or "") for w in ws], "walls": ws, "pieces": pcs, "geometry_hash": gh,
                   # (an answer given when the picture also drew the walls seen through a doorway holds: it only lost what the apartments have)
                   "hashes": seen | ({geometry_hash(pcs + u["through_a_door"])} if u.get("through_a_door") else set()),
                   "out_pieces": mine, "not_walls": (carried.get(uid) or {}).get("not_walls") or [], "lines_open": u["lines_open"], "carried_from": (carried.get(uid) or {}).get("carried_from") or [],
                   "taken_out": [{**e, "piece": i} for i, e in lines[uid].items()],
                   "rooms": u.get("rooms") or [], "windows": list(d.get("windows") or []) + list(d.get("window_openings") or []), "columns": d.get("columns") or [],
                   "pt_per_in": d.get("pt_per_in") or 1.125, "excluded": d.get("excluded") or [],
                   "lf": round(lf, 2), "lf_unproven": round(lf_un, 2), "share": round(share, 2),
                   "shared_pieces": sum(1 for pc in pcs if pc["n_units"] > 1), "needs_answer": lf_un > 0,
                   "proof": sorted((pc["id"], str(pc.get("status") or ""), str(pc.get("proof_by") or "")) for pc in pcs)}
            units.append(rec)
    on_plan: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(OrderedDict)
    for rec in units:
        if rec["id"] in carried:
            carried[rec["id"]] = _with_places(rec, carried[rec["id"]])
        rec.update(state_of(rec, carried))
        rec["rev"] = doc_rev(answers.get(rec["id"]))
        for pc in rec["pieces"]:
            on_plan[rec["drawing"]].setdefault(pc["id"], pc)
    for rec in units:
        rec["noes"] = [{"no": w["no"], **mark_places(rec, w["no"], list(on_plan[rec["drawing"]].values()))} for w in rec["open_words"] if w.get("no")]
        for got in rec["noes"]:
            for i in got.pop("marked"):
                marked[rec["drawing"]][i].append(f"{said_no(got['no'])}, and marked a place at this wall")
        if rec["noes"]:                                        # (the newest speaks for the place; the rings are everybody's)
            rec.update({k: v for k, v in rec["noes"][-1].items() if k != "no"})
            rec.update({k: [p for got in rec["noes"] for p in got[k]] for k in ("rings", "open_places")})
    qs = group_questions(units)
    # WHAT THE ORDER PAGE COUNTS NOW of each drawing's pieces, and how many floors it counts them for (none, where the
    # title and the reading of the sheet name no floor in common): a type question asks in exactly these feet
    doubt = {q["drawing"] for q in asked_floors if q["chosen"] is None and not q["floors"]}
    for d in drawings([r for r in rows if _p(r).get("source") == "unlayered" or _p(r).get("kind") == "oracle_proof"]):
        fq = next((q for q in asked_floors if q["drawing"] == d["key"]), None)
        mine = [u for u in units if u["drawing"] == d["key"]]
        d.update({"taken_out": out_of.get(d["key"]) or {}, "marked": marked.get(d["key"]) or {}})
        counted, left_open, _out = _classify(d, mine, {})
        n = 0 if d["key"] in doubt else len(fq["floors"] if fq else d["floors"]) or 1
        for u in mine:
            u.update({"floor_n": n, "counted_ids": {e["id"] for e in counted}, "open_ids": {e["id"] for e in left_open}})
    typed = type_questions(units, answers)
    asked, not_asked = _ask_at_most(asked_floors + qs + typed, units, rows, layer_answers)
    return {"units": units, "questions": asked, "not_asked": not_asked, "floor_questions": asked_floors, "type_questions": typed,
            "drawings": len({u["drawing"] for u in units}), "taken_out": out_of, "marked": marked, "elsewhere": elsewhere}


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


def last_verdict(a: Optional[Dict[str, Any]]) -> Optional[str]:
    """The newest yes or no a place was ever given (its history included), or None."""
    for e in [a] + list(reversed((a or {}).get("history") or [])):
        if e and e.get("answer") in (YES, NO):
            return e["answer"]
    return None


def _held(u: Dict[str, Any]) -> bool:
    """A "no", or any other word nobody has answered on this place's own picture since (its walls changed, or "not sure" came after):
    no answer given on another place's picture is written over it."""
    return u.get("state") not in (CONFIRMED, MISSING, PROVEN) and (last_verdict(u.get("answer")) == NO or bool(u.get("open_words")))


def _situation(u: Dict[str, Any]) -> str:
    """Which places one answer may cover: those that stand the same way."""
    st = u.get("state")
    if st in (DISPUTED, MISSING, CONFIRMED):
        return st
    if u.get("no_done"):                                       # its No is settled: the wall it was about is out
        return f"out:{u['id']}"
    return f"held:{u['id']}" if _held(u) else "open"


def _cover(u: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": u["id"], "kind": u["kind"], "name": u["name"], "names": u["names"], "floors": u["floors"], "sheet": u["sheet"],
            "geometry_hash": u["geometry_hash"], "state": u["state"], "rev": u.get("rev", 0),
            "walls": sorted(pc["id"] for pc in u["pieces"]), "lf": u.get("lf"), "doc": u.get("answer"), "stale": u.get("stale"),
            "proof": u.get("proof"), "no_stands": bool(u.get("no_stands")), "lf_unproven": u.get("lf_unproven"),
            "open_places": u.get("open_places") or [], "rings": u.get("rings") or [], "read_anew": bool(u.get("read_anew")), "doubt": u.get("doubt") or "",
            "not_walls": u.get("not_walls") or [], "lines_open": u.get("lines_open") or [], "out_n": len(u.get("taken_out") or []),
            "noes": u.get("noes") or [], "carried_from": u.get("carried_from") or [],
            "crossed_out": sorted(wall_key(pc) for pc in u.get("out_pieces") or [])}


def group_questions(units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The questions to ask. A unit that needs an answer is asked on its own, except that identical apartments (same
    printed rooms, same traced walls within GROUP_TOL_IN) that stand the same way are ONE question: its `covers` lists
    every place it answers, and its picture draws each of them (panels()). Identical apartments answered yes AND no are
    DISPUTED: one question showing all of them. A "no" (current or held) is never covered by another place's question.
    Every covered unit gets `group` = the question's id. Biggest first."""
    need = [u for u in units if u["needs_answer"]]
    for u in need:
        u["covers"] = [_cover(u)]
        u["group"] = u["id"]
    clusters: List[List[Dict[str, Any]]] = []
    keys: List[Tuple[Any, ...]] = []
    geos: List[Any] = []
    # AN ANSWER IS ABOUT ONE SET OF DRAWINGS: places of the filed and the latest set are never one question, unless both
    # were read from the very same file and page
    of_page: Dict[tuple, set] = defaultdict(set)
    for u in need:
        of_page[(u.get("file_hash"), u.get("page_number"))].add(u.get("track"))

    def set_of(u):
        page = (u.get("file_hash"), u.get("page_number"))
        return page if all(page) and len(of_page[page]) > 1 else u.get("track")
    for u in sorted((x for x in need if x["kind"] == APARTMENT), key=lambda x: x["id"]):
        tol = GROUP_TOL_IN * float(u.get("pt_per_in") or 1.125)
        key = (_rooms_sig(u), u["pt_per_in"], set_of(u))
        geo = _geometry_of(u)
        for g, gk, gg in zip(clusters, keys, geos):
            # no printed rooms to compare = no evidence the two apartments are the same place: never grouped
            if key[0] and gk == key and same_walls(gg, geo, tol):
                g.append(u)
                break
        else:
            clusters.append([u])
            keys.append(key)
            geos.append(geo)
    qs: List[Dict[str, Any]] = [u for u in need if u["kind"] != APARTMENT]
    for cl in clusters:
        if {CONFIRMED, MISSING} <= {m["state"] for m in cl}:
            for m in cl:                                       # COUNT NEITHER until somebody settles it
                m["state"], m["reason"] = DISPUTED, "; ".join([REASON[DISPUTED], *_texts(m["open_words"])])
        by: "OrderedDict[str, List[Dict[str, Any]]]" = OrderedDict()
        for m in cl:
            by.setdefault(_situation(m), []).append(m)
        for g in by.values():
            rep_ = next((m for m in g if not m.get("answer")), g[0])
            rep_["covers"] = [_cover(m) for m in g]
            for m in g:
                m["group"] = rep_["id"]
            rep_["tolerance_in"] = GROUP_TOL_IN
            # an identical apartment asked on its own because it stands another way: the question names it
            rep_["twins"] = [_cover(m) for m in cl if m not in g]
            qs.append(rep_)
    # ONE SPOT, ONE QUESTION: a wall in doubt that stands between an apartment and the corridor is in both units. One
    # question covers both ONLY when every wall of the other place is blue in the host's picture: a yes covers exactly
    # what it draws. Otherwise each is asked.
    def _blue(q):
        return {i for c in q["covers"] for i in c["walls"]} if q.get("covers") else set()
    for c in [x for x in qs if x["kind"] != APARTMENT]:
        mine = {pc["id"] for pc in c["pieces"]}
        how = _situation(c)
        same = [q for q in qs if q is not c and q["kind"] == APARTMENT and q["drawing"] == c["drawing"] and _situation(q) == how
                and how != DISPUTED]
        host = next((q for q in same if mine and mine <= _blue(q)), None)
        if host is not None:
            host["covers"].append(c["covers"][0])
            c["group"] = host["id"]
            qs.remove(c)
            continue
        host = next((q for q in same if len(q["covers"]) == 1 and _blue(q) and _blue(q) <= mine), None)
        if host is not None:               # the corridor's picture draws every wall of the apartment: it is the host
            qs.remove(host)
            for m in host["covers"]:
                c["covers"].append(m)
            for g in units:
                if g.get("group") == host["id"]:
                    g["group"] = c["id"]
    return sorted(_one_card(qs, units, set_of), key=lambda u: (-u["lf_unproven"], u["id"]))


def _one_card(qs: Sequence[Dict[str, Any]], units: Sequence[Dict[str, Any]], set_of: Any) -> List[Dict[str, Any]]:
    """`qs` with the corridor, stairs and outer walls of ONE SET as one question (2026-12-31: never floor by floor): every plan still to
    be looked at is a picture of it (`plans`), the ones with a marked place that still has no wall first. The plans a person confirmed are
    one question too, so the answer can be seen and changed; a No about today's picture is that plan's own."""
    by: "OrderedDict[tuple, List[Dict[str, Any]]]" = OrderedDict()
    for q in sorted((q for q in qs if q["kind"] == CORE), key=lambda q: (q.get("page_number") or 0, q["id"])):
        how = q["state"] if q["state"] == CONFIRMED else q["id"] if q["state"] == MISSING or q.get("no_done") else "open"
        by.setdefault((set_of(q), how), []).append(q)
    out = [q for q in qs if q["kind"] != CORE]
    for (_set, how), mine in by.items():
        if len(mine) == 1:
            out += mine
            continue
        head = mine[0]
        plans = sorted(mine, key=lambda q: (not q.get("open_places"), not q.get("no_stands"), q.get("page_number") or 0, q["id"]))
        unsure = all((q.get("answer") or {}).get("answer") == NOT_SURE and not q["stale"] for q in mine)
        card = {**head, "plans": plans, "covers": [c for q in mine for c in q["covers"]], "stale": False, "taken_out": [],
                "geometry_hash": hashlib.sha256(repr([(q["id"], q["geometry_hash"]) for q in mine]).encode()).hexdigest()[:32],
                "lf": round(sum(q["lf"] for q in mine), 2), "lf_unproven": round(sum(q["lf_unproven"] for q in mine), 2),
                "shared_pieces": sum(q["shared_pieces"] for q in mine), "no_stands": any(q.get("no_stands") for q in mine),
                "state": how if how == CONFIRMED else NOT_CONFIRMED, "reason": "" if how == CONFIRMED else REASON[NOT_CONFIRMED],
                "answer": head.get("answer") if how == CONFIRMED or unsure else None}
        for u in units:
            if any(u.get("group") == q["id"] for q in mine):
                u["group"] = card["id"]
        out.append(card)
    return out


def panels(q: Dict[str, Any], units: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The units a question's picture draws in blue, one panel each: every place the answer covers, leaving out a
    place whose every wall is already blue in an earlier panel. `q` is a unit that hosts a question."""
    by_id = {u["id"]: u for u in units}
    first = q["id"]
    cov = sorted((c["id"] for c in q.get("covers") or [{"id": first}]), key=lambda i: i != first)
    out: List[Dict[str, Any]] = []
    blue: set = set()
    for cid in cov:
        u = by_id.get(cid)
        if u is None:
            continue
        ids = {pc["id"] for pc in u["pieces"]}
        if out and ids <= blue:
            continue
        out.append(u)
        blue |= ids
    return out


def picture_hash(q: Dict[str, Any]) -> str:
    """Changes when the picture would: which places it draws and their walls."""
    return hashlib.sha1(repr([(c["id"], c["geometry_hash"]) + tuple(c[k] for k in ("rings", "crossed_out") if c.get(k))
                              for c in q.get("covers") or []] or [q["geometry_hash"]]).encode()).hexdigest()[:16]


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
    since changed (`stale`). `no_stands`: the drawings read every wall here, all of them count, and a person's No stands:
    missing when it was said of this very picture, else disputed - somebody has to look once more. A No whose every mark is a line that
    isn't a wall is done with once those lines are out (`no_done`: the question stays on the list, so that a line can be put back).
    `open_words`: what nobody has answered (open_words): with any, the place is not settled, whatever else holds; `walls_said`: its walls count all the
    same, by the Yes they were given. `doubt`: why the walls that count here can be too many as well as too few, or ""."""
    a = answers.get(u["id"])
    hashes = u.get("hashes") or {u["geometry_hash"]}
    same = bool(a) and a.get("geometry_hash") in hashes
    words = open_words(a, u.get("lines_open") or [])
    noes, lines, texts = [w["no"] for w in words if w.get("no")], [w for w in words if w.get("line")], _texts(words)
    more = {"open_words": words, "doubt": "; ".join(_texts(w for w in words if w["unsure"])),
            "read_anew": bool(noes) and noes[-1].get("geometry_hash") not in hashes}
    if not u["needs_answer"]:
        if words:
            # (a line taken out under an old No leaves its other places to be looked at)
            seen = noes and not lines and same and a.get("answer") == NO and a.get("lf_unproven") == 0 and (noes[-1] is a or all(meaning(no) for no in noes))
            return {"state": MISSING if seen else DISPUTED, "reason": "; ".join(texts + ([READ_ANEW] if more["read_anew"] else [])), "answer": a,
                    "stale": False, "no_stands": True, "needs_answer": True, **more}
        if _said_no(a) and a.get("answer") == YES and same:
            return {"state": CONFIRMED, "reason": "", "answer": a, "stale": False, "needs_answer": True, **more}
        done = bool(u.get("taken_out"))
        return {"state": PROVEN, "reason": paint_text(u), "answer": a if _said_no(a) else None, "stale": False, "needs_answer": done, "no_done": done, **more}
    if same:
        if a.get("answer") == YES and words:
            return {"state": DISPUTED, "reason": "; ".join(texts), "answer": a, "stale": False, "no_stands": True, "walls_said": True, **more}
        if a.get("answer") == YES:
            return {"state": CONFIRMED, "reason": "", "answer": a, "stale": False, **more}
        if a.get("answer") == NO and noes:
            return {"state": MISSING, "reason": "; ".join(texts), "answer": a, "stale": False, **more}
        return {"state": NOT_CONFIRMED, "reason": "; ".join(texts + [REASON[NOT_CONFIRMED]]), "answer": a, "stale": False, **more}
    return {"state": NOT_CONFIRMED, "reason": "; ".join(texts + ["the drawings were read again and these walls changed since the last answer"
                                                                  if a else REASON[NOT_CONFIRMED]]),
            "answer": a, "stale": bool(a), **more}


# ── the words a person reads ────────────────────────────────────────────────

def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _ft(lf: float) -> str:
    return f"{max(lf, 1) if lf > 0 else 0:,.0f} ft"


def _how_many(u: Dict[str, Any]) -> str:
    """"300 ft now, 240 ft more when their apartments are confirmed, on 5 floor plans": what one answer to a type
    question is for, in the feet the order page moves."""
    who = {(APARTMENT,): "their apartments are", (CORE,): "the corridor, stairs and outer walls are"}.get(
        tuple(u["waiting_kinds"]), "their apartments and the corridor walls are")
    now, more = u["lf_now"], u["lf_waiting"]
    said = (f"{_ft(now)} now, {_ft(more)} more when {who} confirmed," if now and more else
            f"{_ft(more)} when {who} confirmed," if more else _ft(now))
    sheets = list(dict.fromkeys(str(x or "a sheet") for x in u.get("floor_wait") or []))
    if not sheets:
        return f"{said} on {_plural(len(u['plans']), 'floor plan')}"
    wait = f"{' and '.join(sheets)} wait{'s' if len(sheets) == 1 else ''} for {'its' if len(sheets) == 1 else 'their'} floors"
    counted = len(u["plans"]) - len(u["floor_wait"])            # a plan waiting is not among the plans the feet are on
    return f"{said} on {_plural(counted, 'floor plan')}; {wait}" if counted > 0 else wait


def _floor_wait(u: Dict[str, Any]) -> str:
    """The plans whose floors are not known: their walls are in none of the feet asked."""
    sheets = list(dict.fromkeys(str(x or "a sheet") for x in u.get("floor_wait") or []))
    if not sheets:
        return ""
    one = len(sheets) == 1
    return (f"The plan{'' if one else 's'} on {' and '.join(sheets)} wait{'s' if one else ''} for {'its' if one else 'their'} "
            f"floors: {'its' if one else 'their'} walls are not in these feet.")


def question_words(u: Dict[str, Any]) -> Dict[str, str]:
    if u["kind"] == WALL_TYPE and u.get("tag"):
        n = len(u["options"])
        return {"question": f"{u['thickness_in']} in walls tagged {u['tag']}: {_how_many(u)}. The legend uses "
                            f"{u['tag']} for { {2: 'two', 3: 'three', 4: 'four'}.get(n, n)} walls. Which are they?",
                "where": f"{u['sheet'] or 'The sheet'}: {u['sheet_title'] or ''}".strip(),
                "help": "The walls in blue carry this tag, and none of the legend's walls of this tag is drawn this thick with "
                        "this fill. Look at every plan: your answer is for all of these walls."}
    if u["kind"] == WALL_TYPE:
        return {"question": f"{u['thickness_in']} in walls with no tag: {_how_many(u)}. What type are they?",
                "where": f"{u['sheet'] or 'The sheet'}: {u['sheet_title'] or ''}".strip(),
                "help": "The walls in blue are this thick and carry no tag. There is a picture of every plan they are on: look "
                        "at each. Your answer is for all of them. If they are not all one type, press They are different "
                        "types."}
    if u["kind"] == FLOORS:
        return {"question": f"Which floors is the plan in the picture for? Its title says {_floor_words(u['title_list'])}; the "
                            f"reading of the sheet says {_floor_words(u['stamped_list'])}.",
                "where": f"{u['sheet'] or 'The sheet'}: {u['sheet_title'] or ''}".strip(),
                "help": "The walls on this plan are counted once for every floor it is for. Open the sheet's title and pick. "
                        "If neither is right, press Not sure."}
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
    if _is_card(u):
        return _card_question(u, number, of)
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
    if u["kind"] == WALL_TYPE:
        said = a if a and not u["stale"] else None
        opts = u["options"]
        return {"kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
                "picture_hash": picture_hash(u), "disputed": st == DISPUTED, "name": u["name"], "unit": u["kind"],
                "title": u["title"], **({"callout": " ".join(x for x in (u.get("callout"), _floor_wait(u)) if x)}
                                        if u.get("callout") or u.get("floor_wait") else {}),
                "plans": [{"n": n, "sheet": p["sheet"], "name": floor_name(p["floors"], p["floor"], p["sheet_title"]),
                           "walls": len(p["pieces"])} for n, p in enumerate(u["plans"])],
                "floors": u["floors"], "typical": u["typical"], "thickness_in": u["thickness_in"],
                "covers": [{"id": u["id"], "kind": u["kind"], "name": u["name"], "floors": u["floors"], "sheet": u["sheet"],
                            "state": st}],
                "sheet": u["sheet"], "lf": u["lf"], "lf_unproven": 0.0, "geometry_hash": u["geometry_hash"],
                "rev": int(u.get("rev") or 0), "evidence_hash": evidence_hash(u), **w,
                "choices": [{"value": t, "text": s if "|" in t else
                             f"All of them are {t}" + (f": {w}" if (w := entry_words(t, s)) else "")} for t, s in opts.items()],
                "prefill": next(iter(opts)) if len(opts) == 1 else None,
                "buttons": {YES: "", NO: "They are different types", NOT_SURE: BUTTONS[NOT_SURE]},
                "finishes": (f"The blue walls, with the others like them, are {u['lf']:,.0f} ft on the drawings."
                             + (f" In the building{', leaving out the plans that wait for their floors,' if u['floor_wait'] else ''} "
                                f"that is {u['lf_now'] + u['lf_waiting']:,.0f} ft: a plan for several floors counts once for each."
                                if abs(u["lf_now"] + u["lf_waiting"] - u["lf"]) >= 0.5 else "")
                             + " Your pick is the type they are counted as."),
                "choice": said.get("choice") if said else None,
                "answer": (said.get("answer") if said and (st == CONFIRMED or said.get("answer") == NOT_SURE) else None),
                "state": st, "reason": u["reason"], "stale": u["stale"],
                "answered_by": str(said.get("answered_by_name") or "") if said else "",
                "provenance": provenance(said) if said else ""}
    callout = " ".join(earlier_words(u))
    return {**({"callout": callout} if callout else {}), **({"taken_out": _lines_said(u)} if u.get("taken_out") or u.get("lines_open") else {}),
            "kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
            "picture_hash": picture_hash(u), "disputed": st == DISPUTED,
            "name": u["name"], "unit": u["kind"], "title": u["title"], "floors": u["floors"], "typical": u["typical"],
            "covers": [{"id": c["id"], "kind": c.get("kind"), "name": c["name"], "floors": c["floors"], "sheet": c["sheet"], "state": c["state"]} for c in cov],
            "sheet": u["sheet"], "lf": u["lf"], "lf_unproven": u["lf_unproven"], "geometry_hash": u["geometry_hash"],
            "rev": int(u.get("rev") or 0), "evidence_hash": evidence_hash(u),
            **w, "buttons": ({YES: _floor_words(u["title_list"]).capitalize(), NO: _floor_words(u["stamped_list"]).capitalize(),
                              NOT_SURE: BUTTONS[NOT_SURE]} if u["kind"] == FLOORS else dict(BUTTONS)),
            "finishes": ("Your pick is the number of floors these walls are counted for." if u["kind"] == FLOORS else
                         f"The blue lines add up to {u['lf']:,.0f} ft of wall, and that length is in the takeoff." if u.get("no_done") else
                         f"The blue lines add up to {u['lf']:.0f} ft of wall. Yes puts that length in the takeoff"
                         + (" (a wall shared with a neighbouring apartment counts once)." if u.get("shared_pieces") else ".")),
            "answer": ((a.get("answer") if st == CONFIRMED else NOT_SURE if (a and a.get("answer") == NOT_SURE and not u["stale"])
                        else None) if u["kind"] == FLOORS else
                       YES if st == CONFIRMED else NO if st == MISSING or u.get("no_done") else
                       NOT_SURE if (a and a.get("answer") == NOT_SURE and not u["stale"]) else None),
            "state": st, "reason": u["reason"], "stale": u["stale"],
            "answered_by": str(a.get("answered_by_name") or "") if a and not u["stale"] else "",
            "provenance": provenance(a) if a and not u["stale"] else ""}


def _said(a: Dict[str, Any]) -> str:
    word = {YES: "Yes", NO: "No", NOT_SURE: "Not sure"}.get(a.get("answer"), str(a.get("answer")))
    about = f" about apartment {a['about']}" if a.get("about") and a.get("about") != "core" else ""
    return f"{a.get('answered_by_name')} ({role_name(a.get('answered_by_role'))}) said {word} on {_when(a.get('answered_at'))}{about}"


def _lines_said(u: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The lines a person took out of this place, as the screen lists them, each with its "Put it back"."""
    return [{"key": removal_id(e), "place": link_id(u["id"]), "lf": round(float(e["lf"]), 2), "type": e["type"], "sheet": e.get("sheet"),
             "by": str(e.get("said_by_name") or ""), "on": _when(e.get("said_at")),
             "text": f"{float(e['lf']):,.1f} ft, {e['type']}: taken out, not a wall. {e.get('said_by_name') or 'A person'}, {_when(e.get('said_at')).split(',')[0]}"
                     + ("" if how is None else f"; {_LINE_SAYS[how]}"), **({} if how is None else {"open": True})}
            for e, how in [(e, None) for e in u.get("taken_out") or []] + [(o["entry"], o["how"]) for o in u.get("lines_open") or []]]


_LINE_SAYS = {OTHERWISE: "read differently now", MOVED: "the plan moved since, so please look again", NOT_FOUND: "not found in this reading"}


def places_words(u: Dict[str, Any]) -> str:
    """What stands now at the places marked with a No (one of a place's `noes`), in no more than is known: a wall near a place is not yet the one that
    was missing, and a place with a wall at it is never said to have none. "" when none was marked."""
    n = int(u.get("places_marked") or 0)
    if not n:
        return ""
    if not u.get("places_known"):
        return f" {_plural(n, 'place')} {'was' if n == 1 else 'were'} marked then, on another picture: look at the whole plan."
    got, off = u.get("marks") or {}, f"within about {float(u.get('reach_ft') or 0):g} ft of"
    asked = not meaning(u["no"])                       # nobody knows what the marks said

    def at(k: int) -> str:
        return "the place marked then" if n == 1 else f"each of the {n} places marked then" if k == n else f"{k} of the {n} places marked then"
    look = " Look whether it is the one that was missing."
    out = []
    if got.get(SINCE):
        out.append(f"A wall was read since {off} {at(got[SINCE])}.{look}")
    if got.get(THERE):
        out.append(f"There is a wall in the list {off} {at(got[THERE])}.{look}")
    if asked and got.get(STOOD):
        k = got[STOOD]
        out.append(f"{_cap(at(k))} {'is' if n == 1 or k in (1, n) else 'are'} at a wall that was in the list then. Look whether that line is a wall.")
    if asked and got.get(NONE):
        out.append(f"No wall is read {off} {at(got[NONE])}: see the ring{'' if got[NONE] == 1 else 's'}.")
    if not asked and got.get(STOOD):
        out.append(f"There is a wall in the list {off} {at(got[STOOD])}: is it the wrong one?")
    still = 0 if asked else got.get(NONE, 0)
    if still:
        out.append(f"{_cap(at(still))} still {'has' if n == 1 or still in (1, n) else 'have'} no wall: see the ring{'' if still == 1 else 's'}.")
    return "".join(f" {x}" for x in out)


def _noes_words(u: Dict[str, Any], head: Any) -> str:
    """Every open No of a place, `head`(No) and what stands at its marks now."""
    return " ".join(OrderedDict.fromkeys(f"{head(got['no'])}.{places_words(got)}" for got in u.get("noes") or []))


def plan_words(u: Dict[str, Any]) -> str:
    """What a person should know of one plan of the card, in a line."""
    a, noes = u.get("answer"), u.get("noes") or []
    other = "".join(f" {_cap(x)}." for x in _texts(w for w in u.get("open_words") or [] if w.get("line")))
    rest = f" {_ft(u['lf_unproven'])} here is not proven by the drawing." if u["lf_unproven"] >= 0.5 else ""
    if u["state"] == CONFIRMED:
        return f"{_said(a)}."
    if noes:
        def head(no):
            who, day = no.get("answered_by_name") or "A person", _when(no.get("answered_at")).split(",")[0]
            return f"{who} said on {day} that {_NO_SAYS[meaning(no)]}"
        if len(noes) == 1 and noes[0].get("places_marked") and not noes[0].get("places_known"):
            return f"{head(noes[0]['no'])}, and marked {_plural(int(noes[0]['places_marked']), 'place')} on an older picture: look at the whole plan.{other}"
        told = _noes_words(u, head)
        return f"{told}{f' {_cap(READ_ANEW)}.' if u.get('read_anew') and not any(got.get('places_marked') for got in noes) else ''}{other}"
    if other:
        return other.strip() + rest
    if a and a.get("answer") == NO and meaning(a) == NOT_A_WALL:
        return f"{_who(a)} said on {_when(a.get('answered_at')).split(',')[0]} which line isn't a wall.{rest}"
    if a and u["stale"]:
        return f"{_said(a)}. These walls changed since."
    return rest.strip()


def _card_question(u: Dict[str, Any], number: int, of: int) -> Dict[str, Any]:
    """The one card about the corridor, stairs and outer walls of a set: a picture for every plan, one answer."""
    n, st, a = len(u["plans"]), u["state"], u.get("answer")
    rest = u["lf"] - u["lf_unproven"]
    said = list(dict.fromkeys(provenance(p["answer"]) for p in u["plans"] if p.get("answer"))) if st == CONFIRMED else [provenance(a)] if a else []
    return {"kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
            "picture_hash": picture_hash(u), "disputed": False, "name": u["name"], "unit": u["kind"], "title": u["title"],
            "floors": sorted({f for p in u["plans"] for f in p["floors"]}), "typical": False, "sheet": u["sheet"], "lf": u["lf"],
            "lf_unproven": u["lf_unproven"], "geometry_hash": u["geometry_hash"], "rev": int(u.get("rev") or 0), "evidence_hash": evidence_hash(u),
            "covers": [{"id": c["id"], "kind": c.get("kind"), "name": c["name"], "floors": c["floors"], "sheet": c["sheet"], "state": c["state"]}
                       for c in u["covers"]],
            "plans": [{"n": i, "key": p["drawing"], "sheet": p["sheet"], "name": floor_name(p["floors"], p["floor"], p["sheet_title"]),
                       "walls": len(p["pieces"]), "say": plan_words(p), "open_places": len(p.get("open_places") or []),
                       "picture": picture_hash(p), "floors": list(p["floors"]),
                       **({"taken_out": _lines_said(p)} if p.get("taken_out") or p.get("lines_open") else {})}
                      for i, p in enumerate(u["plans"])],
            "question": f"Do the blue lines cover every wall of the corridor, stairs and outside, on all {n} plans?",
            "where": "One picture for each plan",
            "help": ("There is a picture of every plan: look at each. The corridor, the stair and elevator walls and the outside walls should "
                     "have a blue line. Light blue walls are counted with an apartment, grey ones are asked with theirs. One Yes is for all "
                     "of these plans. If one of them isn't right, press No, turn to that plan and tap the place."),
            "buttons": {YES: f"Yes, on all {n} plans", NO: "No, one of them isn't right", NOT_SURE: BUTTONS[NOT_SURE]},
            "finishes": (f"The blue lines on these plans add up to {u['lf']:,.0f} ft of wall. "
                         + (f"{rest:,.0f} ft of it is counted already" if rest >= 0.5 else "None of it is counted yet")
                         + (f"; Yes adds the other {u['lf_unproven']:,.0f} ft." if u["lf_unproven"] >= 0.5 else "; Yes makes it final.")),
            "answer": YES if st == CONFIRMED else NOT_SURE if a else None, "state": st, "reason": u["reason"], "stale": False,
            "answered_by": str((a or {}).get("answered_by_name") or ""), "provenance": provenance(a) if len(said) == 1 else "; ".join(said)}


def earlier_words(u: Dict[str, Any]) -> List[str]:
    """What a person must see before answering: who already said what about the places this question covers (and about
    an identical apartment asked apart)."""
    out: List[str] = []
    cov = u.get("covers") or [_cover(u)]
    if u.get("kind") == FLOORS:
        a = u.get("answer")
        return [f"{_who(a)} picked {_floor_words(a.get('floors_picked') or [])} on {_when(a.get('answered_at'))}."] \
            if a and a.get("floors_picked") else []
    for c in cov:
        a = c.get("doc")
        if not a:
            continue
        where = f"{'Apartment ' + c['name'] if c['kind'] == APARTMENT else 'The corridor and outer walls'}: "
        otherwise = "".join(f" {_cap(line_words(o))}." for o in c.get("lines_open") or [])
        noes = c.get("noes") or []

        def head(no):
            return f"{_said(no)}: {_NO_SAYS[meaning(no)]}"
        # (the same said twice by one person on one day is said once)
        before = [f"Before that, {x}." for x in OrderedDict.fromkeys(head(got["no"]) for got in noes) if a.get("answer") != NO or x != head(a)]
        if c.get("no_stands") and c["state"] != MISSING:
            read = f" {_cap(READ_ANEW)}, and it counts them." if c.get("read_anew") else " The app counts the walls it reads here."
            told = " ".join(OrderedDict.fromkeys(f"{head(got['no'])}." for got in noes))
            out.append(where + (told + otherwise + read + ("".join(places_words(got) for got in noes) if c["id"] == u["id"] else "")).strip()
                       + (" The floor is not settled until somebody looks once more." if c.get("doubt") else
                          " The floor stays \"at least\" until somebody looks once more."))
            continue
        if a.get("answer") == NO and meaning(a) == NOT_A_WALL:
            n = int(c.get("out_n") or 0)
            out.append(f"{where}{_said(a)}: " + (f"{_plural(n, 'line')} {'is' if n == 1 else 'are'} no wall, and out of the total."
                                                 if n else "a line isn't a wall." if otherwise else "a line isn't a wall. It was put back since.")
                       + "".join(f" {x}" for x in before) + otherwise)
            continue
        if c.get("stale"):
            then = f" when this was {float(a['lf']):.1f} ft of wall" if a.get("lf") is not None else ""
            now = f" (now {float(c['lf']):.1f} ft)" if c.get("lf") is not None else ""
            out.append(f"{where}{_said(a)}{then}{now}. The walls, their length, type or scale changed since, so you are asked again.{otherwise}")
        else:
            out.append(f"{where}{_said(a)}" + (f": {_NO_SAYS[meaning(a)]}." if a.get("answer") == NO else ".") + otherwise)
        older = next((e for e in reversed(a.get("history") or []) if e.get("answer") == NO), None)
        if before:
            out += before
        elif older is not None and a.get("answer") != NO:
            out.append(f"Before that, {_said(older)}: {_NO_SAYS[meaning(older)]}.")
    for c in u.get("twins") or []:
        a = c.get("doc")
        if a and last_verdict(a) == NO:
            out.append(f"Apartment {c['name']} has the same walls. {_said(a)} about it.")
    if u.get("state") == DISPUTED and not all(c.get("no_stands") for c in cov):
        out.insert(0, "These apartments are identical and the answers disagree, so none of them is counted until "
                      "somebody settles it. Look at every picture, then answer for all of them.")
    return out


def _history_of(prev: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A place's earlier answers, oldest first, `prev` (the document about to be replaced) last."""
    if not prev:
        return []
    keep = ("answer", "answered_by", "answered_by_name", "answered_by_role", "answered_at", "geometry_hash", "lf", "from_group",
            "lf_unproven", "missing_taps", "missing_says", "missing_at", "reach", "near_then", "on_page", "of", "also")
    return list(prev.get("history") or []) + [{k: prev.get(k) for k in keep if k in prev}]


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any, missing_taps: Optional[Sequence[Tuple[float, float]]] = None,
                previous: Optional[Dict[str, Any]] = None, missing_at: Optional[Sequence[Sequence[float]]] = None,
                reach: Optional[float] = None, near_then: Optional[Sequence[Any]] = None,
                missing_says: Optional[Sequence[Optional[str]]] = None, lines: Sequence[Dict[str, Any]] = (),
                on_page: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The stored answer. `walls` are the pieces the picture drew blue for this place. `missing_taps` ((x, y) as
    fractions of the picture) is what a person who said No tapped as "a wall is missing here". It is kept and counted
    nowhere. `missing_at` are the same places on the page (None: on the words round the drawing), `reach` how far a finger is off there,
    `near_then` the walls each stood beside: the next reading is held against them (mark_places). `missing_says` is what the person said each
    mark means (NOT_THERE or NOT_A_WALL), `lines` the entries of the lines that are no walls (not_a_wall): they join those taken out before,
    which every later answer carries on. One that is not out in this reading (`lines_open`) is closed by a Yes, or once every wall that stands there
    now is taken out; by no other answer. `on_page` (page_of) is the page the places are on.
    `previous` is the place's answer this one replaces: it moves to `history`, never dropped."""
    said_now = {e["key"] for e in lines}
    still = {removal_id(o["entry"]): o for o in u.get("lines_open") or []}
    closed = {i for i, o in still.items() if answer == YES or o["keys"] and set(o["keys"]) <= said_now}
    had = [({**e, "closed_at": now} if e["id"] in closed and not e.get("undone_at") else e)
           for e in _with_ids(u.get("not_walls") or (previous or {}).get("not_walls") or [])]
    for e in _with_ids(lines):                                                     # (two marks on one line are one line, and one that is out is out)
        if not any(x["id"] not in still and _same_wall(x, e) for x in _standing_lines(had)):
            had.append(e)
    walls = u.get("walls") if u.get("walls") and isinstance(u["walls"][0], str) else [pc["id"] for pc in u.get("pieces") or []]
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "geometry_hash": u["geometry_hash"], "unit": u["kind"], "name": u["name"], "floors": u["floors"],
            "walls": sorted(walls), "lf": u.get("lf"), "history": _history_of(previous),
            "of": u["id"], **({"also": list(u.get("carried_from") or [])} if answer == YES else {}),
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now,
            "missing_taps": [[float(x), float(y)] for x, y in (missing_taps or [])],
            **({"missing_says": list(missing_says)} if missing_says and any(missing_says) else {}), **({"not_walls": had} if had else {}),
            **({"lf_unproven": u["lf_unproven"]} if u.get("lf_unproven") is not None else {}),
            **({"missing_at": [p and [float(v) for v in p] for p in missing_at], "reach": reach, "near_then": list(near_then or []),
                **({"on_page": on_page} if on_page else {})} if missing_at else {})}


def make_group_answers(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                       role: str, now: Any, missing_taps: Optional[Sequence[Tuple[float, float]]] = None,
                       previous: Optional[Dict[str, Dict[str, Any]]] = None, marks: Optional[Dict[str, Dict[str, Any]]] = None,
                       **places: Any) -> List[Dict[str, Any]]:
    """The stored answers of one question: ONE PER PLACE it covers (`u["covers"]`), each bound to that place's own
    hash and walls. A place answered through a group carries `from_group` (the question's id) and `group_places`.
    `previous`: {question id: stored answer}, for each document's history. `marks` {place id: what make_answer keeps of its marks}: a No
    whose every mark is a line that isn't a wall is about the places marked only, any other about all of them."""
    cov = u.get("covers") or [_cover(u)]
    out = []
    says = [s for m in (marks or {}).values() for s in m.get("missing_says") or [None]]
    if marks and answer == NO and set(says) == {NOT_A_WALL}:
        cov = [c for c in cov if c["id"] in marks]
    for c in cov:
        place = {"id": c["id"], "kind": c.get("kind") or u["kind"], "name": c["name"], "floors": c.get("floors") or u["floors"],
                 "geometry_hash": c["geometry_hash"], "walls": c.get("walls"), "lf": c.get("lf"), "lf_unproven": c.get("lf_unproven"),
                 "not_walls": c.get("not_walls"), "lines_open": c.get("lines_open"), "carried_from": c.get("carried_from")}
        doc = make_answer(project_id, company_id, place, answer, user_id=user_id, name=name, role=role, now=now,
                          previous=(previous or {}).get(c["id"]), **(marks.get(c["id"]) or {k: v for k, v in (marks.get(u["id"]) or {}).items()
                                                                                         if k in ("missing_taps", "missing_says")}
                                                                     if marks is not None else {"missing_taps": missing_taps, **places} if c["id"] == u["id"] else {}))
        if len(cov) > 1:
            doc["from_group"] = u["id"]
            doc["group_places"] = [x["id"] for x in cov]
            doc["group_tolerance_in"] = u.get("tolerance_in", GROUP_TOL_IN)
        if u.get("state") == DISPUTED:
            doc["settled_dispute"] = True
        if u.get("kind") == FLOORS and answer in (YES, NO):
            doc["floors_picked"] = u["title_list"] if answer == YES else u["stamped_list"]
        out.append(doc)
    return out


def make_type_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, choice: Optional[str], *,
                     user_id: str, name: str, role: str, now: Any,
                     previous: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The stored answer of a thickness question, with the pieces it covered. YES: they are type `choice`. NO: they are
    different types. Earlier answers move to `history` with their own pieces."""
    keep = ("answer", "choice", "pieces", "basis", "settles", "answered_by", "answered_by_name", "answered_by_role",
            "answered_at")
    history = (list(previous.get("history") or []) + [{k: previous.get(k) for k in keep}]) if previous else []
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "choice": choice if answer == YES else None, "pieces": list(u["covered"]), "basis": dict(u["basis"]),
            "settles": u.get("state") == DISPUTED, "plans": len(u["plans"]), "thickness_in": u["thickness_in"],
            "geometry_hash": u["geometry_hash"], "unit": u["kind"], "name": u["name"], "floors": u["floors"],
            "lf": u["lf"], "history": history, "answered_by": user_id, "answered_by_name": name,
            "answered_by_role": role, "answered_at": now}


# ── the takeoff ─────────────────────────────────────────────────────────────

def floor_name(d_floors: Sequence[int], floor: Any, sheet_title: Any) -> str:
    if len(d_floors) > 1:
        return "floors " + ", ".join(str(f) for f in d_floors[:-1]) + " and " + str(d_floors[-1]) + " (typical plan)"
    if len(d_floors) == 1:
        return f"{_ordinal(d_floors[0])} floor"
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
    yes for. An unproven piece shown by an apartment that said no (or by one not yet answered) does not count, whatever the
    other apartment said. (The takeoff still prints a floor's total only when every question is settled.)"""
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


#: why a piece is left out of the wall length
EXCLUDED_WINDOW = "a window frame, not a wall"


def _who(a: Dict[str, Any]) -> str:
    return f"{a.get('answered_by_name')} ({role_name(a.get('answered_by_role'))})"


def _what_it_is(e: Dict[str, Any], pc: Dict[str, Any], d: Dict[str, Any], a_: Optional[Dict[str, Any]], walls: Sequence[Dict[str, Any]]) -> None:
    """What a person's pick and the structural plan add to what the piece says of itself (in place). `a_`: the piece's
    type_states record."""
    if a_ and not a_["disputed"] and a_["answer"] == YES and a_["choice"]:
        if pc["type"] == TYPE_NOT_SHOWN and pc["material"] == FRAMED and "|" not in a_["choice"]:
            e.update({"type": a_["choice"], "type_said_by": a_["who"]})
        elif pc.get("which") and "|" in a_["choice"]:
            _tag, _t, fill = a_["choice"].split("|")
            material = {CONCRETE: CONCRETE, FRAMED: FRAMED}.get(fill, e["material"])
            e.update({"material": material, "note": "", "type_said_by": a_["who"]})
    # A WALL FILLED AS CONCRETE AND TAGGED OTHERWISE, where the structural plan of the same floor draws a concrete wall
    # in the same place: two independent facts. It is concrete, as thick as the structure draws it
    tc = pc.get("tag_conflict")
    if pc.get("wall_kind") != CONCRETE or e["material"] not in (CONCRETE, CONFLICT):
        return
    found = _structure_says(pc, d, walls)
    if found is None:
        return
    if "other_in" in found:                       # ANOTHER THICKNESS decides no quantity, and somebody is wrong
        other = " or ".join(str(thickness_group(x)) for x in found["other_in"])
        said = f"The structural plan ({found['sheet']}) draws a {other} in wall here. Ask the architect"
        before = f"Tagged {e['type']} (framed) here" if e["material"] == CONFLICT else str(e.get("note") or "")
        e.update({"note": f"{before}. {said}" if before else said,
                  "other_thickness": {"in": found["other_in"], "sheet": found["sheet"]}})
        return
    if not (tc or e["material"] == CONFLICT):
        return
    if "why" in found:
        if e["material"] == CONFLICT:
            e["note"] = f"Tagged {e['type']} (framed) here. The structural plan draws a wall here, but {found['why']}"
        return
    thick = found["thick_in"]
    if e["material"] == CONFLICT:
        note = f"Tagged {e['type']} (framed) here. The structural plan shows a shear wall. Ask the architect"
    else:
        legend = "/".join(f"{x:g}" for x in tc.get("legend_in") or []) or "another size"
        note = (f"{tc.get('tag')}: Legend says {legend} in, drawn {thickness_group(tc.get('measured_in'))} in. "
                f"The structural plan draws it {thickness_group(thick)} in. Ask the architect")
    e.update({"material": CONCRETE, "note": note, "thick_in": thick})


def _structure_says(pc: Dict[str, Any], d: Dict[str, Any], walls: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the structural plans say of one piece on drawing `d`, asked floor by floor: every floor of `d` must have its
    own evidence (the floors are split into groups that agree before this is asked, lib.takeoff)."""
    if not walls:
        return None
    if "_concrete" not in d:                     # the drawing's own concrete pieces, read once
        d["_concrete"] = [q for w in d.get("walls") or [] if _p(w).get("wall_kind") == CONCRETE
                          for q in pieces_of(w, d["page_number"], d["file_hash"])]
    concrete = [q["rect"] for q in d["_concrete"] if q["id"] != pc["id"]]
    got = [ev.shear_wall_at(walls, d, fl, pc["rect"], pc["thick_in"], concrete) for fl in d.get("floors") or []]
    if not got or not any(got):
        return None
    if all("thick_in" in g for g in got) or all("other_in" in g for g in got):
        return got[0]
    return next((g for g in got if "why" in g), None)


def _floor_groups(d: Dict[str, Any], walls: Sequence[Dict[str, Any]]) -> List[List[int]]:
    """The floors of drawing `d`, grouped by what the structural plans say of its walls: a plan for floors 5 to 7 with a
    structural wall on 5 only is two figures, floor 5 and floors 6 and 7."""
    floors = list(d.get("floors") or [])
    if len(floors) < 2 or not walls:
        return [floors]
    asked = [pc for w in d["walls"] if _p(w).get("wall_kind") == CONCRETE
             for pc in pieces_of(w, d["page_number"], d["file_hash"])]
    groups: "OrderedDict[tuple, List[int]]" = OrderedDict()
    for fl in floors:
        one = {**d, "floors": [fl]}
        said = tuple(repr(_structure_says(pc, one, walls)) for pc in asked)
        groups.setdefault(said, []).append(fl)
    return list(groups.values())


def _classify(d: Dict[str, Any], us: Sequence[Dict[str, Any]], said: Dict[str, Dict[str, Any]],
              walls: Sequence[Dict[str, Any]] = ()) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(counted, open, excluded): every piece of every wall row read on drawing `d`, in exactly one list."""
    from lib.plan_takeoff_trades import MIN_WALL_IN, pt_per_inch
    suspect, strips = excluded_pieces(d), flush_strips(d)
    shown: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for u in us:
        for pc in u["pieces"]:
            shown[pc["id"]].append(u)
    counted: List[Dict[str, Any]] = []
    left_open: List[Dict[str, Any]] = []
    out: List[Dict[str, Any]] = []
    for w, window in [(w, False) for w in d["walls"]] + [(w, True) for w in d.get("window_rows") or []]:
        for pc in pieces_of(w, d["page_number"], d["file_hash"]):
            e = {"id": pc["id"], "row": pc["row"], "i": pc["i"], "lf": pc["lf"], "type": pc["type"], "thick_in": pc["thick_in"],
                 "material": pc["material"], "note": pc["material_note"],
                 "at": [round(float(v)) for v in pc["rect"]], "sheet": d["sheet_number"]}
            _what_it_is(e, pc, d, said.get(_sig(pc)), walls)
            if window:
                out.append({**e, "why": EXCLUDED_WINDOW})
            elif pc.get("proof") and pc["thick_in"] < MIN_WALL_IN and pc.get("wall_kind") != "furring" and pc["type"] != "furring":      # (furring is thin, and its own line)
                out.append({**e, "why": f"painted thinner than {MIN_WALL_IN:g} inches: thinner than any wall"})
            elif not pt_per_inch(pc.get("scale")):
                out.append({**e, "why": "no verified scale is recorded for this wall, so it has no length"})
            elif pc["id"] in strips:
                out.append({**e, "why": strips[pc["id"]]})
            elif pc["id"] in (d.get("taken_out") or {}):
                line = d["taken_out"][pc["id"]]
                out.append({**e, "why": taken_out_words({**line, "lf": pc["lf"]}, pc["type"]), "taken_out": {
                    "key": removal_id(line), "place": link_id(line.get("place")), "by": _line_who(line), "on": _when(line.get("said_at"))}})
            elif not _unproven(pc):
                check = suspect.get(pc["id"])
                counted.append({**e, "by": "", **({"check": "counted because the drawings prove it, but check it: " + check} if check else {})})
            elif pc["id"] in suspect:
                out.append({**e, "why": suspect[pc["id"]]})
            else:
                us_ = shown.get(pc["id"]) or []
                if us_ and all(u["state"] in (PROVEN, CONFIRMED) or u.get("walls_said") for u in us_):
                    who = list(dict.fromkeys(_who(u["answer"]) for u in us_ if (u["state"] == CONFIRMED or u.get("walls_said")) and u.get("answer")))
                    counted.append({**e, "by": " and ".join(who) or "a person"})
                else:
                    u_ = next((u for u in us_ if u["state"] in (DISPUTED, MISSING)), None) \
                        or next((u for u in us_ if u["state"] not in (PROVEN, CONFIRMED)), None)
                    left_open.append({**e, "why": (u_ or {}).get("reason") or REASON[NOT_CONFIRMED]})
    for e in counted + left_open:
        said_here = (d.get("marked") or {}).get(e["id"])
        if said_here:
            e["marked"] = "doubtful: " + "; ".join(OrderedDict.fromkeys(said_here))
    return counted, left_open, out


def _line_who(e: Dict[str, Any]) -> str:
    return f"{e.get('said_by_name')} ({role_name(e.get('said_by_role'))})"


def _sum(entries: Sequence[Dict[str, Any]]) -> float:
    return round(sum(e["lf"] for e in entries), 4)


def _refused_floors(rows: Sequence[Dict[str, Any]], seen_files: set) -> List[Dict[str, Any]]:
    """A drawing (or sheet) of a layerless file the reader refused: it names its floor and why."""
    out = []
    for r in sorted(rows, key=lambda r: (r.get("page_number") or 0, r.get("ordinal") or 0)):
        p = _p(r)
        if p.get("kind") not in ("refused_viewport", "refused_sheet") or str(r.get("file_id")) not in seen_files:
            continue
        what = str(p.get("viewport") or "") if p.get("kind") == "refused_viewport" else ""
        blank = p.get("wall_line_paper_pt") == 0 and not p.get("tags_in_it")
        out.append(dict(_floor_record(
            r, drawing=f"{r.get('page_id')}:{p.get('track') or 'filed'}:{what}", track=p.get("track") or "filed", viewport=what,
            floors=drawing_floors(r.get("sheet_title"), p.get("floor"), []), floor=p.get("floor"),
            reason=f"{what or 'this sheet'} was not read: {p.get('why') or 'refused'}"), blank=blank))
    return out


def _words_elsewhere(floors: List[Dict[str, Any]], docs: Sequence[Dict[str, Any]]) -> None:
    """An open word about floors of which this reading has no plan (their sheet was refused, or is in no drawing any more): it is said of the floor all
    the same, on a line of its own where the floor has none."""
    for a in docs:
        lost = [{"entry": e, "how": NOT_FOUND, "ids": [], "keys": []} for e in _standing_lines(a.get("not_walls") or [])]
        words = open_words(a, lost)
        if not words:
            continue
        named = list(a.get("floors") or [])
        on = [f for f in floors if f["track"] == a["track"] and f["status"] == NOT_FINISHED and not f["units"] and set(f["floors"]) & set(named)]
        if not on:
            sheet = next((o["entry"].get("sheet") for o in lost if o["entry"].get("sheet")), None)
            f = _floor_record({"sheet_number": sheet, "sheet_title": "a plan that is not in this reading"}, drawing=f"words:{a.get('question_id')}", track=a["track"],
                              viewport="", floors=named, floor=None, reason="this reading has no plan of it")
            floors.append(f)
            on = [f]
        for f in on:
            f["reason"] = "; ".join(OrderedDict.fromkeys([*f["reason"].split("; "), *_texts(words)]))
            f["left_reasons"] = [f["reason"]]
            f["doubt"] = "; ".join(OrderedDict.fromkeys([*filter(None, [f.get("doubt")]), *_texts(w for w in words if w["unsure"])]))
            f["no_open"] = list(OrderedDict.fromkeys([*(f.get("no_open") or []), *_texts(words)]))


def _floor_record(head: Dict[str, Any], *, drawing: str, track: str, viewport: str, floors: List[int], floor: Any,
                  reason: str = "") -> Dict[str, Any]:
    return {"name": floor_name(floors, floor, head.get("sheet_title")), "sheet": head.get("sheet_number", head.get("sheet")),
            "sheet_title": head.get("sheet_title"), "floors": floors, "typical": len(floors) > 1, "drawing": drawing,
            "page_id": head.get("page_id"), "track": track, "viewport": viewport, "file_id": head.get("file_id"),
            "state": "waiting", "status": NOT_FINISHED, "by": [], "reason": reason, "lf_by_type": None, "lf_total": None,
            "lf_furring": None, "lf_how_typed": {}, "lf_not_shown": [], "left": 0, "units": 0,
            "left_reasons": [reason] if reason else [], "read_lf": 0.0, "counted_lf": 0.0, "open_lf": 0.0, "excluded_lf": 0.0,
            "counted": [], "open": [], "excluded": [], "now_by_type": {}, "now_lf": 0.0, "settled": []}


def _wall_of(by_type: Dict[str, float]) -> float:
    """Feet of wall in a {type: feet}: furring is painted on a wall already counted."""
    return round(sum(v for k, v in by_type.items() if k != "furring"), 2)


def _why_not(f: Dict[str, Any]) -> str:
    """Why a floor is not finished, in the words that are true of it."""
    if not f["left"]:
        return f["reason"]
    n, of = f["left"], f["units"]
    if f.get("all_counted"):
        return "; ".join(f["left_reasons"])
    if set(f["left_reasons"]) <= {REASON[NOT_CONFIRMED]}:
        return f"waiting for an answer: {n} of {of}"
    return f"not settled: {n} of {of}; " + "; ".join(f["left_reasons"])


def floor_count(f: Dict[str, Any]) -> int:
    """The floors one drawing is counted for: once per floor it is titled for; none when its title and the reading of
    the sheet name no floor in common and nobody has said which."""
    return 0 if f.get("floors_none") else len(f["floors"]) or 1


def _building(floors: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{track: the building's wall length}: every floor once per NAMED floor (ruling 2026-12-17). `finished` False:
    every figure is "at least" - what is proven or confirmed so far - and `unfinished` says which floors and why."""
    out: Dict[str, Dict[str, Any]] = {}
    for f in floors:
        b = out.setdefault(f["track"], {"lf": 0.0, "by_type": defaultdict(float), "concrete": defaultdict(float),
                                        "conflict": defaultdict(float), "block": defaultdict(float), "finished": True,
                                        "unfinished": [], "doubt": []})
        for name, key in (("by_type", "now_by_type"), ("concrete", "now_concrete"), ("conflict", "now_conflict"),
                          ("block", "now_block")):
            for k, v in (f.get(key) or {}).items():
                if floor_count(f):
                    b[name][k] += v * floor_count(f)
        if f["status"] == NOT_FINISHED:
            b["finished"] = False
            b["unfinished"].append((f["name"], f["why_not"]))
        if f.get("doubt"):
            b["doubt"].append((f["name"], f["doubt"]))
    for b in out.values():
        for name in ("by_type", "concrete", "conflict", "block"):
            b[name] = {k: round(v, 2) for k, v in sorted(b[name].items())}
        b["not_shown"] = b["by_type"].get(TYPE_NOT_SHOWN, 0.0)
        # (a wall whose tag is not settled is of no type yet: its own figure, inside `lf`)
        b["tagged"] = round(sum(v for k, v in b["by_type"].items() if k.startswith(TAGGED)), 2)
        b["framed"] = round(_wall_of(b["by_type"]) - b["not_shown"] - b["tagged"], 2)
        b["lf"] = round(_wall_of(b["by_type"]) + sum(b["concrete"].values()) + sum(b["conflict"].values())
                        + sum(b["block"].values()), 2)
    return out


def _type_picks(floors: Sequence[Dict[str, Any]], units: Sequence[Dict[str, Any]],
                said: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """"Type picked by A for all 4 in walls with no tag, on 5 floor plans": one per set, thickness, person and type."""
    total: Dict[Tuple[str, int], set] = defaultdict(set)
    got: Dict[Tuple[str, int, str, str], List[Tuple[str, str]]] = OrderedDict()
    for u in units:
        for pc in u["pieces"]:
            if not _askable(pc) or pc.get("which"):
                continue
            k = (u["track"], _offered(pc)[0])
            total[k].add(pc["id"])
            st = said.get(_sig(pc))
            if st and not st["disputed"] and st["answer"] == YES and st["choice"] and "|" not in st["choice"]:
                got.setdefault(k + (st["choice"], st["who"]), []).append((pc["id"], u["drawing"]))
    out = []
    for (track, thick, typ, who), rows_ in got.items():
        ids = {i for i, _d in rows_}
        n, of, plans = len(ids), len(total[(track, thick)]), len({d for _i, d in rows_})
        many = "all" if n == of else f"{n} of {of}"
        out.append({"track": track, "type": typ,
                    "text": f"Type picked by {who} for {many} {thick} in walls with no tag, on {_plural(plans, 'floor plan')}"})
    return out


def takeoff(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]],
            structure: Sequence[Dict[str, Any]] = (), layer_answers: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """THE Walls result of a layerless set, from the stored rows and the people's answers.

    -> {"floors": [...], "apartments": n, "apartments_settled": n, "by_drawings": n, "by_person": n,
        "questions_left": n, "core_left": n}
    A floor (one traced drawing) is `status` confirmed (by whom, in `by`), read (from the drawings) or not_finished
    (`reason`). Its wall LF (`lf_total`, `lf_by_type`) is given only when it is finished: never a partial total.
    Every piece read on it is in exactly one of `counted`, `open`, `excluded` (lengths in feet, along the wall:
    read_lf = counted_lf + open_lf + excluded_lf; `lf_furring` is inside counted_lf and outside lf_total)."""
    from lib.plan_wall_type import Read
    read = Read(rows, layer_answers) if any(is_unlayered_wall(r) for r in rows) else None
    qd = questions(rows, answers, layer_answers)
    by_draw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for u in qd["units"]:
        by_draw[u["drawing"]].append(u)
    said = type_states([pc for u in qd["units"] for pc in u["pieces"]], answers)
    walls = ev.concrete_walls(structure)
    floors = []
    unlayered = [r for r in rows if _p(r).get("source") == "unlayered" or _p(r).get("kind") == "oracle_proof"]
    asked = {q["drawing"]: q for q in qd["floor_questions"]}
    for d in drawings(unlayered, empty=True):
        key = d["key"]
        us = by_draw.get(key, [])
        fq = asked.get(key)
        if fq is not None:
            d["floors"] = fq["floors"]
        for d in [{**d, "floors": group} for group in _floor_groups(d, walls)]:
            f = _floor_record(d, drawing=key, track=d["track"], viewport=str(d["viewport"] or ""), floors=d["floors"], floor=d["floor"])
            d.update({"taken_out": qd["taken_out"].get(key) or {}, "marked": qd["marked"].get(key) or {}})
            counted, left_open, excluded = _classify(d, us, said, walls)
            # the type as the one place that decides types says it (lib.plan_wall_type): a tag that is not settled is no type yet. What a
            # person or the structural plan said of the piece itself stands.
            stands = {str(w.get("_id") or w.get("id") or ""): (type_as_it_stands(w, read), read.of(w)) for w in d["walls"]}
            by_row = {str(w.get("_id") or w.get("id") or ""): w for w in d["walls"]}
            for e in counted + left_open:
                if e["row"] in stands and e["material"] == FRAMED and not e.get("type_said_by") and e["type"] == wall_type_of(by_row[e["row"]]):
                    e["type"] = stands[e["row"]][0]
                if _p(by_row.get(e["row"], {})).get("wall_kind") == "furring":
                    e["furring"] = True
            left = [u for u in us if u["state"] not in (PROVEN, CONFIRMED)]
            reasons = sorted({u["reason"] or REASON[NOT_CONFIRMED] for u in left})
            if not d["walls"]:
                reasons = ["no wall was read on this drawing"]
            elif not counted and not left:
                reasons = ["every traced piece on this drawing was left out (see the list)"]
            in_doubt = fq is not None and fq["chosen"] is None
            if in_doubt and not fq["floors"]:
                f["floors_none"] = True
            type_notes: "OrderedDict[str, None]" = OrderedDict()
            for w in d["walls"]:
                for pc in pieces_of(w, d["page_number"], d["file_hash"]):
                    st = said.get(_sig(pc))
                    if not st:
                        continue
                    if st["disputed"]:
                        type_notes["Type not settled: " + "; ".join(st["sides"])] = None
                    elif st.get("settled_by"):
                        type_notes[f"Type settled: {st['settled_by']}, after " + "; ".join(st["sides"])] = None
                    elif st["stale"] and st["answer"] not in (YES, NO):
                        for old in st["stale"]:
                            type_notes[f"Not counted, the walls read differently since: {old}"] = None
            # FINAL ONLY WHEN NOBODY'S WORD IS OPEN (open_words)
            words = [w for u in us for w in u["open_words"]]
            done = bool(counted) and not left and not left_open and not in_doubt and not words
            by_type: Dict[str, float] = defaultdict(float)
            fur_lf = 0.0
            tagged: Dict[Tuple[str, str], float] = defaultdict(float)
            how: Dict[str, float] = defaultdict(float)
            not_shown: Dict[Tuple[str, float], Dict[str, Any]] = {}
            if done:
                all_pcs = {pc["id"]: pc for w in d["walls"] for pc in pieces_of(w, d["page_number"], d["file_hash"])}
                typed_by = {str(w.get("_id") or w.get("id") or ""): _p(w) for w in d["walls"]}
                for e in counted:
                    if e["material"] != FRAMED:
                        continue
                    by_type[e["type"]] += e["lf"]
                    p = typed_by.get(e["row"], {})
                    fur_lf += e["lf"] if e["type"] == "furring" or e.get("furring") else 0.0
                    if e["type"].startswith(TAGGED):
                        tagged[(e["type"], (stands[e["row"]][1].held or {}).get("say") or stands[e["row"]][1].why)] += e["lf"]
                    elif e.get("type_said_by"):
                        how["person"] += e["lf"]
                    elif p.get("type_by") and e["type"] != "type not shown":
                        how[p["type_by"]] += e["lf"]
                    if e["type"] == "type not shown" and all_pcs[e["id"]].get("type_options") is not None:
                        ns = not_shown.setdefault((str(p.get("wall_kind") or "partition"), round(e["thick_in"] * 2) / 2.0), {"lf": 0.0, "opts": {}})
                        ns["lf"] += e["lf"]
                        for o_ in p.get("type_options") or []:
                            ns["opts"].setdefault(o_["tag"], o_.get("says") or "")
            now_type: Dict[str, float] = defaultdict(float)
            now_conc: Dict[str, float] = defaultdict(float)          # concrete, by drawn thickness in whole inches
            now_bad: Dict[str, float] = defaultdict(float)           # the tag and the fill disagree, by type
            parts: Dict[Tuple[int, str, str], float] = defaultdict(float)
            now_block: Dict[str, float] = defaultdict(float)         # block, by drawn thickness
            for e in counted:
                if e["material"] == BLOCK:
                    now_block[str(thickness_group(e["thick_in"]))] += e["lf"]
                elif e["material"] == CONCRETE:
                    t_ = thickness_group(e["thick_in"])
                    now_conc[str(t_)] += e["lf"]
                    parts[(t_, "" if e["type"] == TYPE_NOT_SHOWN else e["type"], e["note"])] += e["lf"]
                elif e["material"] == CONFLICT:
                    now_bad[e["type"]] += e["lf"]
                else:                   # (furring that carries a legend tag is furring still: never a length of wall)
                    now_type["furring" if e.get("furring") else e["type"]] += e["lf"]
            now_type = {k: round(v, 2) for k, v in sorted(now_type.items())}
            now_conc = {k: round(v, 2) for k, v in sorted(now_conc.items(), key=lambda kv: -int(kv[0]))}
            now_bad = {k: round(v, 2) for k, v in sorted(now_bad.items())}
            now_block = {k: round(v, 2) for k, v in sorted(now_block.items(), key=lambda kv: -int(kv[0]))}
            whole = round(_wall_of(now_type) + sum(now_conc.values()) + sum(now_bad.values()) + sum(now_block.values()), 2)
            settled: "OrderedDict[str, None]" = OrderedDict()
            for u in us:
                a = u.get("answer")
                noes = _said_no(a)
                if u["state"] not in (PROVEN, CONFIRMED) or not noes:
                    continue
                yes = next((e for e in [a] + list(reversed(a.get("history") or [])) if e.get("answer") == YES), None)
                if yes:
                    settled[f"Confirmed by {_who(yes)} on {_when(yes.get('answered_at'))}; "
                            + "; ".join(f"{_who(n)} said No on {_when(n.get('answered_at'))}" for n in noes)] = None
            notes_ = list(dict.fromkeys(e["note"] for e in counted if e.get("note")))
            people = list(dict.fromkeys(e["by"] for e in counted if e["by"])) or \
                list(dict.fromkeys(_who(u["answer"]) for u in us if u["state"] == CONFIRMED and u.get("answer")))
            f.update({"state": "complete" if done else "waiting",
                      # why the walls counted here can be too many as well as too few: never "at least" then
                      "doubt": "; ".join(_texts(w for w in words if w["unsure"])),
                      # every word that is open here, as the first page says it
                      "no_open": [x for x in OrderedDict.fromkeys(u["reason"] if u.get("no_stands") or u["state"] == MISSING else "; ".join(_texts(u["open_words"]))
                                                                  for u in us) if x],
                      # every wall read here counts, and only a person's No is open: the length is "at least"
                      "all_counted": bool(counted) and not left_open and not in_doubt and bool(left) and all(u.get("no_stands") for u in left),
                      "status": NOT_FINISHED if not done else (BY_PERSON if people else FROM_DRAWINGS),
                      "by": people if done else [], "reason": "" if done else "; ".join(reasons),
                      "lf_by_type": ({k: round(v, 2) for k, v in sorted(by_type.items())} if done else None),
                      # FURRING IS PAINTED ON A CONCRETE WALL: the same stretch of the same wall, its own work. It is never added to
                      # the length of wall (the concrete under it is already in it).
                      # (the sum of the per-type figures AS SHOWN, so that typed + type not shown = the floor, to the hundredth)
                      "lf_total": whole if done else None,
                      "lf_concrete": now_conc if done else None, "lf_conflict": now_bad if done else None,
                      "lf_block": now_block if done else None, "now_block": now_block,
                      "now_by_type": now_type, "now_concrete": now_conc, "now_conflict": now_bad, "now_lf": whole,
                      "concrete": [{"thickness_in": k[0], "type": k[1], "note": k[2], "lf": round(v, 2)}
                                   for k, v in sorted(parts.items())],
                      "material_notes": notes_, "settled": list(settled),
                      "floors_doubt": fq["reason"] if in_doubt else "",
                      "type_notes": list(type_notes),
                      "lf_furring": round(fur_lf, 2) if done else None,
                      "lf_how_typed": {k: round(v, 2) for k, v in sorted(how.items())},
                      "lf_not_shown": [{"kind": k[0], "thickness_in": k[1], "lf": round(v["lf"], 2), "legend": dict(sorted(v["opts"].items())),
                                        "text": not_shown_words(k[0], k[1], v["opts"])} for k, v in sorted(not_shown.items())],
                      "lf_tagged": [{"text": k[0], "why": k[1], "lf": round(v, 2)} for k, v in sorted(tagged.items())],
                      "left": len(left), "units": len(us), "left_reasons": [] if done else reasons,
                      "counted": counted, "open": left_open, "excluded": excluded,
                      "counted_lf": _sum(counted), "open_lf": _sum(left_open), "excluded_lf": _sum(excluded),
                      "read_lf": _sum(counted + left_open + excluded)})
            floors.append(f)
    for x in _refused_floors(rows, {str(r.get("file_id")) for r in unlayered}):
        # a box with no wall line in it and no apartment tag, on a sheet whose floor WAS read, is not a second floor: the
        # floor says it was not read, and keeps its length
        blank = x.pop("blank", False) is True                 # read once: it is asked of every floor below
        same = next((f for f in floors if blank and f["page_id"] == x["page_id"]
                     and f["track"] == x["track"] and f["status"] != NOT_FINISHED), None)
        if same is None:
            floors.append(x)
        else:
            same.setdefault("notes", []).append(
                f"A box on this sheet with no wall lines in it was not read ({x['reason'].split(': ', 1)[-1]}).")
    _words_elsewhere(floors, qd["elsewhere"])
    for f in floors:
        f["why_not"] = "" if f["status"] != NOT_FINISHED else _why_not(f)
        if f.get("floors_doubt"):
            f["name"] = f"the plan on {f['sheet']}"
            f["why_not"] = "; ".join(x for x in (f["floors_doubt"] + " (which floors: waiting for an answer)",
                                                 f["why_not"] if f["left"] else "") if x)
    apts = [u for u in qd["units"] if u["kind"] == APARTMENT]
    ok = [u for u in apts if u["state"] in (PROVEN, CONFIRMED)]
    return {"floors": floors, "building": _building(floors), "apartments": len(apts), "apartments_settled": len(ok),
            "by_drawings": sum(1 for u in apts if u["state"] == PROVEN),
            "by_person": sum(1 for u in apts if u["state"] == CONFIRMED),
            "types_open": sum(1 for u in qd["type_questions"] if u["state"] != CONFIRMED),
            # (of those, the ones nobody is asked about: the type of their walls stays not known)
            "types_not_asked": sum(1 for u in qd["type_questions"] if u.get("not_asked")),
            "not_asked": qd["not_asked"],
            "type_picks": _type_picks(floors, qd["units"], said),
            # (the corridor, stairs and outer walls of a set are one question, on however many plans)
            "questions_left": len({u["group"] if u["kind"] == CORE and u.get("group") else u["id"]
                                   for u in qd["units"] + qd["floor_questions"] + qd["type_questions"]
                                   if u["state"] not in (PROVEN, CONFIRMED) and not u.get("not_asked")}),
            "core_left": sum(1 for u in qd["units"] if u["kind"] == CORE and u["state"] not in (PROVEN, CONFIRMED))}


def stamp_floors(rows: Sequence[Dict[str, Any]], t: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The stored rows with `payload.typical_levels` saying what the wall result says: the floors the row's drawing is
    counted for (the trade lines and the 3D multiply by it)."""
    by_draw: Dict[Tuple[str, str, str], List[int]] = {}
    by_page: Dict[Tuple[str, str], set] = defaultdict(set)
    for f in t.get("floors") or []:
        key = (str(f["page_id"]), f["track"], f["viewport"])
        by_draw[key] = sorted(set(by_draw.get(key) or []) | set(f["floors"]))   # one drawing, several groups of floors
    for key, floors_ in by_draw.items():
        by_page[key[:2]].add(tuple(floors_))
    out: List[Dict[str, Any]] = []
    for r in rows:
        p = _p(r)
        page = (str(r.get("page_id")), str(p.get("track") or "filed"))
        floors = by_draw.get(page + (str(p.get("viewport") or ""),))
        if floors is None and len(by_page.get(page) or ()) == 1:
            floors = list(next(iter(by_page[page])))
        have = p.get("typical_levels")
        want = [str(n) for n in floors] if floors and len(floors) > 1 else None
        if floors is None or have == want:
            out.append(r)
            continue
        q = {k: v for k, v in p.items() if k != "typical_levels"}
        if want:
            q["typical_levels"] = want
        out.append({**r, "payload": q})
    return out


def takeoff_rows(rows: Sequence[Dict[str, Any]], t: Dict[str, Any], *, drop_left_out: bool = False) -> List[Dict[str, Any]]:
    """The stored wall rows as the result `t` says to read them (the export's wall lines and the 3D model): a piece a
    person confirmed comes back as its own counted row; a piece left out of an unproven wall is gone (`drop_left_out`:
    of any wall); a piece still open is unproven; every row carries the material and type the result gives its pieces, and the floors its drawing is counted for."""
    by_person: Dict[str, str] = {}
    gone: set = set()
    not_wall = {e["id"] for f in t.get("floors") or [] for e in f["excluded"] if e.get("taken_out")}       # (gone, proven or not)
    still: set = set()
    says: Dict[str, tuple] = {}                 # piece -> (material, type, note, who typed it, thickness)
    per: Dict[str, "OrderedDict[tuple, List[int]]"] = {}    # piece -> what it is -> the floors it is that on
    for f in t.get("floors") or []:
        for e in f["counted"] + f["open"]:
            if "material" in e and f["floors"]:
                k = (e["material"], e["type"], e.get("note") or "", e.get("type_said_by"), e["thick_in"])
                per.setdefault(e["id"], OrderedDict()).setdefault(k, []).extend(f["floors"])
    split = {i: by for i, by in per.items() if len(by) > 1}
    for f in t.get("floors") or []:
        by_person.update({e["id"]: e["by"] for e in f["counted"] if e.get("by")})
        gone.update(e["id"] for e in f["excluded"])
        still.update(e["id"] for e in f["open"])
        says.update({e["id"]: (e["material"], e["type"], e.get("note") or "", e.get("type_said_by"), e["thick_in"])
                     for e in f["counted"] + f["open"] if "material" in e})
    out: List[Dict[str, Any]] = []
    nothing = {(str(f["page_id"]), f["track"], f["viewport"]) for f in t.get("floors") or [] if f.get("floors_none")}
    for r in stamp_floors(rows, t):
        p = _p(r)
        if is_unlayered_wall(r) and (str(r.get("page_id")), str(p.get("track") or "filed"),
                                     str(p.get("viewport") or "")) in nothing:
            continue
        if not is_unlayered_wall(r) or r.get("status") == "window":
            out.append(r)
            continue
        rid = str(r.get("_id") or r.get("id") or "")
        pcs = pieces_of(r)
        unproven = r.get("status") == "unproven"

        def changed(i):
            got = says.get(pcs[i]["id"])
            return got if got and (got[0] != FRAMED or got[3]) else None
        if not unproven and not any(pc["id"] in still or pc["id"] in not_wall or (drop_left_out and pc["id"] in gone) or changed(pc["i"])
                                    or pc["id"] in split for pc in pcs):
            out.append(r)
            continue
        parts: "OrderedDict[tuple, List[int]]" = OrderedDict()
        for pc in pcs:
            if pc["id"] not in gone and pc["id"] not in split:
                parts.setdefault((by_person.get(pc["id"]), pc["id"] in still, changed(pc["i"])), []).append(pc["i"])
        if list(parts) == [(None, unproven, None)] and len(parts[(None, unproven, None)]) == len(pcs):
            out.append(r)
            continue
        for (who, is_open, got), idx in parts.items():
            part = _part_row(r, rid, pcs, idx, who)
            if got:
                part = _said_row(part, *got)
            out.append(part)
        for pc in pcs:
            if pc["id"] in gone or pc["id"] not in split:
                continue
            for n, (k, floors_) in enumerate(split[pc["id"]].items()):
                part = _part_row(r, rid, pcs, [pc["i"]], by_person.get(pc["id"]))
                got = k if (k[0] != FRAMED or k[3]) else None
                if got:
                    part = _said_row(part, *got)
                said = [str(x) for x in sorted(floors_)]
                out.append({**part, "_id": f"{part['_id']}:{n}",
                            "payload": {**part["payload"], "typical_levels": said, "split_floors": said}})
    return out


def without_lines(rows: Sequence[Dict[str, Any]], taken_out: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The stored wall rows without the lines a person said are no walls (`taken_out` of questions()), for a reader of the bare rows: one that
    asks where walls stand, not how long they are."""
    gone = {i for lines in taken_out.values() for i in lines}
    rowed = {i.rsplit("#", 1)[0] for i in gone}
    out: List[Dict[str, Any]] = []
    for r in rows:
        rid, p = str(r.get("_id") or r.get("id") or ""), _p(r)
        if rid not in rowed:
            out.append(r)
            continue
        rects = p.get("pieces") or ([p["rect"]] if p.get("rect") else [])
        keep = [n for n in range(len(rects)) if f"{rid}#{n}" not in gone]
        if keep:
            left = [rects[n] for n in keep]
            out.append({**r, "payload": {**p, "pieces": left, "rect": [min(q[0] for q in left), min(q[1] for q in left), max(q[2] for q in left), max(q[3] for q in left)],
                                         **({"quads": [p["quads"][n] for n in keep if n < len(p["quads"])]} if p.get("quads") else {})}})
    return out


def _said_row(r: Dict[str, Any], material: str, typ: str, note: str, typed_by: Optional[str],
              thick_in: float) -> Dict[str, Any]:
    """A row with the material, type and thickness the wall result gives it."""
    p = {**r["payload"], "material": material, "material_note": note, "thick_in": thick_in}
    status = r.get("status")
    if typ != TYPE_NOT_SHOWN and status != "unproven":
        p["wall_type"], status = typ, "typed"
        p.pop("why", None)
    if typed_by:
        p["type_by"], p["type_said_by"] = "person", typed_by
    return {**r, "status": status, "payload": p}


def _part_row(r: Dict[str, Any], rid: str, pcs: Sequence[Dict[str, Any]], idx: Sequence[int], who: Optional[str]) -> Dict[str, Any]:
    """The pieces `idx` of row `r` as a row of their own; `who` (a person who confirmed them) makes it a counted wall."""
    from lib.plan_walls import wall_length_share
    p = dict(_p(r))
    total = sum(pc["lf"] for pc in pcs) or 1.0
    share = sum(pcs[i]["lf"] for i in idx) / total
    for k in ("pieces", "quads", "looks", "open_air"):
        if p.get(k):
            p[k] = [p[k][i] for i in idx if i < len(p[k])]
    rects = [pcs[i]["rect"] for i in idx]
    p["rect"] = [min(q[0] for q in rects), min(q[1] for q in rects), max(q[2] for q in rects), max(q[3] for q in rects)]
    p = wall_length_share(p, share)
    status = r.get("status")
    if who:
        typ = p.get("wall_type") or p.get("measured_type")
        status = "typed" if typ else "untyped"
        p.update({"wall_type": typ, "confirmed_by": who, "proof_by": f"a person ({who})", "type_options": p.get("type_options") or []})
        p.pop("why", None)
    return {**r, "_id": f"{rid}:{idx[0]}", "status": status, "payload": p}


def _figures(t: Dict[str, Any]) -> str:
    two = len(t.get("building") or {}) > 1
    said = ""
    for k, b in (t.get("building") or {}).items():
        conc = round(sum(b["concrete"].values()), 2)
        block = round(sum(b["block"].values()), 2)
        bad = round(sum(b["conflict"].values()), 2)
        least = "at least " if not b["finished"] or t.get("types_open") or bad else ""
        who = f" ({'city-filed' if k == 'filed' else 'latest'} drawings)" if two else ""
        if b.get("doubt"):                   # too long is as possible as too short: no figure of this set is "at least"
            for what, lf in (("Framed walls", b["framed"]), ("Type not shown", b["not_shown"]), ("Tagged, type not settled", b.get("tagged")),
                             ("Concrete walls", conc), ("Block walls (CMU)", block), ("Drawings disagree, in neither of the two", bad)):
                said += f"\n{what}{who}: {lf:,.1f} ft {SO_FAR}." if lf else ""
            by: "OrderedDict[str, List[str]]" = OrderedDict()
            for n, why in b["doubt"]:
                by.setdefault(why, []).append(n)
            said += f"\nNot settled{who}: " + "; ".join(f"{', '.join(ns)}: {why}" for why, ns in by.items()) + "."
            continue
        if b["framed"]:
            said += f"\nFramed walls{who}: {least}{b['framed']:,.1f} ft."
        elif least:                          # nothing found yet is not "at least 0 ft"; nothing found at all is no line
            why = ("a drawing is not finished" if not b["finished"] else
                   "the type of some walls has not been answered" if t.get("types_open") else "the drawings disagree")
            said += f"\nFramed walls{who}: none counted yet ({why})."
        if b["not_shown"]:
            said += f"\nType not shown{who}: {least}{b['not_shown']:,.1f} ft."
        if b.get("tagged"):
            said += f"\nTagged, type not settled{who}: {least}{b['tagged']:,.1f} ft."
        if conc:
            said += f"\nConcrete walls{who}: {'at least ' if not b['finished'] or bad else ''}{conc:,.1f} ft."
        if block:
            said += f"\nBlock walls (CMU){who}: {'at least ' if not b['finished'] else ''}{block:,.1f} ft."
        if bad:
            said += f"\nDrawings disagree{who}: at least {bad:,.1f} ft, in neither of the two."
    return said.strip()


def headline(t: Dict[str, Any]) -> str:
    """The wall figures, one kind a line ("Framed walls: at least N ft", then type not shown, concrete and what the
    drawings disagree about: together, everything counted), then how far the questions are."""
    said = _figures(t)
    if not t["apartments"]:
        return said
    s = (f"Walls: {t['apartments_settled']} of {t['apartments']} apartments confirmed "
         f"({t['by_drawings']} proven by the drawings, {t['by_person']} confirmed by a person)")
    two = len(t.get("building") or {}) > 1
    s += "".join(f"; {b['lf']:,.1f} LF of wall in the building"
                 + (f" ({'city-filed' if k == 'filed' else 'latest'} drawings)" if two else "")
                 for k, b in (t.get("building") or {}).items() if b["finished"])      # never a partial total
    left = t["questions_left"]
    if t.get("not_asked"):
        n = len(t["not_asked"])
        s += f"; {n} more place{'s are' if n != 1 else ' is'} not proven and not asked (a set is asked {MAX_WALL_QUESTIONS} wall questions at most)"
    if left and t.get("not_asked"):
        return said + "\n" + s + f"; {left} question{'s' if left != 1 else ''} left"
    if left:
        return said + "\n" + s + (f"; {left} question{'s' if left != 1 else ''} left, so a floor's wall length is final only when all of its "
                    "questions are done")
    unfinished = sum(1 for f in t["floors"] if f["status"] == NOT_FINISHED)
    return said + "\n" + s + (f"; {unfinished} drawing{'s are' if unfinished != 1 else ' is'} not finished" if unfinished else
                "; every floor's wall length is shown")


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def floor_line(f: Dict[str, Any]) -> str:
    """One floor's walls in one sentence: the length and who says so, or why it is not finished. The takeoff screen,
    /wall-takeoff, the workbook and the PDF all print THIS."""
    nm = _cap(f["name"])
    n_floors = floor_count(f)
    if f["status"] == NOT_FINISHED:
        n, of = f["left"], f["units"]
        why = (f["reason"] if not n else f"{n} of {of} place{'s' if of != 1 else ''} {'; '.join(f['left_reasons'])}"
               if f["left_reasons"] == [WALLS_NOT_ASKED] else
               f"{n} of {of} question{'s' if of != 1 else ''} still to answer ({'; '.join(f['left_reasons'])})")
        if f.get("floors_doubt"):
            why = f["why_not"]
        if f.get("all_counted"):
            each = " on each of these floors" if f["typical"] else ""
            return (f"{nm}: {f['now_lf']:,.1f} LF of wall{each} {SO_FAR}: {f['why_not']}." if f.get("doubt") else
                    f"{nm}: at least {f['now_lf']:,.1f} LF of wall{each}: {f['why_not']}.")
        return f"{nm}: no wall length yet. {why}."
    parts = ", ".join([f"{k} {v:,.1f} LF" for k, v in f["lf_by_type"].items()]
                      + [f"concrete walls, {k} in {v:,.1f} LF" for k, v in (f.get("lf_concrete") or {}).items()]
                      + [f"block walls (CMU), {k} in {v:,.1f} LF" for k, v in (f.get("lf_block") or {}).items()]
                      + [f"{k}, drawings disagree, {v:,.1f} LF" for k, v in (f.get("lf_conflict") or {}).items()])
    parts += "".join(f"; {n}" for n in f.get("material_notes") or [])
    each = " on each of these floors" if f["typical"] else ""
    src = f"Confirmed by {' and '.join(f['by'])}" if f["status"] == BY_PERSON else "Read from the drawings"
    if f.get("lf_furring"):
        parts += "; the furring is NOT in the wall length"
    if f["typical"]:
        parts += f"; {n_floors} floors, {f['lf_total'] * n_floors:,.1f} LF in the building"
    said = "".join(f" {x}." for x in f.get("settled") or [])
    return f"{nm}: {f['lf_total']:,.1f} LF of wall in all{each} ({parts}). {src}.{said}"


def left_out_line(f: Dict[str, Any]) -> str:
    """"Left out: 4 pieces, 12.3 LF (...)", or "" when nothing was."""
    if not f["excluded"]:
        return ""
    by: "OrderedDict[str, List[float]]" = OrderedDict()
    for e in f["excluded"]:
        by.setdefault(e["why"], []).append(e["lf"])
    n = len(f["excluded"])
    head = f"Left out of the length: {n} piece{'s' if n != 1 else ''}, {f['excluded_lf']:,.1f} LF"
    if len(by) == 1:
        return f"{head}: {next(iter(by))}."
    return (f"{head} ("
            + "; ".join(f"{len(v)} piece{'s' if len(v) != 1 else ''} {sum(v):,.1f} LF: {why}" for why, v in by.items()) + ").")


def check_line(f: Dict[str, Any]) -> str:
    c = [e for e in f["counted"] if e.get("check")]
    notes = list(f.get("notes") or []) + [f"{x}." for x in f.get("type_notes") or []]
    if c:
        notes.insert(0, f"Please check: {len(c)} piece{'s' if len(c) != 1 else ''}, {_sum(c):,.1f} LF, counted because the "
                        "drawings prove it, though it looks like it could be something else (under a room label, or on a column).")
    d = [e for e in f["counted"] if e.get("marked")]
    if d:
        each = "; ".join(f"{e['lf']:,.1f} LF {e['type']} at {e['at'][0]}, {e['at'][1]}" for e in d)
        notes.insert(0, f"Please check: {len(d)} piece{'s' if len(d) != 1 else ''}, {_sum(d):,.1f} LF, where a person marked a place and nobody knows "
                        f"whether a wall is missing there or this one isn't a wall ({each}).")
    return " ".join(notes)


def takeoff_text(t: Dict[str, Any], deck: Optional[Dict[str, Any]] = None) -> List[str]:
    """The Walls lines of the takeoff, in plain words. Wall LF by floor and by wall type, only for a complete floor.
    `deck`: {"questions", "answers", "types"} (lib.plan_deck_height) - with a picked height the floor also gets the
    full-height wall SF, using the existing per-floor deck-height answer."""
    out = [headline(t)] if headline(t) else []
    out += [f"{p['text']}." for p in t.get("type_picks") or []]
    for f in t["floors"]:
        nm = _cap(f["name"])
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
        out.append(floor_line(f))
        for extra in (left_out_line(f), check_line(f)):
            if extra:
                out.append("  " + extra)
        if f["status"] == NOT_FINISHED:
            continue
        if f.get("lf_furring"):
            out.append(f"  Furring painted on concrete walls: {f['lf_furring']:,.1f} LF, its own work: the same stretch as the concrete "
                       "under it, so it is not added to the wall length.")
        if f.get("lf_how_typed") and any(k != "tag" for k in f["lf_how_typed"]):
            from lib.plan_walls import TYPE_BY_WORDS
            out.append(f"  How the types were got: " + "; ".join(
                f"{v:,.1f} LF {TYPE_BY_WORDS.get(k, k)}" for k, v in sorted(f["lf_how_typed"].items(), key=lambda kv: (kv[0] != "tag", kv[0]))) + ".")
        for x in f.get("lf_tagged") or []:
            out.append(f"  {_cap(x['text'])}: {x['lf']:,.1f} LF, in no type's figure ({x['why']}).")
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
#: a wall of an apartment that is in the total already, on the picture of the corridor and the outside: it is not missing
COUNTED = (120, 185, 255)
RING = (225, 80, 0)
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


def _label_of(unit: Dict[str, Any]) -> str:
    label = (f"APT {unit['name']}" if unit["kind"] == APARTMENT else "CORRIDOR, STAIRS, OUTER WALLS")
    cov = unit.get("covers") or []
    if unit["kind"] == WALL_TYPE:
        label = f"{unit['thickness_in']} IN WALLS " + (f"TAGGED {unit['tag']}" if unit.get("tag") else "WITH NO TAG")
    elif unit["kind"] == FLOORS:
        label = f"{unit.get('sheet') or 'THIS PLAN'}: WHICH FLOORS?"
    elif len(cov) > 1:
        label = f"APT {unit['name']}  (same as " + ", ".join(c["name"] for c in cov if c["id"] != unit["id"]) + ")"
    elif unit.get("typical") and unit["kind"] == APARTMENT:
        label += "  (floors " + ", ".join(str(f) for f in unit["floors"]) + ")"
    return label


def _strips(W: int, label: str, note: str) -> Dict[str, Any]:
    """The strips above and below a drawing W pixels wide: the name's font and height, the note's lines, font, line height and height."""
    from PIL import Image, ImageDraw
    dr = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    size = max(34, W // 14)
    fnt = _font(size)
    tw = dr.textbbox((0, 0), label, font=fnt)
    while tw[2] + 28 > W and size > 18:                  # the name is large, but always whole
        size -= 3
        fnt = _font(size)
        tw = dr.textbbox((0, 0), label, font=fnt)
    nf, lines, cur = _font(max(20, W // 36)), [], ""
    for word in note.split():                            # wrapped to the picture's width: never cut off
        t = (cur + " " + word).strip()
        if dr.textbbox((0, 0), t, font=nf)[2] + 24 > W and cur:
            lines.append(cur)
            cur = word
        else:
            cur = t
    lines += [cur] if cur else []
    lh = dr.textbbox((0, 0), "Ag", font=nf)[3] + 6
    return {"font": fnt, "top": tw[3] + 28, "lines": lines, "note_font": nf, "line": lh, "bottom": lh * len(lines) + 20 if lines else 0}


def _outer_near(unit: Dict[str, Any], others: Sequence[Dict[str, Any]], clip: Sequence[float]) -> bool:
    """True when the picture shows a wall no apartment asks about: its note says where that one is asked."""
    mine = {pc["id"] for pc in _drawn(unit)}
    theirs = {pc["id"] for o in others if o["kind"] == APARTMENT for pc in o["pieces"]}
    return any(q[2] >= clip[0] and q[0] <= clip[2] and q[3] >= clip[1] and q[1] <= clip[3]
               for o in others for pc in o["pieces"] if pc["id"] not in mine and pc["id"] not in theirs for q in (pc["rect"],))


def picture_frame(unit: Dict[str, Any], width: float, height: float, *, width_px: int = 1100, others: Optional[Sequence[Dict[str, Any]]] = None,
                  strips: bool = True) -> Dict[str, Any]:
    """Where the page (width x height points) stands in the picture render_crop makes of `unit`: {clip, top, scale, width, height}, in the
    picture's pixels but for `clip`. `strips` False: the pictures from before STRIPS_SINCE."""
    mine = _drawn(unit)
    rects = runs(mine, list(unit.get("windows") or []) + list(unit.get("columns") or [])) + [list(pc["rect"]) for pc in mine if pc.get("quad")]
    clip = crop_clip(rects, width, height)
    dpi = max(36, int(72 * width_px / max(1.0, clip[2] - clip[0])))
    W, H = int(round((clip[2] - clip[0]) * dpi / 72.0)), int(round((clip[3] - clip[1]) * dpi / 72.0))
    s = _strips(W, _label_of(unit), note_for(unit, others is None or _outer_near(unit, others, clip))) if strips else {"top": 0, "bottom": 0}
    return {"clip": list(clip), "top": s["top"], "scale": W / (clip[2] - clip[0]), "width": W, "height": s["top"] + H + s["bottom"]}


def render_crop(page: Any, unit: Dict[str, Any], others: Sequence[Dict[str, Any]], *, width_px: int = 1100,
                info: Optional[Dict[str, Any]] = None):
    """The picture of one question: a PNG of the part of the drawing round the unit's walls, FADED; EVERY piece whose
    length the question's Yes puts in the takeoff (proven or not) in ONE strong blue, as continuous runs (a gap only where
    the drawing leaves one wider than a label); every other wall grey; the unit's name large in the corner; and a grey note
    when the walls of the outside / of the apartments are asked elsewhere. -> (png bytes, width, height)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    mine, lost = list(unit["pieces"]), list(unit.get("out_pieces") or [])
    mine_ids = {pc["id"] for pc in mine + lost}
    seen: Dict[str, Dict[str, Any]] = {}
    owner: Dict[str, List[str]] = defaultdict(list)       # which apartments ask about a grey piece
    waits: set = set()                                    # the pieces of an apartment nobody has confirmed yet
    for o in others:
        for pc in o["pieces"]:
            if pc["id"] not in mine_ids:
                seen.setdefault(pc["id"], pc)
                if _unproven(pc) and o.get("state") not in (PROVEN, CONFIRMED):
                    waits.add(pc["id"])
                if o["kind"] == APARTMENT:
                    owner[pc["id"]].append(o["name"])
    theirs = list(seen.values())
    fills = list(unit.get("windows") or []) + list(unit.get("columns") or [])
    mine_r = runs(mine, fills) + [list(pc["rect"]) for pc in mine if pc.get("quad")]
    clip = crop_clip(mine_r if not lost else runs(mine + lost, fills) + [list(pc["rect"]) for pc in mine + lost if pc.get("quad")],
                     float(page.width), float(page.height))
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
    outer_near = _outer_near(unit, others, clip)
    def poly(c):
        return [((x - clip[0]) * k, (y - clip[1]) * k) for x, y in c]
    for pc in theirs:
        if inside(pc["rect"]):
            ink = COUNTED + (230,) if unit["kind"] == CORE and pc["id"] not in waits else GREY + (150,)
            if pc.get("quad"):
                d.polygon(poly(pc["quad"]), fill=ink)
            else:
                d.rectangle(box(pc["rect"], 1.0), fill=ink)
    for q in mine_r:
        if not any(pc.get("quad") and list(pc["rect"]) == list(q) for pc in mine):
            d.rectangle(box(q, 5.0 if unit["kind"] == WALL_TYPE else 2.0), fill=BLUE + (255,))
    for c in quads_of(mine):
        d.polygon(poly(c), fill=BLUE + (255,), outline=BLUE + (255,), width=3)
    for pc in lost:                                        # taken out by a person: crossed out, in no total
        x0, y0, x1, y1 = box(pc["rect"], 3.0)
        d.rectangle((x0, y0, x1, y1), outline=RING + (255,), width=3)
        step = max(14, img.width // 60)
        for n in range(int(max(x1 - x0, y1 - y0) // step) + 1):
            a, b = ((x0 + n * step, y1), (x0 + n * step + (y1 - y0), y0)) if x1 - x0 >= y1 - y0 else ((x0, y0 + n * step + (x1 - x0)), (x1, y0 + n * step))
            if max(a[0], b[0]) <= x1 + 1 and max(a[1], b[1]) <= y1 + 1:
                d.line((a, b), fill=RING + (255,), width=3)
    for x, y in unit.get("rings") or []:                  # a place a person marked with a No that stands
        d.ellipse(box((x, y, x, y), img.width * 0.022), outline=RING + (255,), width=max(4, img.width // 180))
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
    # THE NAME AND THE NOTE LIVE IN STRIPS ABOVE AND BELOW THE DRAWING, never on it (Roy, 2026-12-21: the name covered the
    # top of the building, so nobody could honestly say yes)
    W, label = img.width, _label_of(unit)
    st = _strips(W, label, note_for(unit, outer_near))
    fnt, top_h, lines, nf, lh, bottom_h = (st[k] for k in ("font", "top", "lines", "note_font", "line", "bottom"))
    if info is not None:                                   # where the page sits in the picture (a caller that draws on it)
        info.update(clip=list(clip), top=top_h, scale=k, width=W, drawing_height=img.height, height=top_h + img.height + bottom_h)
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


def stack_pictures(pics: Sequence[Tuple[bytes, int, int]], gap: int = 24) -> Tuple[bytes, int, int]:
    """Several question pictures one above the other (one per place an answer covers), a dark rule between them."""
    if len(pics) == 1:
        return pics[0]
    from io import BytesIO
    from PIL import Image, ImageDraw
    ims = [Image.open(BytesIO(p[0])).convert("RGB") for p in pics]
    W, H = max(i.width for i in ims), sum(i.height for i in ims) + gap * (len(ims) - 1)
    out = Image.new("RGB", (W, H), (255, 255, 255))
    y = 0
    for k, im in enumerate(ims):
        if k:
            ImageDraw.Draw(out).rectangle((0, y + gap // 2 - 2, W, y + gap // 2 + 2), fill=(40, 40, 40))
            y += gap
        out.paste(im, (0, y))
        y += im.height
    buf = BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue(), W, H


def note_for(unit: Dict[str, Any], outer_near: bool) -> str:
    """The grey line on the picture that says where the walls that are not blue are asked."""
    if unit["kind"] == WALL_TYPE:
        what = f"tagged {unit['tag']}" if unit.get("tag") else "with no tag"
        return f"Blue = the {unit['thickness_in']} in walls {what} on this floor. Grey = every other wall."
    if unit["kind"] == FLOORS:
        return "Blue = the walls of this plan. They are counted once for every floor the plan is for."
    if unit["kind"] == APARTMENT:
        return ("Ring = a place a person marked: look at it. " if unit.get("rings") else "") \
            + ("Crossed out = taken out, not a wall. " if unit.get("out_pieces") else "") \
            + ("Grey walls: a name beside one is the apartment that is asked about it; outside walls are asked separately"
                if outer_near else "Grey walls: a name beside one is the apartment that is asked about it")
    return (("Ring = a place a person marked: look at it. " if unit.get("rings") else "")
            + ("Crossed out = taken out, not a wall. " if unit.get("out_pieces") else "")
            + "Blue = the walls asked about: straight through windows and columns, whose openings are taken out later. "
            "Light blue = counted with an apartment. Grey = asked with its apartment."
            + (" A wall drawn at an angle has a gap at each window." if quads_of(unit["pieces"]) else ""))
