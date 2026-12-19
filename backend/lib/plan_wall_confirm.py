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

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

APARTMENT, CORE = "apartment", "core"
#: a wall is in the apartment whose printed name is nearest, when one is within this many points
APARTMENT_REACH_PT = 330.0
#: a wall at least this thick is an outer wall (the legend's 4"/6"/8" partitions are thinner)
OUTER_IN = 9.5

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


def geometry_hash(rows: Iterable[Dict[str, Any]]) -> str:
    """What a picture showed: the page, and every traced wall's pieces and thickness, rounded to a tenth of a point.
    Not the proof status (a better proof does not change the walls a person looked at), not row ids."""
    parts = []
    for r in rows:
        p = _p(r)
        parts.append((str(r.get("file_hash") or ""), r.get("page_number"), p.get("axis"), round(float(p.get("thick_in") or 0), 1),
                      tuple(tuple(round(float(v), 1) for v in q) for q in (p.get("pieces") or []))))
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
        elif p.get("source") == "unlayered":
            if r.get("status") != "window":
                d["walls"].append(r)
        else:
            d["layered"] = True
    return [d for d in by.values() if d["walls"] and not d["layered"]]


def units_of(d: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Split one drawing's walls into the apartments and the core. Each unit: {kind, name, names, walls, floors}."""
    apts = d["apartments"]
    units: Dict[str, Dict[str, Any]] = OrderedDict()
    core = {"kind": CORE, "name": "core", "names": [], "walls": [], "floors": []}
    for a in apts:
        units[a["name"]] = {"kind": APARTMENT, "name": a["name"], "names": list(a.get("names") or [a["name"]]),
                            "walls": [], "x": a["x"], "y": a["y"], "floors": _floors_of(a.get("names") or [a["name"]])}
    for w in d["walls"]:
        p = _p(w)
        thick = float(p.get("thick_in") or 0)
        if apts and thick < OUTER_IN:
            cx, cy = _centre(p)
            best = min(apts, key=lambda a: math.hypot(a["x"] - cx, a["y"] - cy))
            if math.hypot(best["x"] - cx, best["y"] - cy) <= APARTMENT_REACH_PT:
                units[best["name"]]["walls"].append(w)
                continue
        core["walls"].append(w)
    out = list(units.values())
    if core["walls"]:
        out.append(core)
    return [u for u in out if u["walls"]]


def _unproven(w: Dict[str, Any]) -> bool:
    return w.get("status") == "unproven"


def questions(rows: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Every unit of every traced drawing with its state, and the questions to ask.

    -> {"units": [...], "questions": [...biggest first], "drawings": n}. A unit: {id, kind, name, state,
    walls (row ids), lf, lf_unproven, geometry_hash, drawing, floors, ...}. Only a unit with an unproven wall is
    ASKED (a unit whose walls are all proven already is state `proven` and has no question)."""
    units: List[Dict[str, Any]] = []
    for d in drawings([r for r in rows if _p(r).get("source") == "unlayered" or _p(r).get("kind") == "oracle_proof"]):
        for u in units_of(d):
            ws = u["walls"]
            lf = sum(float(_p(w).get("lf") or 0) for w in ws)
            lf_un = sum(float(_p(w).get("lf") or 0) for w in ws if _unproven(w))
            uid = f"{d['key']}:{u['kind']}:{u['name']}"
            gh = geometry_hash(ws)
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
                   "wall_ids": [str(w.get("_id") or "") for w in ws], "walls": ws, "geometry_hash": gh,
                   "lf": round(lf, 2), "lf_unproven": round(lf_un, 2), "needs_answer": lf_un > 0}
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
                 f"Apartment {u['name']} on the typical plan for {floors_label(u['floors'])}")
        extra = (f" This one drawing is the typical plan for floors {', '.join(str(f) for f in u['floors'])}: "
                 f"your answer covers apartments {', '.join(u['names'])}.") if u["typical"] else ""
        help_ = ("Look at the picture. Every wall inside the apartment should have a blue line on it. Walls of the "
                 "neighbouring apartments are grey: ignore them." + extra)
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
    a = u.get("answer")
    st = u["state"]
    return {"kind": "wall_confirm", "id": u["id"], "group_id": "walls", "spot_id": u["id"], "number": number, "of": of,
            "name": u["name"], "unit": u["kind"], "title": u["title"], "floors": u["floors"], "typical": u["typical"],
            "sheet": u["sheet"], "lf": u["lf"], "lf_unproven": u["lf_unproven"], "geometry_hash": u["geometry_hash"],
            **w, "buttons": dict(BUTTONS),
            "finishes": f"Yes adds about {u['lf_unproven']:.0f} ft of wall to the takeoff.",
            "answer": (YES if st == CONFIRMED else NO if st == MISSING else
                       NOT_SURE if (a and a.get("answer") == NOT_SURE and not u["stale"]) else None),
            "state": st, "reason": u["reason"], "stale": u["stale"],
            "provenance": provenance(a) if a and not u["stale"] else ""}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any) -> Dict[str, Any]:
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "geometry_hash": u["geometry_hash"], "unit": u["kind"], "name": u["name"], "floors": u["floors"],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


# ── the takeoff ─────────────────────────────────────────────────────────────

def floor_name(d_floors: Sequence[int], floor: Any, sheet_title: Any) -> str:
    if len(d_floors) > 1:
        return "floors " + ", ".join(str(f) for f in d_floors[:-1]) + " and " + str(d_floors[-1]) + " (typical plan)"
    m = re.match(r"FLOOR[_ ]?(\d+)", str(floor or ""), re.I)
    if m:
        return f"{_ordinal(int(m.group(1)))} floor"
    return str(sheet_title or "floor").strip().title()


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
            for u in us:
                for w in u["walls"]:
                    by_type[wall_type_of(w)] += float(_p(w).get("lf") or 0)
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


def render_crop(page: Any, unit: Dict[str, Any], others: Sequence[Dict[str, Any]], *, width_px: int = 1100):
    """The picture of one question: a PNG of the part of the drawing round the unit's walls, FADED; the unit's every
    traced wall in ONE strong blue (proven or not: a person confirms the whole outline); the other units' walls
    grey; the unit's name large in the corner. `page`: a lib.plan_page.PlanPage. -> (png bytes, width, height)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    mine = [q for w in unit["walls"] for q in (_p(w).get("pieces") or [])]
    theirs = [q for o in others for w in o["walls"] for q in (_p(w).get("pieces") or [])]
    pad = 60.0
    x0 = min(q[0] for q in mine) - pad
    y0 = min(q[1] for q in mine) - pad
    x1 = max(q[2] for q in mine) + pad
    y1 = max(q[3] for q in mine) + pad
    if x1 - x0 < 260:
        c = (x0 + x1) / 2
        x0, x1 = c - 130, c + 130
    if y1 - y0 < 260:
        c = (y0 + y1) / 2
        y0, y1 = c - 130, c + 130
    clip = (max(0.0, x0), max(0.0, y0), min(float(page.width), x1), min(float(page.height), y1))
    dpi = max(36, int(72 * width_px / max(1.0, clip[2] - clip[0])))
    img = page.render(clip, dpi).convert("RGB")
    img = Image.blend(img, Image.new("RGB", img.size, (255, 255, 255)), FADE)
    k = img.width / (clip[2] - clip[0])
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)

    def box(q, grow):
        return ((q[0] - clip[0]) * k - grow, (q[1] - clip[1]) * k - grow, (q[2] - clip[0]) * k + grow, (q[3] - clip[1]) * k + grow)
    for q in theirs:
        if q[2] >= clip[0] and q[0] <= clip[2] and q[3] >= clip[1] and q[1] <= clip[3]:
            d.rectangle(box(q, 1.0), fill=GREY + (150,))
    for q in mine:
        d.rectangle(box(q, 2.0), fill=BLUE + (255,))
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    dr = ImageDraw.Draw(img)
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
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue(), img.width, img.height
