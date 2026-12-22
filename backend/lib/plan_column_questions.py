"""IS THIS A COLUMN? A PERSON ANSWERS FOR THE OUTLINES THE STRUCTURAL READER COULD NOT MEASURE (ruling 2026-12-22).

The structural reader (lib.plan_structural, lib.plan_structural_concrete) lists every concrete-textured outline it could
not measure - not rectilinear, not splittable into rectangles, no single scale on the sheet - in its pair's `skipped`
list (each {what, why, at, box, size_in}). lib.plan_column_proof drops those that cannot be a column (a closed list of
reasons, and any outline bigger than a column could be). A floor with ANY other skipped outline is refused: a column the
reader skipped would go uncounted. This module turns each of them into ONE picture yes / no question:

  "Is this a column?" - the structural sheet's crop round the outline, beside the architect's crop of the same place.
  ONE QUESTION PER PLACE: the same outline at the same place on several floors (a typical structural plan, or the
  same note drawn on every floor's sheet) is one question, never the same look asked twice.

THE ANSWER: yes | no | not_sure, stored with who gave it, their role and when (own collection), bound to a hash of the
outlines the picture showed. A later read that changes them keeps the answer but it no longer applies: the question
comes back; a submit against an old picture is refused (409).
  yes       the outline is a structural column whose size the drawings do not measure: it COUNTS, its size, length
            around and formwork are refused ("size not measured")
  no        it is not a column: it is left out
  not_sure  still open: the floor stays refused
A floor's columns are counted only when every such question on it is answered yes or no.
Pure: no database, no network, no PDF (render_crop draws on pages it is handed).
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

COLLECTION = "plan_column_answers"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
BUTTONS = {YES: "Yes, it is a column", NO: "No, it is not a column", NOT_SURE: "Not sure"}
SIZE_NOT_MEASURED = "size not measured"

#: two skipped outlines on different floors' sheets are the SAME place when they lie this close on their architectural
#: sheets (points; a set's floor plans share one frame to a few points - Baily's five floors agree to 3 pt)
GROUP_PT = 6.0
#: ... and their measured sizes agree to this (inches, each side), or neither has a size
SIZE_AGREE_IN = 2.0

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}


def _size(e: Dict[str, Any]) -> Optional[Tuple[float, float]]:
    s = e.get("size_in")
    if not s or len(s) != 2 or s[0] is None or s[1] is None:
        return None
    a, b = sorted(float(v) for v in s)
    return (a, b)


def _same_look(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    if a.get("track") != b.get("track") or (a.get("why") or "") != (b.get("why") or ""):
        return False
    if math.dist(a["at"], b["at"]) > GROUP_PT:
        return False
    sa, sb = _size(a), _size(b)
    if (sa is None) != (sb is None):
        return False
    return sa is None or all(abs(x - y) <= SIZE_AGREE_IN for x, y in zip(sa, sb))


def _sig(e: Dict[str, Any]) -> list:
    return [str(e.get("sheet") or ""), [round(float(v), 1) for v in e["at"]],
            [round(float(v), 1) for v in (e.get("box") or [])], list(_size(e) or ()), str(e.get("why") or "")]


def units(pages: Dict[tuple, Dict[str, Any]], project_id: Any = "") -> List[Dict[str, Any]]:
    """The questions: every skipped outline of `pages` (lib.plan_column_proof.structure_by_page) grouped by place - the same
    look on different pages is one unit; two outlines on one page never are. Each entry of the pages gets `unit` (the
    unit's id). -> [{"id", "geometry_hash", "members": [entry], "pages": [page key]}], in sheet order."""
    entries = []
    for k, pg in sorted(pages.items(), key=lambda kv: str(kv[0])):
        for e in pg.get("skipped") or []:
            entries.append((k, e))
    out: List[Dict[str, Any]] = []
    for k, e in entries:
        u = next((u for u in out if k not in u["pages"] and _same_look(u["members"][0], e)), None)
        if u is None:
            u = {"members": [], "pages": []}
            out.append(u)
        u["members"].append(e)
        u["pages"].append(k)
    for u in out:
        first = u["members"][0]
        key = repr([str(project_id), str(first.get("track") or ""), str(first.get("why") or ""),
                    [round(float(v)) for v in first["at"]], str(first.get("sheet") or "")])
        u["id"] = "col_" + hashlib.sha1(key.encode()).hexdigest()[:16]
        u["geometry_hash"] = hashlib.sha1(repr(sorted(repr(_sig(e)) for e in u["members"])).encode()).hexdigest()[:16]
        for e in u["members"]:
            e["unit"] = u["id"]
    return out


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], bool]:
    """(the answer that applies - yes / no / not_sure - or None, stale): an answer bound to another picture (the outlines
    were read again) no longer applies."""
    a = (answers or {}).get(u["id"])
    if not a:
        return None, False
    if a.get("geometry_hash") != u["geometry_hash"]:
        return None, True
    return (a.get("answer") if a.get("answer") in ANSWERS else None), False


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").title() or "Unknown")


def provenance(a: Dict[str, Any]) -> str:
    when = a.get("answered_at")
    try:
        w = when.strftime("%b %d, %Y").replace(" 0", " ")
    except Exception:
        w = str(when or "")[:10]
    return f"answered by {a.get('answered_by_name')}, {role_name(a.get('answered_by_role'))}, {w}"


#: why the reader could not measure it, in plain words (the reader's own reason is kept on the stored answer's places)
PLAIN_WHY = (("not rectilinear", "its shape is not a rectangle"),
             ("could not be split into rectangles", "its shape could not be split into rectangles"),
             ("no single scale", "the sheet prints no single scale, so its size is unknown"))


