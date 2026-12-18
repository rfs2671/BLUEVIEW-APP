"""ASK A PERSON WHAT THE DRAWING READ CANNOT SETTLE (operator, 2026-12-17).

    "why for any uncertainty wont ask to have clear confident answers for human
    in the loop? few questions that really cant get by himself...."

WHAT IS ASKED. Only a refusal a person can settle by LOOKING at the drawing:
the pass refuses a tag on a floor when the text layer prints it more often
than a tag symbol was read for (set health `tag_count_refused`: "D36 on
A-102.00: 9 tag symbols read, 14 printed"). The pass knows how many it could
not read; this module finds WHERE (the text layer's words with no symbol round
them: lib.plan_tag_symbols.unseated_labels) and asks, for each place, one
yes/no question over a crop of that exact spot: "Is this a D36 door?"

NEVER ASKED
  * what the app proved: a floor the pass counted is not a question;
  * a refusal whose live re-read does not reproduce the pass's own numbers (the
    group is `unmatched`: the places cannot be told from what the pass refused,
    so nothing is asked and the refusal stands);
  * anything that needs more than reading the drawing.

THE ANSWER. yes - a tag of that type is printed here and counts; no - the
printed word is not that tag (a note, a dimension, another thing); not sure -
the spot stays refused and the floor stays refused. A floor's count becomes a
figure only when EVERY spot of that tag on that sheet is answered yes or no:
the app's own symbol reads (the ones the pass dropped because the sheet was
short) plus the yes answers. Each answer keeps who gave it, their role, and the
date. The figure is NEVER presented as the app's own reading:

    "counted by <name>, <role>, <date>: confirmed by a person from the drawing"

KEPT PER PAGE HASH AND SPOT. A group is keyed by the project, the drawing set,
the sheet, the tag and the PAGE HASH (the file's content hash and the page
number). A re-read of unchanged drawings keeps the answers; a changed drawing
has a new hash, the old group is voided (kept, never applied) and the spots are
asked again.

WHERE IT ENTERS. `apply_to_records` is the one place a person-confirmed count
joins the evidence the gate, the takeoff (xlsx / plain / PDF) and the chat all
read (server._glyph_evidence): it adds the located rows - marked
`payload.person_confirmed`, count_basis "person" for the person's and
"tag_symbol" for the app's - raises the census by exactly those rows, and
withdraws the `tag_count_refused` item they answer. A building total then
follows the existing rule untouched: it is a figure only when every floor is
counted (by the app or by a person), and its line says which.

Pure: no database, no network. The routes, the page read and the audit are
server.py's.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

COLLECTION = "plan_spot_questions"
KIND = "tag_count_refused"

YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)

PENDING, READY, UNMATCHED, VOID = "pending", "ready", "unmatched", "void"

#: how a person-counted row is marked (count_basis) and its payload key
PERSON_BASIS = "person"
PERSON_KEY = "person_confirmed"

#: the sentence every presentation of a person's count ends with
PERSON_SAYS = "confirmed by a person from the drawing"

#: the first ordinal of a row a person's count adds to a page (no pass row has one)
ORDINAL_BASE = 900000

#: a batch of questions is about this many spots (a group is never split: a
#: floor's count needs every one of its spots)
BATCH = 10

#: the crop is this many drawing points wide and high round the spot
CROP_W, CROP_H = 270.0, 187.5

ROLE_NAMES = {"admin": "Admin", "owner": "Owner", "pm": "Project Manager",
              "sm": "Site Manager"}

_NUMBERS = re.compile(r"\((\d+) tag symbol\(s\) read, (\d+) printed outside tables")


# ── identity ────────────────────────────────────────────────────────────────

def page_hash(file_hash: Any, page_number: Any) -> str:
    """The drawing page as the answers know it: the file's content hash and
    the page number. A re-upload of the same file is the same page; any change
    to the file is a new one."""
    key = f"{file_hash or ''}|{int(page_number or 0)}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def group_id(project_id: Any, track: Any, sheet: Any, tag: Any, phash: str) -> str:
    key = "|".join([str(project_id), KIND, str(track or "filed"), str(sheet or ""),
                    str(tag or ""), phash])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]


def spot_id(gid: str, x: float, y: float) -> str:
    return hashlib.sha1(f"{gid}|{round(float(x))}|{round(float(y))}".encode("utf-8")).hexdigest()[:12]


def parse_numbers(detail: Any) -> Optional[Tuple[int, int]]:
    """(symbols read, printed) as the pass said them in its refusal, or None."""
    m = _NUMBERS.search(str(detail or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def refusal_items(health: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The set-health items a person can settle, as the pass wrote them."""
    return [h for h in health or [] if h.get("kind") == KIND and h.get("sheet") and h.get("subject")
            and parse_numbers(h.get("detail")) is not None]


