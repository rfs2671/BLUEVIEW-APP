"""EVERY OUTLINE OF A TAG'S SHAPE HOLDS A TAG - on every plan sheet, asked about or not.

The pass (lib.plan_openings) learns the shapes each architect draws door and window tags in and reports, per plan sheet,
the outlines of those shapes that hold no tag (set health `tag_sheet_check`). Each is a doubtful place a person settles:
"Is this a door or window tag?" - which mark, or not a tag. A sheet with one unanswered is never confirmed. A place a
person tapped as missing on the floor picture is the same thing.

One document per sheet (COLLECTION); its places keep their answers across readings of the same drawing."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_spot_questions as psq

HEALTH = "tag_sheet_check"
COLLECTION = "plan_sheet_checks"
PREFIX = "sc-"
SAME_PLACE_PT = 8.0


def health_item(sheet: str, track: str, title: Any, places: Sequence[Dict[str, Any]], reads: Sequence[Dict[str, Any]],
                marks: Dict[str, str], unlearned: Sequence[str], shapes: Dict[str, List[Dict[str, Any]]],
                reconciled: Sequence[str]) -> Dict[str, Any]:
    n = len(places)
    detail = (f"{sheet} ({track} set): {n} tag outline{'s' if n != 1 else ''} hold{'' if n != 1 else 's'} no readable tag; "
              f"the door and window counts on this sheet are not confirmed until a person has looked"
              if n else f"{sheet} ({track} set): every outline of the tags' shape holds a tag"
              if not unlearned else f"{sheet} ({track} set): the tags' shape could not be learned from the plans")
    return {"kind": HEALTH, "sheet": sheet, "subject": sheet, "track": track, "sheet_title": title,
            "places": [{"x": round(float(p["x"]), 2), "y": round(float(p["y"]), 2), "families": list(p["families"]),
                        "words": " ".join(p.get("words") or []), "plain": bool(p.get("plain"))} for p in places],
            "reads": [{"x": round(float(r["x"]), 2), "y": round(float(r["y"]), 2), "mark": r["mark"],
                       "noun": r["noun"]} for r in reads],
            "marks": dict(marks), "unlearned": sorted(unlearned), "reconciled_families": sorted(reconciled),
            "shapes": {f: [{"corners": list(s["shape"]["corners"]), "long": round(s["shape"]["long"], 2),
                            "short": round(s["shape"]["short"], 2), "fill": round(s["shape"]["fill"], 3)} for s in ss]
                       for f, ss in shapes.items()},
            "detail": detail}


def items_of(health) -> List[Dict[str, Any]]:
    return [h for h in health or [] if h.get("kind") == HEALTH and h.get("sheet")]


def item_for(items, track: Any, sheet: Any) -> Optional[Dict[str, Any]]:
    return next((h for h in items if str(h.get("track") or "filed") == str(track or "filed")
                 and str(h.get("sheet")) == str(sheet)), None)


def check_id(project_id: Any, track: Any, sheet: Any, phash: str) -> str:
    return PREFIX + hashlib.sha1("|".join([str(project_id), str(track or "filed"), str(sheet), phash]).encode()).hexdigest()[:20]


def _near(a, b) -> bool:
    return abs(float(a["x"]) - float(b["x"])) < SAME_PLACE_PT and abs(float(a["y"]) - float(b["y"])) < SAME_PLACE_PT


def build(project_id: Any, item: Dict[str, Any], page: Dict[str, Any], old: Optional[Dict[str, Any]], *, now,
          company_id: Any = None) -> Dict[str, Any]:
    """The sheet's document from the reading's item; answers and tapped places of the same page are kept."""
    track = str(item.get("track") or "filed")
    ph = psq.page_hash(page.get("file_hash"), page.get("page_number"))
    cid = check_id(project_id, track, item["sheet"], ph)
    old = old if old and old.get("_id") == cid else None
    had = list((old or {}).get("places") or [])
    places = []
    for p in item.get("places") or []:
        prev = next((h for h in had if _near(h, p)), None)
        places.append(dict(p, **_place_id(cid, p), **_answer_of(prev)))
    places += [h for h in had if h.get("tapped") and not any(_near(h, p) for p in places)]
    return {"_id": cid, "project_id": str(project_id), "company_id": company_id, "track": track,
            "sheet_number": str(item["sheet"]), "sheet_title": page.get("sheet_title") or item.get("sheet_title"),
            "file_id": page.get("file_id"), "file_hash": page.get("file_hash"), "page_number": page.get("page_number"),
            "page_hash": ph, "places": places, "reads": item.get("reads") or [], "marks": item.get("marks") or {},
            "unlearned": item.get("unlearned") or [], "completeness": (old or {}).get("completeness"),
            "updated_at": now}


def _place_id(cid: str, p: Dict[str, Any]) -> Dict[str, str]:
    return {"id": psq.spot_id(cid, p["x"], p["y"])}


def _answer_of(prev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    keys = ("answer", "mark", "answered_by", "answered_by_name", "answered_by_role", "answered_at", "tapped")
    return {k: prev[k] for k in keys if prev and prev.get(k) is not None}


def tapped(doc: Dict[str, Any], x: float, y: float) -> Optional[Dict[str, Any]]:
    """A place a person says is missing a circle, as a doubtful place; None when it is already one."""
    p = {"x": round(float(x), 2), "y": round(float(y), 2), "families": sorted(set(doc.get("marks", {}).values())),
         "words": "", "plain": False, "tapped": True}
    if any(_near(p, h) for h in doc.get("places") or []):
        return None
    return dict(p, **_place_id(doc["_id"], p))


def open_places(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [p for p in doc.get("places") or [] if p.get("answer") not in (psq.YES, psq.NO)]


def current(doc: Dict[str, Any], page: Optional[Dict[str, Any]]) -> bool:
    return page is not None and psq.page_hash(page.get("file_hash"), page.get("page_number")) == doc.get("page_hash")


def stamp(doc: Dict[str, Any], place_id: str) -> str:
    if place_id == psq.COMPLETE:
        c = doc.get("completeness") or {}
        return f"{c.get('answer')}|{c.get('answered_at')}"
    p = next((p for p in doc.get("places") or [] if p.get("id") == place_id), {})
    return f"{p.get('answer')}|{p.get('mark')}|{p.get('answered_at')}"


# ── the questions ──────────────────────────────────────────────────────────

def marks_for(doc: Dict[str, Any], place: Dict[str, Any]) -> List[str]:
    """the marks a person may name: every scheduled door and window mark, those of the outline's own families first"""
    mine = set(place.get("families") or [])
    return sorted(doc.get("marks") or {}, key=lambda m: (doc["marks"][m] not in mine, m))