def plain_why(why: Any) -> str:
    w = str(why or "")
    return next((p for k, p in PLAIN_WHY if k in w), "the app could not measure it")


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    """One question as the questions screen shows it."""
    first = u["members"][0]
    sheets = [str(e.get("sheet") or "") for e in u["members"]]
    floors = [str((e.get("a_sheet") or {}).get("sheet_number") or "") for e in u["members"]]
    ans, stale = state(u, answers)
    sz = _size(first)
    size_words = (f"about {sz[0]:.0f} x {sz[1]:.0f} in" if sz else "its size could not be measured")
    many = len(u["members"]) > 1
    where = (f"{sheets[0]} (structural) beside {floors[0]} (architect)" if not many else
             f"The same place on {len(u['members'])} floors: {', '.join(floors)}")
    return {"kind": "column_confirm", "id": u["id"], "group_id": "columns", "spot_id": u["id"], "number": number, "of": of,
            "title": f"the outline on {sheets[0]}", "question": "Is this a column?",
            "where": where,
            "help": (f"The structural drawing (left) draws a concrete outline here that the app could not measure "
                     f"({plain_why(first.get('why'))}; {size_words}). The architect's drawing of the same place "
                     f"is on the right. Yes counts it as a column of the structural plan, with its size left to be "
                     f"measured. No leaves it out." + (f" Your answer covers this place on {len(u['members'])} floors "
                                                       f"({', '.join(floors)})." if many else "")),
            "finishes": ("Answering finishes the column count of " + (f"{len(u['members'])} floors" if many else floors[0])
                         + ". A Yes counts the column; its size and formwork stay to be measured."),
            "floors": floors, "sheets": sheets, "geometry_hash": u["geometry_hash"], "buttons": dict(BUTTONS),
            "answer": ans, "stale": stale,
            "provenance": provenance((answers or {}).get(u["id"]) or {}) if ans and not stale else ""}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any) -> Dict[str, Any]:
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "geometry_hash": u["geometry_hash"],
            "places": [{"s_sheet": e.get("sheet"), "a_sheet": (e.get("a_sheet") or {}).get("sheet_number"),
                        "at": [round(float(v), 1) for v in e["at"]]} for e in u["members"]],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


def questions(wall_rows: Sequence[Dict[str, Any]], structure_rows: Sequence[Dict[str, Any]],
              answers: Dict[str, Dict[str, Any]], project_id: Any = "") -> List[Dict[str, Any]]:
    """The units that decide a floor's count: every one with a member inside a drawing the takeoff counts columns in
    (lib.plan_column_proof.decide), in sheet order. -> units with `state` and `stale`."""
    from lib import plan_column_proof as _cp
    d = _cp.decide(wall_rows, structure_rows, answers, project_id=project_id)
    wanted = {e["unit"] for fl in d["pages"].values() for e in fl.get("skipped_all") or [] if e.get("unit")}
    out = []
    for u in d.get("units") or []:
        if u["id"] in wanted:
            st, stale = state(u, answers)
            out.append({**u, "state": st, "stale": stale})
    return out


# ── the picture ─────────────────────────────────────────────────────────────

#: the crop round an outline: its box grown by this much each way (points), and never smaller than MIN_SPAN_PT across
GROW_PT = 40.0
MIN_SPAN_PT = 140.0
RED = (214, 40, 40)


def crop_box(box: Sequence[float], at: Sequence[float], page_w: float, page_h: float) -> Tuple[float, float, float, float]:
    if box and len(box) == 4:
        x0, y0, x1, y1 = (float(v) for v in box)
    else:
        x0 = x1 = float(at[0])
        y0 = y1 = float(at[1])
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hw = max((x1 - x0) / 2.0 + GROW_PT, MIN_SPAN_PT / 2.0)
    hh = max((y1 - y0) / 2.0 + GROW_PT, MIN_SPAN_PT / 2.0)
    return (max(0.0, cx - hw), max(0.0, cy - hh), min(page_w, cx + hw), min(page_h, cy + hh))


def render_crop(s_page: Any, a_page: Any, u: Dict[str, Any], *, height_px: int = 520):
    """The structural crop round the outline (its box in red) beside the architect's crop of the same place (the same
    box, moved by the registration, in red). -> (png bytes, width, height)."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    e = u["members"][0]
    dx, dy = float(e.get("dx") or 0.0), float(e.get("dy") or 0.0)
    s_box = e.get("box")
    s_at = (e["at"][0] + dx, e["at"][1] + dy)
    a_box = [s_box[0] - dx, s_box[1] - dy, s_box[2] - dx, s_box[3] - dy] if s_box else None
    tiles = []
    for page, box, at in ((s_page, s_box, s_at), (a_page, a_box, e["at"])):
        clip = crop_box(box, at, float(page.width), float(page.height))
        dpi = max(36, int(72 * height_px / max(1.0, clip[3] - clip[1])))
        img = page.render(clip, dpi).convert("RGB")
        k = img.height / max(1.0, clip[3] - clip[1])
        d = ImageDraw.Draw(img)
        if box:
            d.rectangle(((box[0] - clip[0]) * k - 4, (box[1] - clip[1]) * k - 4,
                         (box[2] - clip[0]) * k + 4, (box[3] - clip[1]) * k + 4), outline=RED, width=4)
        else:
            x, y = (at[0] - clip[0]) * k, (at[1] - clip[1]) * k
            d.ellipse((x - 30, y - 30, x + 30, y + 30), outline=RED, width=4)
        tiles.append(img)
    gap = 16
    w = sum(t.width for t in tiles) + gap
    h = max(t.height for t in tiles)
    out = Image.new("RGB", (w, h), (255, 255, 255))
    out.paste(tiles[0], (0, 0))
    out.paste(tiles[1], (tiles[0].width + gap, 0))
    buf = BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue(), w, h