# ── a group: one tag on one sheet ───────────────────────────────────────────

def noun(family: Any) -> str:
    f = str(family or "").upper()
    return "door" if "DOOR" in f else "window" if "WINDOW" in f else "item"


def build_group(project_id: Any, item: Dict[str, Any], page: Dict[str, Any], family: Any,
                live: Dict[str, Any], *, now: datetime, company_id: Any = None) -> Dict[str, Any]:
    """One group from a refusal item, the page it is on and a LIVE re-read of
    that page: {"read": [symbols that read as the tag (not table, not grid)],
    "unseated": [(x, y) of each printed place with no symbol round it]}.

    The live read must reproduce the pass's own numbers - `read` n and
    `unseated` printed-minus-read - or the group is UNMATCHED and nothing is
    asked: a place the pass did not count cannot be put to a person."""
    tag, sheet = str(item["subject"]), str(item["sheet"])
    track = str(item.get("track") or "filed")
    ph = page_hash(page.get("file_hash"), page.get("page_number"))
    gid = group_id(project_id, track, sheet, tag, ph)
    read_n, printed = parse_numbers(item.get("detail")) or (0, 0)
    reads = [{"x": round(float(s["x"]), 2), "y": round(float(s["y"]), 2),
              "box": [round(float(v), 2) for v in s["box"]], "shape": s.get("shape")}
             for s in live.get("read") or []]
    spots = [{"id": spot_id(gid, x, y), "x": round(float(x), 2), "y": round(float(y), 2),
              "answer": None} for x, y in live.get("unseated") or []]
    doc: Dict[str, Any] = {
        "_id": gid, "project_id": str(project_id), "company_id": company_id, "kind": KIND,
        "track": track, "sheet_number": sheet, "sheet_title": page.get("sheet_title"),
        "file_id": page.get("file_id"), "file_hash": page.get("file_hash"),
        "file_name": page.get("file_name"), "page_number": page.get("page_number"),
        "page_hash": ph, "tag": tag, "family": family, "noun": noun(family),
        "refusal_detail": str(item.get("detail") or ""),
        "symbols_read_n": read_n, "printed_n": printed,
        "read_symbols": reads, "spots": spots, "status": READY,
        "created_at": now, "updated_at": now}
    shapes = {r.get("shape") for r in reads}
    if len(shapes) > 1:
        doc["status"] = UNMATCHED
        doc["unmatched_reason"] = ("the symbols read for it are drawn in more than one shape; "
                                   "which counts is the pass's rule, not a person's")
    elif len(reads) != read_n or len(spots) != printed - read_n or not spots:
        doc["status"] = UNMATCHED
        doc["unmatched_reason"] = (
            f"a new read of the page found {len(reads)} symbol(s) and {len(spots)} unseated "
            f"place(s); the pass refused on {read_n} read of {printed} printed")
    return doc


def state(group: Dict[str, Any]) -> str:
    """open (a spot not answered), unsure (a spot answered not sure) or
    complete (every spot yes or no)."""
    ans = [s.get("answer") for s in group.get("spots") or []]
    if not ans or any(a not in ANSWERS for a in ans):
        return "open"
    return "unsure" if NOT_SURE in ans else "complete"


