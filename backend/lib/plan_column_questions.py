"""IS THIS A COLUMN? A PERSON ANSWERS FOR THE OUTLINES THE STRUCTURAL READER COULD NOT MEASURE (ruling 2026-12-22).

The structural reader (lib.plan_structural, lib.plan_structural_concrete) lists every concrete-textured outline it could
not measure - not rectilinear, not splittable into rectangles, no single scale on the sheet - in its pair's `skipped`
list (each {what, why, at, box, size_in}). lib.plan_column_proof drops those that cannot be a column (a closed list of
reasons, and any outline bigger than a column could be). A floor with ANY other skipped outline is refused: a column the
reader skipped would go uncounted. This module turns each of them into ONE picture yes / no question:

  "Is this a column?" - the structural sheet's crop round the outline, beside the architect's crop of the same place.
  ONE QUESTION PER PLACE: the same outline at the same place on several floors (a typical structural plan, or the
  same note drawn on every floor's sheet) is one question, never the same look asked twice.

THE ANSWER: yes | no | not_sure, stored with who gave it, their role and when (own collection): ONE document per place
(a deterministic _id, answer_doc_id), its `rev` checked inside the update's filter (server: a missing or stale rev, or an
evidence hash other than the picture's, is 409 naming who answered). An answer is BOUND to its place by OVERLAP - its
stored places against the outlines read now - never by a rounded coordinate, so a re-read that shifts an outline by a
fraction of a point keeps it. It APPLIES while the outlines are the same evidence (same sheets, centres within EVIDENCE_PT,
sizes within EVIDENCE_IN, the same reasons); a re-read that changes them keeps the answer but it no longer applies: the
question comes back (`stale`).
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

from lib.plan_dates import day_words

COLLECTION = "plan_column_answers"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
BUTTONS = {YES: "Yes, it is a column", NO: "No, it is not a column", NOT_SURE: "Not sure"}
#: ... under a question about several of them
BUTTONS_MANY = {YES: "Yes, they are all columns", NO: "No, they are not columns", NOT_SURE: "Not sure"}
SIZE_NOT_MEASURED = "size not measured"

#: two skipped outlines on different floors' sheets are the SAME place when they lie this close on their architectural
#: sheets (points; a set's floor plans share one frame to a few points - Baily's five floors agree to 3 pt)
GROUP_PT = 6.0
#: ... and their measured sizes agree to this (inches, each side), or neither has a size
SIZE_AGREE_IN = 2.0

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager", "sm": "Site Manager"}

#: an answer still applies to a re-read outline whose centre moved at most this far (points) and whose size changed at most
#: this much (inches, each side), its sheets and reasons the same
EVIDENCE_PT = 1.0
EVIDENCE_IN = 0.25


def answer_doc_id(project_id: Any, question_id: Any) -> str:
    """THE _id of a place's one answer document: a function of the project and the question (the place) only."""
    return "colq:" + hashlib.sha1(f"{project_id}|{question_id}".encode()).hexdigest()[:24]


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