def _where(doc: Dict[str, Any]) -> str:
    return psq.floor_name(doc.get("sheet_title"), doc.get("sheet_number"))


def single_question(doc: Dict[str, Any], p: Dict[str, Any]) -> Dict[str, Any]:
    floor = _where(doc)
    q = {"kind": "spot", "group_id": doc["_id"], "spot_id": p["id"], "tag": "", "sheet": doc.get("sheet_number"),
         "floor": floor, "question": "Is this a door or window tag?",
         "where": f"{floor} (sheet {doc.get('sheet_number')})",
         "help": ("The yellow box marks " + ("the place you tapped." if p.get("tapped") else
                  "an outline drawn like a tag with no tag the app can read in it.")
                  + " If it is a tag, choose its mark from the schedule. If it is not, answer \"Not a tag\"."),
         "callout": "", "hidden": False, "marks": marks_for(doc, p),
         "buttons": {"yes": "It is a tag", "no": "Not a tag", "not_sure": "Not sure"},
         "answer": p.get("answer"), "seen": stamp(doc, p["id"]),
         "finishes": f"A sheet is not confirmed until every one of these is answered.", "building_blocked_by": []}
    return psq._stamp(q, "outline", [(doc["_id"], p["id"])])


def questions(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Each open place as its own question; the plain rectangles and circles of the whole set as ONE (look-alikes are
    common when that is what a tag is)."""
    out, plain = [], []
    for doc in sorted(docs, key=lambda d: psq.floor_order_key(_where(d))):
        for p in open_places(doc):
            (plain if p.get("plain") and not p.get("tapped") and p.get("answer") is None else out).append((doc, p))
    qs = [single_question(d, p) for d, p in out]
    if len(plain) == 1:
        qs.append(single_question(*plain[0]))
    elif plain:
        floors = list(dict.fromkeys(_where(d) for d, _p in plain))
        key = "sc-all-" + hashlib.sha1("|".join(sorted(p["id"] for _d, p in plain)).encode()).hexdigest()[:16]
        q = {"kind": "spot_group", "group_id": key, "spot_id": key, "tag": "", "sheet": None, "floor": ", ".join(floors),
             "question": f"Are any of these {len(plain)} places door or window tags?",
             "where": f"{len(plain)} places that look like a tag: " + ", ".join(floors),
             "help": ("Each yellow box is an outline drawn like a tag with nothing the app can read in it. Look at every "
                      "picture. Answer No only if NONE of them is a tag. Otherwise you are shown them one at a time."),
             "callout": "", "hidden": False, "answer": None, "not_sure_opens_singles": True,
             "buttons": {"yes": "No, none of them is a tag", "no": "Yes, or some are: let me look one by one",
                         "not_sure": "Not sure: show me one at a time"},
             "members": [{"group_id": d["_id"], "spot_id": p["id"], "seen": stamp(d, p["id"]), "floor": _where(d),
                          "sheet": d.get("sheet_number"), "label": f"{_where(d)}, place {i + 1}"}
                         for i, (d, p) in enumerate(plain)],
             "singles": [single_question(d, p) for d, p in plain],
             "finishes": f"One answer settles {len(plain)} places.", "building_blocked_by": []}
        qs.append(psq._stamp(q, "aside", [(d["_id"], p["id"]) for d, p in plain]))
    return qs


def floor_questions(docs: Sequence[Dict[str, Any]], with_group: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """The one completeness question of a sheet whose tag shape could not be learned and that no group's question covers."""
    out = []
    for doc in sorted(docs, key=lambda d: psq.floor_order_key(_where(d))):
        done = (doc.get("completeness") or {}).get("answer")
        if not doc.get("unlearned") or not doc.get("reads") or open_places(doc) \
                or (doc.get("track"), doc.get("sheet_number")) in set(with_group):
            continue
        cw = psq.complete_text(doc)
        q = {"kind": "complete", "group_id": doc["_id"], "spot_id": psq.COMPLETE, "tag": "", "sheet": doc.get("sheet_number"),
             "floor": _where(doc), "question": cw["question"], "where": cw["where"], "help": cw["help"],
             "buttons": {"yes": cw["yes"], "no": cw["no"], "not_sure": cw["not_sure"]}, "tap": True,
             "answer": done, "seen": stamp(doc, psq.COMPLETE),
             "finishes": "This last look is what lets this floor's counts be confirmed.", "building_blocked_by": []}
        out.append(psq._stamp(q, "floor", [(doc["_id"], psq.COMPLETE)]))
    return out


# ── the takeoff ────────────────────────────────────────────────────────────

def apply(records: Sequence[Dict[str, Any]], docs: Sequence[Dict[str, Any]],
          pages: Dict[Tuple[Any, int], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The records with each sheet's answers: a place a person named a mark is counted (through the one path every person
    answer counts by: plan_spot_questions.apply_to_records), and the sheet's item says how many places are still open."""
    recs = list(records)
    by_key = {(d.get("track") or "filed", d.get("sheet_number")): d for d in docs
              if current(d, pages.get((d.get("file_hash"), int(d.get("page_number") or 0))))}
    pseudo, markers = [], []
    for i, h in enumerate(recs):
        if h.get("record_type") != "set_health" or h.get("kind") != HEALTH:
            continue
        doc = by_key.get((str(h.get("track") or "filed"), str(h.get("sheet"))))
        if doc is None:
            recs[i] = dict(h, open=len(h.get("places") or []), unlooked=bool(h.get("unlearned")))
            continue
        unlooked = bool(doc.get("unlearned")) and (doc.get("completeness") or {}).get("answer") != psq.YES
        recs[i] = dict(h, open=len(open_places(doc)), unlooked=unlooked)
        named: Dict[str, List[Dict[str, Any]]] = {}
        for p in doc.get("places") or []:
            if p.get("answer") == psq.YES and p.get("mark"):
                named.setdefault(p["mark"], []).append(p)
        for mark, ps in sorted(named.items()):
            detail = f"{mark} on {doc['sheet_number']}: {len(ps)} added from outlines a person named"
            markers.append({"record_type": "set_health", "kind": psq.KIND, "sheet": doc["sheet_number"], "subject": mark,
                            "track": doc["track"], "detail": detail})
            pseudo.append(dict(doc, _id=f"{doc['_id']}-{mark}", status=psq.READY, reader_version=psq.READER_VERSION,
                               tag=mark, family=doc["marks"].get(mark), refusal_detail=detail, spots=ps,
                               read_symbols=[], outlines_reconciled=True, completeness=None,
                               noun=psq.noun(doc["marks"].get(mark))))
    if pseudo:
        out, _applied = psq.apply_to_records(recs + markers, pseudo, pages)
        recs = [r for r in out if not any(r is m for m in markers)]
    return recs


# ── A DOUBTFUL PLACE IS OPEN: the count is "at least N" wherever it is said ──
OPEN_WHY = "places on the drawings that may be this tag are waiting for an answer"


def mark_open(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """THE ONE PLACE A ROW IS TOLD ITS COUNT IS NOT CONFIRMED (called after every answer is applied). A tag printed more
    often than it was read (`tag_count_refused`) or a sheet with an unanswered tag outline: the tag's rows on that sheet
    say `open`, and every row of that tag in that drawing set says `open_any` (a building total holds that sheet). No row
    is removed: what was read is counted, as at least that many."""
    sheets, tags, sets, everywhere = set(), set(), set(), set()
    for h in records:
        if h.get("record_type") != "set_health":
            continue
        track, sheet = str(h.get("track") or "filed"), str(h.get("sheet"))
        if h.get("kind") == psq.KIND:
            sheets.add((track, sheet, str(h.get("subject"))))
            tags.add((track, str(h.get("subject"))))
        elif h.get("kind") == HEALTH and h.get("open", len(h.get("places") or [])):
            sets.add((track, sheet))
            everywhere.add(track)
    if not sheets and not sets:
        return list(records)
    out = []
    for r in records:
        px = r.get("payload")
        if r.get("record_type") != "glyph" or not isinstance(px, dict) or px.get("kind") != "opening":
            out.append(r)
            continue
        track = str(px.get("track") or "filed")
        key = (track, str(r.get("sheet_number")))
        here = key in sets or (*key, str(r.get("label"))) in sheets
        any_ = track in everywhere or (track, str(r.get("label"))) in tags
        out.append(dict(r, payload=dict(px, open=here, open_any=any_)) if here or any_ else r)
    return out