def answer_spot(group: Dict[str, Any], spot: str, answer: str, *, user_id: str, name: str,
                role: str, now: datetime) -> Optional[Dict[str, Any]]:
    """The group with one spot answered (a copy), or None when the group is
    not an open READY one, the spot is not in it, or the answer is not one of
    the three. An answer may be changed until the floor is counted from it."""
    if answer not in ANSWERS or group.get("status") != READY:
        return None
    out = dict(group, spots=[dict(s) for s in group.get("spots") or []])
    for s in out["spots"]:
        if s["id"] == spot:
            s.update(answer=answer, answered_by=str(user_id), answered_by_name=name,
                     answered_by_role=role, answered_at=now)
            out["updated_at"] = now
            return out
    return None


def role_name(role: Any) -> str:
    return ROLE_NAMES.get(str(role or "").lower(), str(role or "").replace("_", " ").title() or "Team member")


def when(d: Any) -> str:
    if isinstance(d, str):
        try:
            d = datetime.fromisoformat(d.replace("Z", "+00:00"))
        except ValueError:
            return d
    if isinstance(d, (datetime, date)):
        return f"{d.day} {d.strftime('%b %Y')}"
    return ""


def people(group: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Who answered, in the order they did: (name, role, date)."""
    seen: List[Tuple[str, str, str]] = []
    for s in sorted((s for s in group.get("spots") or [] if s.get("answered_by")),
                    key=lambda s: str(s.get("answered_at") or "")):
        p = (str(s.get("answered_by_name") or "a team member"), role_name(s.get("answered_by_role")),
             when(s.get("answered_at")))
        if p not in seen:
            seen.append(p)
    return seen


def provenance(group: Dict[str, Any]) -> str:
    """"counted by Maria Lopez, Project Manager, 17 Dec 2026: confirmed by a
    person from the drawing" - every person who answered a spot of the group."""
    who = people(group)
    if not who:
        return ""
    return "counted by " + " and ".join(", ".join(p for p in w if p) for w in who) + f": {PERSON_SAYS}"


def confirmed_count(group: Dict[str, Any]) -> Optional[int]:
    """The floor's count: the symbols the app read plus the places a person
    said yes to. None until the group is complete."""
    if group.get("status") != READY or state(group) != "complete":
        return None
    return len(group.get("read_symbols") or []) + sum(
        1 for s in group.get("spots") or [] if s.get("answer") == YES)


# ── what a person is asked: few, ranked by what they finish ─────────────────

def floor_name(title: Any, sheet: Any) -> str:
    t = str(title or "").strip()
    t = re.sub(r"(?i)^(proposed|existing)\s+", "", t)
    t = re.sub(r"(?i)\s+plans?$", "", t).strip() or str(sheet or "this sheet")
    return t.lower() if t.isupper() else t


def rank(groups: Sequence[Dict[str, Any]], blockers: Optional[Dict[Tuple[str, str], Sequence[str]]] = None,
         batch: int = BATCH) -> Dict[str, Any]:
    """The open groups, most useful first, and the batch to show now.

    IMPACT is what a person's answers FINISH: each group finishes one floor's
    count of a tag; the last open group of a tag also finishes its WHOLE-
    BUILDING total - but only when nothing else blocks that total (`blockers`:
    {(track, tag): [reasons]}, e.g. a sheet no one has read). A group's score
    is what it finishes per spot answered, so the questions that finish the
    most with the fewest answers come first; ties by sheet.

    A batch is whole groups until it holds about `batch` spots (never a part of
    a group: a floor needs every spot). Nothing already complete, unmatched or
    voided is asked."""
    blockers = blockers or {}
    live = [g for g in groups if g.get("status") == READY and state(g) != "complete"]
    by_tag: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for g in groups:
        if g.get("status") == READY:
            by_tag.setdefault((g.get("track") or "filed", g["tag"]), []).append(g)
    scored = []
    for g in live:
        key = (g.get("track") or "filed", g["tag"])
        mine_open = [x for x in by_tag[key] if state(x) != "complete"]
        asks = sum(len(s) for s in ([[1 for s in x.get("spots") or [] if s.get("answer") not in (YES, NO)]
                                     for x in mine_open]))
        free = not blockers.get(key)
        # the building total is finished by ALL of this tag's open groups together
        building = 1.0 if free else 0.0
        n_open = max(1, len([s for s in g.get("spots") or [] if s.get("answer") not in (YES, NO)]))
        score = (1.0 + building * (n_open / max(1, asks))) / n_open
        scored.append((-score, str(g.get("sheet_number")), g["tag"], g))
    scored.sort(key=lambda t: t[:3])
    ordered = [t[3] for t in scored]
    chosen: List[Dict[str, Any]] = []
    spots = 0
    for g in ordered:
        if chosen and spots >= batch:
            break
        chosen.append(g)
        spots += len([s for s in g.get("spots") or [] if s.get("answer") not in (YES, NO)])
    out_groups = []
    for g in ordered:
        key = (g.get("track") or "filed", g["tag"])
        mine_open = [x for x in by_tag[key] if state(x) != "complete"]
        last = len(mine_open) == 1
        out_groups.append({
            "group": g, "finishes_building": bool(last and not blockers.get(key)),
            "building_blocked_by": list(blockers.get(key) or [])})
    return {"ordered": out_groups, "batch": [g["_id"] for g in chosen],
            "batch_spots": spots, "open_spots": sum(
                len([s for s in g.get("spots") or [] if s.get("answer") not in (YES, NO)]) for g in ordered)}


def article(tag: str) -> str:
    """"an F1", "a D36": by how the first letter is said."""
    return "an" if str(tag or "")[:1].upper() in "AEFHILMNORSX" else "a"


def question_text(group: Dict[str, Any]) -> Dict[str, str]:
    """The words on the screen. One plain question; the buttons say what each
    answer does."""
    tag, n = group["tag"], group.get("noun") or "item"
    where = floor_name(group.get("sheet_title"), group.get("sheet_number"))
    return {
        "question": f"Is this {article(tag)} {tag} {n}?",
        "where": f"{where} (sheet {group.get('sheet_number')})",
        "help": (f"The yellow box marks the printed word {tag}. Any green box is a {tag} mark "
                 f"that is already counted. Is the yellow one {article(tag)} {tag} {n} on the drawing?"),
        "yes": f"Yes, it is {article(tag)} {tag} {n}", "no": "No, it is not", "not_sure": "Not sure",
    }


# ── the answers, as located rows the gate and the takeoff read ──────────────

def person_note(rows: Sequence[Dict[str, Any]]) -> str:
    """The provenance sentence for a set of located rows, '' when none was
    counted by a person. Says, floor by floor, what the app read and what a
    person added, then who - so a total says which part is whose."""
    per_group: Dict[str, Dict[str, Any]] = {}
    for r in rows or []:
        p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        g = p.get("person_group")
        if not isinstance(g, dict):
            continue
        e = per_group.setdefault(g["id"], {"floor": g.get("floor") or "", "app": 0, "person": 0,
                                           "who": g.get("provenance") or ""})
        e["person" if p.get("count_basis") == PERSON_BASIS else "app"] += 1
    if not per_group:
        return ""
    segs = [f"{e['floor']}: {e['app']} read by the app, {e['person']} added by a person"
            for e in per_group.values()]
    who = list(dict.fromkeys(e["who"] for e in per_group.values() if e["who"]))
    return "; ".join(segs) + (" - " + "; ".join(who) if who else "")


def located_records(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The records plan_emit.glyph_rows writes for one confirmed group: one for
    each symbol the app read (count_basis tag_symbol) and one for each place a
    person said yes to (count_basis person)."""
    from lib import plan_tally as ptal
    tag = group["tag"]
    who = provenance(group)
    floor = floor_name(group.get("sheet_title"), group.get("sheet_number"))
    recs: List[Dict[str, Any]] = []
    for s in group.get("read_symbols") or []:
        recs.append({
            "label_at": (s["x"], s["y"]), "label_box": tuple(s["box"]), "label_text": tag,
            "symbol_at": (s["x"], s["y"]), "symbol_bbox": tuple(s["box"]), "at_arch": None,
            "tag": tag, "unit": None, "glyph_status": ptal.RESOLVED, "placement": "refused",
            "count_confirmed": True, "count_basis": "tag_symbol",
            "how": f"count confirmed; placement not proven: counted from its {s.get('shape') or 'tag'} "
                   f"tag symbol (read by the app; the sheet's other places were counted by a person)",
            "reason": "refused: no membership map; placement not proven"})
    for s in group.get("spots") or []:
        if s.get("answer") != YES:
            continue
        box = (s["x"] - 16, s["y"] - 9, s["x"] + 16, s["y"] + 9)
        who_s = "; ".join(f"{n}, {r}, {d}" for n, r, d in [(
            str(s.get("answered_by_name") or "a team member"), role_name(s.get("answered_by_role")),
            when(s.get("answered_at")))])
        recs.append({
            "label_at": (s["x"], s["y"]), "label_box": box, "label_text": tag,
            "symbol_at": None, "symbol_bbox": None, "at_arch": None,
            "tag": tag, "unit": None, "glyph_status": ptal.RESOLVED, "placement": "refused",
            "count_confirmed": True, "count_basis": PERSON_BASIS,
            "how": f"counted by {who_s}: {PERSON_SAYS}",
            "reason": f"refused: no membership map; counted by {who_s}: {PERSON_SAYS}",
            "_person": {"by": s.get("answered_by_name"), "role": role_name(s.get("answered_by_role")),
                        "at": when(s.get("answered_at")), "spot": s["id"], "provenance": who,
                        "floor": floor}})
    return recs


def apply_to_records(records: Sequence[Dict[str, Any]], groups: Sequence[Dict[str, Any]],
                     pages: Dict[Tuple[Any, int], Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(records, applied). `records` is what server._glyph_evidence read (rows,
    censuses, set health). Each COMPLETE group whose refusal is still the pass's
    (same sheet, tag, set and words) and whose page is still in the project (its
    hash is current) is turned into located rows; the census of its family is
    raised by exactly those rows; the refusal it answers is withdrawn. Anything
    else - not sure, a spot unanswered, a changed page, a changed refusal -
    leaves the records exactly as they were.

    `pages`: {(file_hash, page_number): the page's citation fields} for the
    project's CURRENT pages."""
    from lib import plan_emit as emit
    from lib import plan_openings as op
    from lib import plan_search as S
    recs = list(records)
    applied: List[Dict[str, Any]] = []
    next_ordinal: Dict[str, int] = {}
    for g in groups:
        if g.get("status") != READY or confirmed_count(g) is None or not confirmed_count(g):
            continue
        page = pages.get((g.get("file_hash"), int(g.get("page_number") or 0)))
        if page is None or page_hash(g.get("file_hash"), g.get("page_number")) != g.get("page_hash"):
            continue
        h = next((x for x in recs if x.get("record_type") == "set_health" and x.get("kind") == KIND
                  and str(x.get("sheet")) == g["sheet_number"] and str(x.get("subject")) == g["tag"]
                  and str(x.get("track") or "filed") == g["track"]
                  and str(x.get("detail") or "") == g["refusal_detail"]), None)
        if h is None:
            continue
        cen = next((c for c in recs if c.get("record_type") == S.GLYPH_CENSUS and c.get("kind") == "family"
                    and c.get("scope") == S.OPENING and str(c.get("track") or "filed") == g["track"]
                    and g["tag"] in (c.get("tags") or ())), None)
        if cen is None:
            continue
        family = cen.get("family")
        located = located_records(g)
        person_of = {id(r): r.pop("_person") for r in located if "_person" in r}
        rows = emit.glyph_rows(
            {"records": located, "method": "sheet_scope", "fallback_reason": None,
             "registration": {"dx": 0.0, "dy": 0.0, "usable": True, "anchors": None, "refused": None},
             "refused_tags": []},
            mech=page, arch=page, family=family, pass_key=f"{g['sheet_number']}|person|{family}",
            units={"tags": [], "method": "sheet_scope", "zero_units": False, "multi_level": {}},
            widest_door={}, mech_count=len(located))
        for r, rec in zip(rows, located):
            # an ordinal no pass row has: one per page, counted up across groups
            r["ordinal"] = next_ordinal[str(page.get("page_id"))] = next_ordinal.get(str(page.get("page_id")), ORDINAL_BASE - 1) + 1
            r["payload"].update(kind=op.KIND, opening_version=op.OPENING_VERSION, track=g["track"])
            if id(rec) in person_of:
                r["payload"][PERSON_KEY] = person_of[id(rec)]
            r["payload"]["person_group"] = {"id": g["_id"], "floor": floor_name(g.get("sheet_title"), g.get("sheet_number")),
                                            "provenance": provenance(g)}
        match = [r for r in rows if S.glyph_in_census(r, cen)]
        if len(match) != len(rows):
            continue                                    # the rows would not be in the census: not applied
        # THE SHEET'S ROWS MUST NUMBER WHAT ITS READ LOCATED (plan_search._invariant:
        # payload.mech_count is one number per sheet and family): the sheet's
        # located rows are now the app's plus the ones a person counted
        extra = len(rows)
        base = 0
        out_recs = []
        for x in recs:
            if x is h:
                continue
            px = x.get("payload") if isinstance(x.get("payload"), dict) else {}
            if (x.get("record_type") == "glyph" and str(x.get("page_id")) == str(page.get("page_id"))
                    and px.get("family") == family and "label_at" in px and px.get("mech_count") is not None
                    and str(px.get("track") or "filed") == g["track"]):
                base = int(px["mech_count"])
                x = dict(x, payload=dict(px, mech_count=base + extra))
            out_recs.append(x)
        for r in rows:
            r["payload"]["mech_count"] = base + extra
        recs = out_recs + rows
        for c in recs:
            if c.get("record_type") == S.GLYPH_CENSUS and c.get("kind") == "family" \
                    and c.get("scope") == cen.get("scope") and c.get("track") == cen.get("track") \
                    and c.get("family") == family:
                c["count"] = int(c.get("count") or 0) + len(rows)
        applied.append({"group": g["_id"], "sheet": g["sheet_number"], "tag": g["tag"],
                        "count": len(rows), "provenance": provenance(g)})
    return recs, applied


# ── the crop: the exact spot, the printed tag highlighted ───────────────────

def crop_box(page_w: float, page_h: float, x: float, y: float) -> Tuple[float, float, float, float]:
    x0 = min(max(0.0, x - CROP_W / 2), max(0.0, page_w - CROP_W))
    y0 = min(max(0.0, y - CROP_H / 2), max(0.0, page_h - CROP_H))
    return (x0, y0, min(page_w, x0 + CROP_W), min(page_h, y0 + CROP_H))


def render_crop(page: Any, group: Dict[str, Any], spot: Dict[str, Any], *, width_px: int = 900) -> bytes:
    """A PNG of the spot: `page` is a lib.plan_page.PlanPage. The place asked
    about is a thick yellow box; tags the app already counted in the same view
    are green. Nothing else is drawn on the drawing."""
    from io import BytesIO
    from PIL import ImageDraw
    clip = crop_box(page.width, page.height, spot["x"], spot["y"])
    dpi = max(72, int(72 * width_px / (clip[2] - clip[0])))
    img = page.render(clip, dpi)
    k = img.width / (clip[2] - clip[0])
    d = ImageDraw.Draw(img)

    def rect(box, colour, w):
        x0, y0, x1, y1 = ((box[0] - clip[0]) * k, (box[1] - clip[1]) * k,
                          (box[2] - clip[0]) * k, (box[3] - clip[1]) * k)
        for i in range(w):
            d.rectangle((x0 - i, y0 - i, x1 + i, y1 + i), outline=colour)
    for s in group.get("read_symbols") or []:
        b = s["box"]
        if clip[0] - 20 <= (b[0] + b[2]) / 2 <= clip[2] + 20 and clip[1] - 20 <= (b[1] + b[3]) / 2 <= clip[3] + 20:
            rect((b[0] - 3, b[1] - 3, b[2] + 3, b[3] + 3), (22, 163, 74), 4)
    sx, sy = spot["x"], spot["y"]
    rect((sx - 17, sy - 10, sx + 17, sy + 10), (250, 204, 21), 6)
    rect((sx - 21, sy - 14, sx + 21, sy + 14), (120, 53, 15), 2)
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