def _same_look_apart(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two entities at different places of ONE page that look the same: the same reason, track and sheet, both measured and
    their sizes agreeing to SIZE_AGREE_IN. They are asked together ("Are these 2 columns?", every picture shown); an
    outline with no measured size is never grouped by look."""
    if a.get("track") != b.get("track") or (a.get("why") or "") != (b.get("why") or ""):
        return False
    if str(a.get("sheet") or "") != str(b.get("sheet") or ""):
        return False
    sa, sb = _size(a), _size(b)
    return sa is not None and sb is not None and all(abs(x - y) <= SIZE_AGREE_IN for x, y in zip(sa, sb))


def places_of(u: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The unit's distinct places: its members on its first page (each place is asked about on every floor it is on)."""
    k0 = u["pages"][0]
    return [e for e, k in zip(u["members"], u["pages"]) if k == k0]


def _sig(e: Dict[str, Any]) -> list:
    return [str(e.get("sheet") or ""), [round(float(v), 1) for v in e["at"]],
            [round(float(v), 1) for v in (e.get("box") or [])], list(_size(e) or ()), str(e.get("why") or "")]


def _place_of(e: Dict[str, Any]) -> Dict[str, Any]:
    """What an answer stores of one outline it was given about: enough to find it again by overlap and to tell whether it
    is still the same evidence."""
    return {"src": _source(e), "s_sheet": e.get("sheet"), "a_sheet": (e.get("a_sheet") or {}).get("sheet_number"),
            "at": [round(float(v), 2) for v in e["at"]],
            "box": [round(float(v), 2) for v in e["box_a"]] if e.get("box_a") else None,
            "size_in": list(_size(e) or ()) or None, "why": str(e.get("why") or ""), "track": e.get("track")}


def _source(e: Dict[str, Any]) -> Optional[List[str]]:
    """The very drawings an outline was read from (both files' content and pages), or None where they are not all said."""
    got = [str((e.get(side) or {}).get(k) or "") for side in ("s_page", "a_sheet") for k in ("file_hash", "page_number")]
    return got if all(got) else None


def _same_set(pl: Dict[str, Any], e: Dict[str, Any]) -> bool:
    """AN ANSWER IS ABOUT THE SET OF DRAWINGS IT WAS GIVEN ON: the stored place's track is the outline's, or both were
    read from the very same files and pages. A stored place that says no track is not guessed."""
    if not pl.get("track"):
        return False
    return str(pl["track"]) == str(e.get("track") or "") or (pl.get("src") is not None and pl["src"] == _source(e))


def _place_poly(pl: Dict[str, Any]):
    from shapely.geometry import Point, box as _box
    if pl.get("box"):
        return _box(*pl["box"])
    return Point(pl["at"]).buffer(4.0, cap_style=3)


def _binds(pl: Dict[str, Any], e: Dict[str, Any]) -> bool:
    """A stored place is this outline's when they are on the same sheets and OVERLAP (never a rounded coordinate)."""
    from lib.plan_column_proof import _box_poly, _overlaps
    if not _same_set(pl, e):
        return False
    if str(pl.get("s_sheet") or "") != str(e.get("sheet") or ""):
        return False
    if str(pl.get("a_sheet") or "") != str((e.get("a_sheet") or {}).get("sheet_number") or ""):
        return False
    return _overlaps(_place_poly(pl), _box_poly(e)) or math.dist(pl["at"], e["at"]) <= EVIDENCE_PT


def _same_evidence(pl: Dict[str, Any], e: Dict[str, Any]) -> bool:
    if math.dist(pl["at"], e["at"]) > EVIDENCE_PT or str(pl.get("why") or "") != str(e.get("why") or ""):
        return False
    sa, sb = (tuple(sorted(pl["size_in"])) if pl.get("size_in") else None), _size(e)
    if (sa is None) != (sb is None):
        return False
    return sa is None or all(abs(x - y) <= EVIDENCE_IN for x, y in zip(sa, sb))


def bound_answer(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The stored answer of this unit's place: the one whose stored places are of its set of drawings and overlap its
    outlines, or the one stored under this very question id (whether that one still applies is state()'s to say; it is
    bound so that it can be answered over). Several: one that binds, then this very question id, then the latest rev."""
    hits = []
    for a in (answers or {}).values():
        pls = a.get("places") or []
        binds = bool(pls) and all("why" in pl for pl in pls) and any(_binds(pl, e) for pl in pls for e in u["members"])
        if binds or str(a.get("question_id")) == u["id"]:
            hits.append((binds, a))
    if not hits:
        return None
    return max(hits, key=lambda h: (str(h[1].get("question_id")) == u["id"], h[0], int(h[1].get("rev") or 0),
                                    str(h[1].get("answered_at") or "")))[1]


def units(pages: Dict[tuple, Dict[str, Any]], project_id: Any = "",
          answers: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The questions: every skipped outline ENTITY of `pages` (lib.plan_column_proof.structure_by_page: overlapping outlines
    already one) grouped by place - the same look on different pages is one unit - and by look: entities at different places of
    the same pages that look the same (_same_look_apart) are ONE unit, asked "Are these N columns?" with every picture.
    Each entry of the pages gets `unit` (the unit's id). A unit whose place a stored answer binds (by overlap) takes that
    answer's question id, so the answer's one document stays the place's. Ids are unique.
    -> [{"id", "geometry_hash", "members": [entry], "pages": [page key], "answer_doc"}], in sheet order."""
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
    # THE SAME LOOK AT SEVERAL PLACES OF ONE PAGE is one question with every picture (coordinator 2026-12-22): places on
    # the same pages that look the same are merged, whatever order the reader listed them in
    # (transitively, so the grouping does not depend on the order the reader listed them in)
    parent = list(range(len(out)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(len(out)):
        for j in range(i + 1, len(out)):
            if sorted(map(str, set(out[i]["pages"]))) == sorted(map(str, set(out[j]["pages"]))) \
                    and _same_look_apart(out[i]["members"][0], out[j]["members"][0]):
                parent[find(i)] = find(j)
    by_root: Dict[int, Dict[str, Any]] = {}
    for i, u in enumerate(out):
        g = by_root.setdefault(find(i), {"members": [], "pages": []})
        g["members"] += u["members"]
        g["pages"] += u["pages"]
    merged = list(by_root.values())
    for g in merged:                      # members in page order, then place order
        order = sorted(range(len(g["members"])), key=lambda i: (str(g["pages"][i]), round(g["members"][i]["at"][1], 1),
                                                                 round(g["members"][i]["at"][0], 1)))
        g["members"] = [g["members"][i] for i in order]
        g["pages"] = [g["pages"][i] for i in order]
    out = sorted(merged, key=lambda g: (str(g["pages"][0]), round(g["members"][0]["at"][1], 1),
                                        round(g["members"][0]["at"][0], 1)))
    taken: Dict[str, int] = {}
    for u in out:
        first = u["members"][0]
        key = repr([str(project_id), str(first.get("track") or ""), str(first.get("why") or ""),
                    [round(float(v)) for v in first["at"]], str(first.get("sheet") or "")])
        base = "col_" + hashlib.sha1(key.encode()).hexdigest()[:16]
        n = taken.get(base, 0)
        taken[base] = n + 1
        u["id"] = base if n == 0 else f"{base}_{n + 1}"
        u["geometry_hash"] = hashlib.sha1(repr(sorted(repr(_sig(e)) for e in u["members"])).encode()).hexdigest()[:16]
    # bind the stored answers by overlap: a unit takes the id its place's answer was given under (one answer, one unit)
    used = set()
    for u in out:
        a = bound_answer(u, answers or {})
        if a is not None and str(a.get("question_id")) not in used and \
                not any(x["id"] == str(a.get("question_id")) for x in out if x is not u):
            u["id"] = str(a.get("question_id"))
            used.add(u["id"])
            u["answer_doc"] = a
        else:
            u["answer_doc"] = None
    for u in out:
        for e in u["members"]:
            e["unit"] = u["id"]
    return out


def _the_answer(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The answer bound to the unit when it was built from these same answers (units()), else bound now by overlap."""
    a = u.get("answer_doc")
    if a is not None and any(a is b for b in (answers or {}).values()):
        return a
    return bound_answer(u, answers or {})


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], bool]:
    """(the answer that applies - yes / no / not_sure - or None, stale). The answer bound to the unit's place (by overlap)
    applies while its stored places are the same evidence as the outlines read now, one to one; an older answer with no
    stored places applies while its geometry hash is the unit's. Otherwise it no longer applies (`stale`): asked again."""
    a = _the_answer(u, answers)
    if not a:
        return None, False
    pls = a.get("places") or []
    if not pls or not all(pl.get("track") for pl in pls):
        return None, False               # which set it was given on is not stored: unanswered, never guessed
    if all("why" in pl for pl in pls):
        ms = list(u["members"])
        ok = len(pls) == len(ms)
        for pl in pls:
            hit = next((e for e in ms if _binds(pl, e) and _same_evidence(pl, e)), None)
            if hit is None:
                ok = False
                break
            ms.remove(hit)
        if not ok:
            return None, True
    elif a.get("geometry_hash") != u["geometry_hash"] \
            or not all(any(_same_set(pl, e) for e in u["members"]) for pl in pls):
        return None, True
    return (a.get("answer") if a.get("answer") in ANSWERS else None), False


def rev_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    """The rev of the place's one answer document (0: none yet; an older document with no rev counts as 1)."""
    a = _the_answer(u, answers)
    return 0 if not a else int(a.get("rev") or 1)


def drawings_of(u: Dict[str, Any]) -> list:
    """The drawings the question's picture is cut from: for every outline both files, pages and contents, and the
    registration that lays one on the other."""
    return [[str((e.get("s_page") or {}).get(k) or "") for k in ("file_id", "page_number", "file_hash")] +
            [str((e.get("a_sheet") or {}).get(k) or "") for k in ("file_id", "page_number", "file_hash")] +
            [round(float(e.get("dx") or 0.0), 2), round(float(e.get("dy") or 0.0), 2)] + [round(float(e[k]), 4) for k in ("ratio", "rotation") if e.get(k)]
            for e in u["members"]]


def evidence_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    """What the question's picture showed and what answer stood when it was made: the outlines (geometry hash), the pages
    the crop is cut from and the place's answer rev. The screen echoes it back; any other is 409."""
    return hashlib.sha1(repr([u["id"], u["geometry_hash"], drawings_of(u), rev_of(u, answers)]).encode()).hexdigest()[:16]


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").title() or "Unknown")


def provenance(a: Dict[str, Any]) -> str:
    return f"answered by {a.get('answered_by_name')}, {role_name(a.get('answered_by_role'))}, {day_words(a.get('answered_at'))}"


#: why the reader could not measure it, in plain words (the reader's own reason is kept on the stored answer's places)
PLAIN_WHY = (("not rectilinear", "its shape is not a rectangle"),
             ("could not be split into rectangles", "its shape could not be split into rectangles"),
             ("no single scale", "the sheet prints no single scale, so its size is unknown"))


def plain_why(why: Any) -> str:
    """the reason in plain words, or "" where there is none beside "could not measure" itself"""
    w = str(why or "")
    return next((p for k, p in PLAIN_WHY if k in w), "")


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int, of: int) -> Dict[str, Any]:
    """One question as the questions screen shows it."""
    first = u["members"][0]
    sheets = [str(e.get("sheet") or "") for e in u["members"]]
    floors = [str((e.get("a_sheet") or {}).get("sheet_number") or "") for e in u["members"]]
    ans, stale = state(u, answers)
    sz = _size(first)
    size_words = f"about {sz[0]:.0f} x {sz[1]:.0f} in" if sz else ""
    in_brackets = "; ".join(x for x in (plain_why(first.get("why")), size_words) if x)
    n_places = len(places_of(u)) if u.get("pages") else 1
    these = n_places > 1
    fl_u = list(dict.fromkeys(floors))
    many = len(fl_u) > 1
    where = (f"{sheets[0]} (structural) beside {floors[0]} (architect)" if not many else
             f"The same place on {len(fl_u)} floors: {', '.join(fl_u)}")
    if these:
        where = (f"{n_places} places that look the same on {sheets[0]} (structural) beside {floors[0]} (architect)" +
                 (f", on {len(fl_u)} floors: {', '.join(fl_u)}" if many else ""))
    return {"kind": "column_confirm", "id": u["id"], "group_id": "columns", "spot_id": u["id"], "number": number, "of": of,
            # which drawings its picture is cut from: the screen keeps a picture for these, and fetches it again for others
            "picture_hash": hashlib.sha1(repr(drawings_of(u)).encode()).hexdigest()[:16],
            "title": f"the outline{'s' if these else ''} on {sheets[0]}",
            "question": f"Are these {n_places} columns?" if these else "Is this a column?", "places": n_places,
            "where": where,
            "help": ((f"The structural drawing (left of each picture) draws {n_places} concrete outlines that look the "
                      f"same and that the app could not measure" if these else
                      "The structural drawing (left) draws a concrete outline here that the app could not measure") +
                     (f" ({in_brackets})" if in_brackets else "") + f". The architect's drawing of the same place"
                     f"{'s' if these else ''} is on the right. Yes counts {'them' if these else 'it'} as "
                     f"{'columns' if these else 'a column'} of the structural plan, with {'their' if these else 'its'} "
                     f"size left to be measured. No leaves {'them' if these else 'it'} out." +
                     (f" Your answer covers {'these places' if these else 'this place'} on {len(fl_u)} floors "
                      f"({', '.join(fl_u)})." if many else "")),
            "finishes": ("Answering finishes the column count of " + (f"{len(fl_u)} floors" if many else floors[0])
                         + f". A Yes counts the column{'s' if these else ''}; size and formwork stay to be measured."),
            "floors": floors, "sheets": sheets, "geometry_hash": u["geometry_hash"], "buttons": dict(BUTTONS_MANY if these else BUTTONS),
            "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers),
            "answer": ans, "stale": stale,
            "answered_by": str((_the_answer(u, answers) or {}).get("answered_by_name") or "") if ans and not stale else "",
            "provenance": provenance(_the_answer(u, answers) or {}) if ans and not stale else ""}


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answer: str, *, user_id: str, name: str,
                role: str, now: Any) -> Dict[str, Any]:
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer,
            "geometry_hash": u["geometry_hash"], "places": [_place_of(e) for e in u["members"]],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


def questions(wall_rows: Sequence[Dict[str, Any]], structure_rows: Sequence[Dict[str, Any]],
              answers: Dict[str, Dict[str, Any]], project_id: Any = "") -> List[Dict[str, Any]]:
    """The units that decide a floor's count: every one with a member inside a drawing the takeoff counts columns in
    (lib.plan_column_proof.decide), in sheet order. -> units with `state` and `stale`."""
    from lib import plan_column_proof as _cp
    d = _cp.decide(wall_rows, structure_rows, answers, project_id=project_id)
    # only a floor that answering CAN finish asks (one refused for another reason, or with no single scale, says so instead)
    wanted = {e["unit"] for fl in d["pages"].values() if fl.get("askable") for e in fl.get("skipped_all") or []
              if e.get("unit")}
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
    from PIL import Image
    rows_ = [_crop_row(s_page, a_page, e, height_px) for e in (places_of(u) if u.get("pages") else u["members"][:1])]
    gap = 16
    w = max(r.width for r in rows_)
    h = sum(r.height for r in rows_) + gap * (len(rows_) - 1)
    out = Image.new("RGB", (w, h), (255, 255, 255))
    y = 0
    for r in rows_:                        # every place of the question, one row each
        out.paste(r, (0, y))
        y += r.height + gap
    buf = BytesIO()
    out.save(buf, "PNG")
    return buf.getvalue(), w, h


def _crop_row(s_page: Any, a_page: Any, e: Dict[str, Any], height_px: int):
    """One place: the structural crop beside the architect's, the outline boxed in red on both."""
    from PIL import Image, ImageDraw
    from lib.plan_align import to_arch_point, to_sheet_point
    from lib.plan_column_proof import laid_box
    e = dict(e, dx=float(e.get("dx") or 0.0), dy=float(e.get("dy") or 0.0))
    s_box = e.get("box")
    s_at = to_sheet_point(*e["at"], e)
    a_box = laid_box(s_box, e, to_arch_point) if s_box else None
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
    return out
