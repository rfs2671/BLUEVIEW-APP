"""EVERY OUTLINE OF A TAG'S SHAPE HOLDS A TAG - on every plan sheet, asked about or not.

The pass (lib.plan_openings) learns the shapes each architect draws door and window tags in and reports, per plan sheet,
the outlines of those shapes that hold no tag (set health `tag_sheet_check`). Each is a doubtful place a person settles:
"Is this a door or window tag?" - which mark, or not a tag. A sheet with one unanswered is never confirmed. A place a
person tapped as missing on the floor picture is the same thing.

One document per sheet (COLLECTION); its places keep their answers across readings of the same drawing."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_spot_questions as psq

HEALTH = "tag_sheet_check"
COLLECTION = "plan_sheet_checks"
PREFIX = "sc-"
SAME_PLACE_PT = 8.0
#: two taps (or a tap and a tag) nearer than this are one tag: two tags never overlap by this much
SAME_TAP_PT = 18.0
#: how far from the middle of a tag a finger may land: a tag read later within this of a tap, that was not read when the
#: person tapped, is the tag they meant
FINGER_PT = 30.0


def health_item(sheet: str, track: str, title: Any, places: Sequence[Dict[str, Any]], reads: Sequence[Dict[str, Any]],
                marks: Dict[str, str], unlearned: Sequence[str], shapes: Dict[str, List[Dict[str, Any]]],
                reconciled: Sequence[str], excused: Sequence[Dict[str, Any]] = (),
                reach: Optional[Dict[str, float]] = None, mark_shapes: Optional[Dict[str, str]] = None,
                doubted: Sequence[Dict[str, Any]] = (),
                drawing: str = "", tagged: Sequence[Dict[str, Any]] = (), unlisted: Optional[Dict[str, str]] = None,
                doubts: Sequence[Dict[str, Any]] = (), not_counted: Sequence[str] = (), alone: Any = (), named: Sequence[Sequence[Any]] = ()) -> Dict[str, Any]:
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
            "excused": [{"x": round(float(p["x"]), 2), "y": round(float(p["y"]), 2), "families": [p["family"]],
                         "words": p["mark"], "plain": False, "excused": p["why"], "proof": p["kind"], "mark_read": p["mark"]}
                        for p in excused],
            "reach": dict(reach or {}), "drawing": drawing, "kinds_not_counted": sorted(not_counted),
            # ONE DRAWING THAT AGREES WITH ITSELF (_opened): the kinds of tag whose outline was learned from tags too few or too large to
            # prove it before, and the places (x, y) whose tag prints a mark no schedule lists. The app looked, and nobody is asked
            "alone": sorted(alone), "named_at": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in named],
            "doubts": [dict(d) for d in doubts],       # what no answer settles: those marks stay "at least" (mark_open)
            "tag_legend": [{"kind": t["kind"], "shape": {k: (list(v) if isinstance(v, (list, tuple)) else v)
                                                          for k, v in t["shape"].items()}} for t in tagged],
            # what a new read of this one page needs of the whole set: the symbol each mark was proven in, and the read places
            # that are drawn in another shape than their family's
            "mark_shapes": dict(mark_shapes or {}),
            "doubted": [{"x": float(d["label_at"][0]), "y": float(d["label_at"][1]), "mark": d["tag"]} for d in doubted],
            # `unlisted`: the marks no schedule lists, counted from the plans; a person may name a place one of them
            "marks": dict(marks, **(unlisted or {})), "unlisted": sorted(unlisted or {}), "unlearned": sorted(unlearned), "reconciled_families": sorted(reconciled),
            "shapes": {f: [{"corners": list(s["shape"]["corners"]), "long": round(s["shape"]["long"], 2),
                            "short": round(s["shape"]["short"], 2), "fill": round(s["shape"]["fill"], 3),
                            "sym": s["shape"].get("sym", 1.0)} for s in ss]
                       for f, ss in shapes.items()},
            "detail": detail}


def with_widths(health: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The reading's items, each sheet's own with the width tags its doors are counted by (`widths`, from the ledger the sheet's
    doors are held to): they are counted tags like the schedule's marks, and the floor picture circles them too."""
    at: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for h in health:
        for led in h.get("ledger") or []:
            if "widths" in led:
                at.setdefault((str(led.get("track") or "filed"), str(led.get("sheet"))), []).extend(led["widths"])
    of = lambda h: (str(h.get("track") or "filed"), str(h.get("sheet")))          # noqa: E731
    return [dict(h, widths=at[of(h)]) if h.get("kind") == HEALTH and of(h) in at else h for h in health]


def content_of(item: Dict[str, Any]) -> str:
    """everything a reading of the sheet found, as one short string: a stored check made from another reading is out of date"""
    keys = ("places", "excused", "reads", "marks", "unlearned", "reconciled_families", "shapes") + (("widths",) if "widths" in item else ())
    return hashlib.sha1(json.dumps([item.get(k) or [] for k in keys], sort_keys=True, default=str).encode()).hexdigest()


def stale(doc: Dict[str, Any], item: Optional[Dict[str, Any]]) -> bool:
    return item is not None and "detail" in item and doc.get("content") != content_of(item)


def signature(doc: Dict[str, Any], widths: bool = True) -> str:
    """the exact set of tags (mark and place) a floor look is about: the ones the app read and the ones a person named"""
    tags = [(str(r.get("mark")), round(float(r["x"])), round(float(r["y"]))) for r in doc.get("reads") or []]
    tags += [(str(p.get("mark")), round(float(p["x"])), round(float(p["y"]))) for p in doc.get("places") or []
             if p.get("answer") == psq.YES and p.get("mark")]
    tags += [(str(t["text"]), round(float(t["x"])), round(float(t["y"]))) for t in doc.get("widths") or [] if widths]
    return hashlib.sha1(repr(sorted(tags)).encode()).hexdigest()[:16]


def floor_answer(doc: Dict[str, Any]) -> Optional[str]:
    """the floor look's answer, while the tags it was given on are still the tags (one given before the width tags had circles
    was about the same marks: it stands)"""
    c = doc.get("completeness") or {}
    return c.get("answer") if c.get("tags") in (signature(doc), signature(doc, widths=False)) else None


def items_of(health) -> List[Dict[str, Any]]:
    health = list(health or [])
    # (`width_doors`: a sheet read before the width tags' places were kept counts doors by them, and its picture cannot circle them)
    by = {(str(h.get("track") or "filed"), str(h.get("sheet"))) for h in health
          if h.get("class") in ("width", "sliding") and h.get("counted")}
    return [dict(h, width_doors=True) if "widths" not in h and (str(h.get("track") or "filed"), str(h["sheet"])) in by else h
            for h in health if h.get("kind") == HEALTH and h.get("sheet")]


def item_for(items, track: Any, sheet: Any) -> Optional[Dict[str, Any]]:
    return next((h for h in items if str(h.get("track") or "filed") == str(track or "filed")
                 and str(h.get("sheet")) == str(sheet)), None)


def check_id(project_id: Any, track: Any, sheet: Any, phash: str) -> str:
    return PREFIX + hashlib.sha1("|".join([str(project_id), str(track or "filed"), str(sheet), phash]).encode()).hexdigest()[:20]


def _near(a, b) -> bool:
    return abs(float(a["x"]) - float(b["x"])) < SAME_PLACE_PT and abs(float(a["y"]) - float(b["y"])) < SAME_PLACE_PT


def build(project_id: Any, item: Dict[str, Any], page: Dict[str, Any], old: Optional[Dict[str, Any]], *, now,
          company_id: Any = None, typical: Sequence[str] = ()) -> Dict[str, Any]:
    """The sheet's document from the reading's item; answers and tapped places of the same page are kept."""
    track = str(item.get("track") or "filed")
    ph = psq.page_hash(page.get("file_hash"), page.get("page_number"))
    cid = check_id(project_id, track, item["sheet"], ph)
    old = old if old and old.get("_id") == cid else None
    had = list((old or {}).get("places") or [])
    # TWO THINGS MAY STAND AT ONE PLACE (a wall tag's letter over a drain's, an outline round an excused word): each is its own
    # place, known by where it is AND what is printed there, and none is dropped for another
    now_ = [dict(p) for p in list(item.get("places") or []) + list(item.get("excused") or [])]
    places, used, ids = [], [], set()
    for p in now_:
        prev = _was(p, [h for h in had if not any(h is u for u in used)], now_)
        used += [prev] if prev else []
        new = dict(p, **_place_id(cid, p), **_answer_of(prev))
        if prev and prev.get("tapped") and not prev.get("excused"):
            new.pop("excused", None)                    # a person tapped this excused place: it is asked, not excused again
        if new["id"] in ids:
            new["id"] = psq.spot_id(f"{cid}|{p.get('mark_read') or ''}|{len(ids)}", p["x"], p["y"])
        ids.add(new["id"])
        places.append(new)
    # a person's yes or no stays with its place and tag, whether or not this reading lists the place again
    places += [h for h in had if (h.get("tapped") or h.get("answer") in (psq.YES, psq.NO)) and not any(h is u for u in used)]
    return {"_id": cid, "project_id": str(project_id), "company_id": company_id, "track": track,
            "sheet_number": str(item["sheet"]), "sheet_title": page.get("sheet_title") or item.get("sheet_title"),
            "file_id": page.get("file_id"), "file_hash": page.get("file_hash"), "page_number": page.get("page_number"),
            "page_hash": ph, "places": places, "reads": item.get("reads") or [], "marks": item.get("marks") or {}, "unlisted": item.get("unlisted") or [],
            "unlearned": item.get("unlearned") or [], "drawing": item.get("drawing") or "", "completeness": (old or {}).get("completeness"),
            "typical_levels": [str(x) for x in typical], "content": content_of(item),
            **({"widths": item["widths"]} if "widths" in item else {}),
            "updated_at": now}


def _was(p: Dict[str, Any], had: Sequence[Dict[str, Any]], now_: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """the earlier reading's place that this one is: the same place with the same print, else one there that no other place
    of this reading is"""
    near = sorted((h for h in had if _near(h, p)), key=lambda h: _apart(h, p))
    same = [h for h in near if h.get("mark_read") == p.get("mark_read")]
    rest = [h for h in near if not any(q is not p and _near(h, q) and q.get("mark_read") == h.get("mark_read") for q in now_)]
    return (same or rest or [None])[0]


def _place_id(cid: str, p: Dict[str, Any]) -> Dict[str, str]:
    return {"id": psq.spot_id(cid, p["x"], p["y"])}


def _answer_of(prev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    keys = ("answer", "mark", "answered_by", "answered_by_name", "answered_by_role", "answered_at", "tapped", "read_then",
            "beside", "box", "apart", "said_before", "mark_family")
    return {k: prev[k] for k in keys if prev and prev.get(k) is not None}


def _stands_at(p: Dict[str, Any], sp: Dict[str, Any]) -> bool:
    """is the printed place `sp` the one a person spoke about at `p` on the sheet's check"""
    return _in(p["box"], sp) if p.get("box") else _apart(p, sp) < (SAME_PLACE_PT if p.get("tapped") else 4.0)


def held_by(doc: Dict[str, Any], groups: Sequence[Dict[str, Any]], item: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The places of the sheet's check without those one of its tag questions holds now, with an answer: ONE TAG HAS ONE
    RECORD, so what is said of it next, or taken back, is said of all of it. A place named another mark than the question's
    stays, and so does one this reading lists itself."""
    listed = [q for k in ("places", "excused") for q in (item or {}).get(k) or []]

    def held(p):
        if p.get("answer") not in (psq.YES, psq.NO) or p.get("excused") or any(_apart(p, q) < 4.0 for q in listed):
            return None
        return next(([g.get("tag"), sp["x"], sp["y"]] for g in groups for sp in g.get("spots") or [] if sp.get("answer") in psq.ANSWERS
                     and _stands_at(p, sp) and (p["answer"] == psq.NO or p.get("mark") == g.get("tag"))), None)
    out, at = [], []
    for p in doc.get("places") or []:
        spot = held(p)
        if spot is None:
            out.append(p)
        elif p["answer"] == psq.YES:
            at.append(spot)
    # another tag tapped beside one that goes is still another tag: the question's place is not "read since" for it (reads_at)
    near = lambda p: [b for b in at if p.get("tapped") and _apart(p, {"x": b[1], "y": b[2]}) < FINGER_PT]  # noqa: E731
    return [dict(p, beside=list(p.get("beside") or []) + near(p)) if near(p) else p for p in out]


def said_of(places: Sequence[Dict[str, Any]], sp: Dict[str, Any], tag: str) -> Optional[Dict[str, Any]]:
    """what a person said of a printed `tag` when they named (or put aside) this very place on the sheet's check: it is the
    tag, or it is not"""
    p = next((p for p in sorted(places, key=lambda p: (_apart(p, sp), -psq.said_when(p))) if _stands_at(p, sp)), None)
    if p is None:
        return None
    yes = p["answer"] == psq.YES and p.get("mark") == tag
    return dict({k: p[k] for k in ("answered_by", "answered_by_name", "answered_by_role", "answered_at") if p.get(k)},
                answer=psq.YES if yes else psq.NO, verdict=psq.V_TAG if yes else psq.V_NOT_TAG,
                **({"named": p["mark"]} if p["answer"] == psq.YES and p.get("mark") and not yes else {}))


def said_in(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """the sheet's places, each named one with the schedule its mark is of here (`mark_family`): the same page in another set may
    not know the mark, and what was said of the place holds there too"""
    marks = doc.get("marks") or {}
    return [dict(p, mark_family=marks[p["mark"]]) if p.get("answer") == psq.YES and p.get("mark") in marks else
            {k: v for k, v in p.items() if k != "mark_family"} for p in doc.get("places") or []]


def family_named(doc: Dict[str, Any], p: Dict[str, Any]) -> Optional[str]:
    """the schedule the mark a person gave a place is of: this set's, or the other set's it was given in; None when no list has it"""
    return (doc.get("marks") or {}).get(p.get("mark")) or p.get("mark_family")


def carry(doc: Dict[str, Any], others: Sequence[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """the sheet's places with the last word given on the same places of its copy in another set (an answer taken back
    included), or None when it changes none"""
    given = sorted((p for p in others if p.get("answer") in psq.ANSWERS), key=psq.said_when, reverse=True)
    out, n = [], 0
    for h in doc.get("places") or []:
        p = next((p for p in given if _apart(p, h) < 2 and p.get("mark_read") == h.get("mark_read")), None)
        untold = p and p.get("mark_family") and p.get("mark") == h.get("mark") and p["answer"] == h.get("answer") and family_named(doc, h) is None
        p = p if psq.newer(p, h) or untold else None
        n += p is not None
        out.append(dict({k: v for k, v in h.items() if k not in _ANSWER_KEYS}, **_answer_of(p)) if p else h)
    for p in given:                                      # tapped there: a place this copy does not list
        if p.get("tapped") and p["answer"] != psq.NOT_SURE and not any(_apart(p, h) < 2 for h in out):
            out.append(dict(p, **_place_id(doc["_id"], p)))
            n += 1
    return out if n else None


def tap(doc: Dict[str, Any], circled: Sequence[Sequence[Any]], x: float, y: float, box: Optional[Sequence[float]] = None,
        others: Sequence[Dict[str, Any]] = (), fresh: Sequence[str] = ()) -> Tuple[str, Optional[Dict[str, Any]]]:
    """What a person's tap ("this tag has no circle") is: ("added", a new doubtful place), ("reopened", a place an earlier
    answer or the app itself had put aside, to be asked again), ("spot", a place one of the sheet's groups asks about: that
    place is asked, never a second one for the same tag), ("already", None: that place already waits for an answer or a tag
    is counted there).

    `circled`: the tags counted through the sheet's groups (x, y, mark). `others`: the groups' places that are not counted.
    `box`: the outline of the tag the finger landed in. WHICH TAG IS MEANT is the outline's to say: a tag is this one when it
    stands in it. With no outline, the nearest one a finger may miss by. `fresh`: the places added by the same person's
    other taps on this picture - two taps on two spots are two tags, however close."""
    p = {"x": round(float(x), 2), "y": round(float(y), 2)}

    def same(h, miss):
        if box is not None and (h.get("box") or not h.get("tapped")):
            return _in(box, h) or (bool(h.get("box")) and _in(h["box"], p))
        return _apart(h, p) < (SAME_PLACE_PT if h.get("id") in fresh else miss)
    counted = list(doc.get("reads") or []) + [{"x": c[0], "y": c[1]} for c in circled]
    at = sorted([(_apart(h, p), 0, i, h) for i, h in enumerate(doc.get("places") or []) if same(h, SAME_TAP_PT)]
                + [(_apart(h, p), 1, i, h) for i, h in enumerate(others) if same(h, SAME_TAP_PT)]
                + [(_apart(r, p), 2, i, r) for i, r in enumerate(counted) if same(r, SAME_PLACE_PT)], key=lambda t: t[:3])
    if at:
        _d, kind, _i, h = at[0]
        if kind == 2 or (kind == 0 and (h.get("answer") == psq.YES or (h.get("answer") != psq.NO and not h.get("excused")))):
            return "already", None
        if kind == 1:
            return "spot", h
        said = {k: h[k] for k in ("answer", "answered_by_name", "answered_at") if h.get(k)}
        return "reopened", dict({k: v for k, v in h.items() if k not in _ANSWER_KEYS and k != "excused"}, tapped=True,
                                **({"said_before": said} if said else {}))
    if box is not None:
        p = {"x": round((box[0] + box[2]) / 2.0, 2), "y": round((box[1] + box[3]) / 2.0, 2)}
    near = [[r["mark"], r["x"], r["y"]] for r in doc.get("reads") or []] + [[c[2], c[0], c[1]] for c in circled if len(c) > 2] \
        + [[o.get("tag"), o["x"], o["y"]] for o in others]
    new = dict(p, families=sorted(set(doc.get("marks", {}).values())), words="", plain=False, tapped=True,
               beside=[b for b in near if _apart({"x": b[1], "y": b[2]}, p) < 2 * FINGER_PT],
               **({"box": [round(float(v), 2) for v in box]} if box is not None else {}),
               **({"apart": sorted(fresh)} if fresh else {}))
    return "added", dict(new, **_place_id(doc["_id"], new))


def _in(box: Sequence[float], p: Dict[str, Any], over: float = 1.0) -> bool:
    return box[0] - over <= float(p["x"]) <= box[2] + over and box[1] - over <= float(p["y"]) <= box[3] + over


def one_tag(p: Dict[str, Any], q: Dict[str, Any]) -> bool:
    """two places a person named with the same mark are one tag: at one spot, or two taps a finger's miss apart that are not
    known to be two (each in its own outline, or both tapped on one picture)"""
    if _apart(p, q) < 2.0:
        return True
    if not (p.get("tapped") and q.get("tapped")):
        return False
    if (p.get("box") and q.get("box")) or p.get("id") in (q.get("apart") or ()) or q.get("id") in (p.get("apart") or ()):
        return False
    return _apart(p, q) < SAME_TAP_PT


_ANSWER_KEYS = ("answer", "mark", "answered_by", "answered_by_name", "answered_by_role", "answered_at", "verdict", "read_then",
                "mark_family")


def _apart(a, b) -> float:
    return ((float(a["x"]) - float(b["x"])) ** 2 + (float(a["y"]) - float(b["y"])) ** 2) ** 0.5


def reads_at(reads: Sequence[Dict[str, Any]], p: Dict[str, Any]) -> List[str]:
    """the marks the app reads at this place. For a tapped place the finger's miss is allowed for: a tag the app did not
    read when the person tapped, and reads now beside the tap, is the one they tapped."""
    got = [r["mark"] for r in reads if _near(r, p)]
    if p.get("tapped") and not got:
        had = p.get("beside") or []
        new = sorted((_apart(r, p), r["mark"]) for r in reads if (_in(p["box"], r) if p.get("box") else _apart(r, p) < FINGER_PT)
                     and not any(b[0] == r["mark"] and abs(b[1] - r["x"]) < 2 and abs(b[2] - r["y"]) < 2 for b in had))
        got = [m for _d, m in new[:1]]
    return got


def disputed(doc: Dict[str, Any], p: Dict[str, Any], reads: Optional[Sequence[Dict[str, Any]]] = None) -> List[str]:
    """THE DRAWING'S READING AND THE PERSON'S ANSWER DISAGREE: the marks the app reads at an answered place that it did not
    read when the person answered, and that are not the answer. A read tag counts and the place is asked again, with both
    in front of the person; it is never dropped for an answer given before anybody knew of it."""
    if p.get("answer") not in (psq.YES, psq.NO):
        return []
    now = reads_at(doc.get("reads") or [] if reads is None else reads, p)
    return [m for m in now if m != (p.get("mark") if p["answer"] == psq.YES else None) and m not in (p.get("read_then") or [])]


def open_places(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Places still waiting for a person. A place proven not to be a tag waits for nobody (not_counted)."""
    return [p for p in doc.get("places") or [] if (p.get("answer") not in (psq.YES, psq.NO) and not p.get("excused"))
            or disputed(doc, p) or _unlisted_now(doc, p)]


def _unlisted_now(doc: Dict[str, Any], p: Dict[str, Any]) -> bool:
    """a place named a mark no list has any more: it waits for another answer"""
    return p.get("answer") == psq.YES and family_named(doc, p) is None


def place_words(p: Dict[str, Any]) -> str:
    """where on the sheet, so a person can find it on the drawing itself"""
    return f"{float(p['x']) / 72:.1f} in from the left, {float(p['y']) / 72:.1f} in from the top"


def left_out(docs: Sequence[Dict[str, Any]], items: Sequence[Dict[str, Any]],
             groups: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """not_counted, and every excused place of a sheet whose check is not built (or is out of date): nothing leaves without
    a trace, whether or not anybody has opened the questions"""
    have = {(str(d.get("track") or "filed"), str(d.get("sheet_number"))) for d in docs}
    return not_counted(docs, groups) + [
        {"sheet": h["sheet"], "floor": psq.floor_name(h.get("sheet_title"), h["sheet"]), "track": str(h.get("track") or "filed"),
         "mark": p.get("mark_read"), "why": p["excused"], "counted": False, "place": place_words(p)}
        for h in items if (str(h.get("track") or "filed"), str(h["sheet"])) not in have
        for p in h.get("excused") or []]


def _said(p: Dict[str, Any], what: str, read: str = "") -> str:
    return (f"{p.get('answered_by_name') or 'A team member'} answered \"{what}\""
            + (f" on {psq.when(p.get('answered_at'))}" if p.get("answered_at") else "")
            + (f", where the app read {read}" if read else "") + ".")


def not_counted(docs: Sequence[Dict[str, Any]], groups: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """NOT SILENT: every place left out of the count, with its reason and its picture (group and spot): the ones the app
    excused, with the mark a person gives by saying it is a door or window after all; and the ones a PERSON said are not a
    tag (`person`), with who and when, so a mistaken answer can be seen and taken back. The places a person's answer COUNTS
    are listed after them (`counted` and `person`), for the same reason. `groups`: the tag questions' own places."""
    out, yes = [], []
    for d in sorted(docs, key=lambda d: psq.floor_order_key(_where(d))):
        for p in d.get("places") or []:
            person = p.get("answer") in (psq.YES, psq.NO) and not p.get("excused") and not disputed(d, p)
            if not p.get("excused") and not person:
                continue
            named = person and p["answer"] == psq.YES
            if named and p.get("mark") in reads_at(d.get("reads") or [], p):
                continue                                    # the app reads the same there: its own count, not the person's
            by_width = psq.width_tag_at(d, p) if named else None
            row = {"group_id": d["_id"], "spot_id": p["id"], "sheet": d.get("sheet_number"), "floor": _where(d),
                   "track": str(d.get("track") or "filed"), "place": place_words(p),
                   "mark": p.get("mark_read"), "noun": psq.noun((p.get("families") or [None])[0]), "why": p.get("excused"),
                   "counted": p.get("answer") == psq.YES,
                   "seen": stamp(d, p["id"]), "shown": psq.shown_hash("outline", [(d["_id"], p["id"])])}
            if named:
                row.update(person=True, mark=p.get("mark"), noun=psq.noun(family_named(d, p)),
                           why=_said(p, f"It is a tag: {p.get('mark')}"))
                if by_width:                                # ONE DOOR IS IN ONE ROW: it is in the row of its width
                    row.update(counted=False, why=f"{row['why']} The app counts this door by the width printed at it, "
                                                 f"{by_width['text']}, so it is not counted as {p.get('mark')} as well.")
            elif person:
                read = ", ".join(p.get("read_then") or [])
                row.update(person=True, mark=read or None, why=_said(p, "Not a tag", read))
            (yes if named and not by_width else out).append(row)
    for g in sorted(groups, key=lambda g: psq.floor_order_key(_where(g))):
        if g.get("status") != psq.READY:
            continue
        added = psq._counted_yes(g)
        own = [q for d in docs if (d.get("page_hash"), str(d.get("track") or "filed")) == (g.get("page_hash"), str(g.get("track") or "filed"))
               for q in d.get("places") or []]
        for p in g.get("spots") or []:
            counted = any(p is a for a in added)
            if psq.is_disputed(g, p) or not (counted or p.get("answer") == psq.NO):
                continue
            # A PERSON WHO NAMED THE PLACE F1 DID NOT ANSWER "NOT A D36 TAG": it is said once, on the sheet's own check, in their
            # words; once taken back there it is being asked again, and nothing is said of it here
            there = [q for q in own if _stands_at(q, p)]
            named = p.get("named") or next((q.get("mark") for q in there if q.get("answer") == psq.YES and not counted and q.get("mark") != g.get("tag")
                                            and psq.said_when(q) == psq.said_when(p)), None)
            if named and there:
                continue
            (yes if counted else out).append({
                "group_id": g["_id"], "spot_id": p["id"], "sheet": g.get("sheet_number"), "floor": _where(g),
                "track": str(g.get("track") or "filed"), "place": place_words(p), "mark": g.get("tag"), "noun": g.get("noun"),
                "why": _said(p, f"It is a {g.get('tag')} {g.get('noun') or 'tag'}" if counted else f"It is a tag: {named}" if named else f"Not a {g.get('tag')} tag"),
                "counted": counted, "person": True, "seen": psq.answer_stamp(g, p["id"]),
                "shown": psq.shown_hash(psq.single_kind(p), [(g["_id"], p["id"])])})
    return out + yes


def current(doc: Dict[str, Any], page: Optional[Dict[str, Any]]) -> bool:
    return page is not None and psq.page_hash(page.get("file_hash"), page.get("page_number")) == doc.get("page_hash")


def stamp(doc: Dict[str, Any], place_id: str) -> str:
    if place_id == psq.COMPLETE:
        c = doc.get("completeness") or {}
        return f"{c.get('answer')}|{c.get('answered_at')}|{signature(doc)}"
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
         "floor": floor, "question": "Is this a door or window tag?", "followup": bool(p.get("tapped")),
         "where": f"{floor} (sheet {doc.get('sheet_number')})",
         "help": _help(doc, p),
         "callout": "", "hidden": False, "marks": marks_for(doc, p),
         "buttons": {"yes": "It is a tag", "no": "Not a tag", "not_sure": "Not sure"},
         "answer": p.get("answer"), "seen": stamp(doc, p["id"]),
         "finishes": f"A sheet is not confirmed until every one of these is answered.", "building_blocked_by": []}
    if _unlisted_now(doc, p):
        q["answer"] = None
    return psq._stamp(q if not disputed(doc, p) else dict(q, dispute=True, answer=None), "outline", [(doc["_id"], p["id"])])


def _help(doc: Dict[str, Any], p: Dict[str, Any]) -> str:
    do = " If it is a tag, choose its mark from the schedule. If it is not, answer \"Not a tag\"."
    now = disputed(doc, p)
    if now:
        said = f"\"{p.get('mark')}\"" if p["answer"] == psq.YES else "\"Not a tag\""
        return (f"The app now reads {', '.join(now)} here, but {p.get('answered_by_name') or 'a team member'} answered {said}. "
                f"Look again: the latest answer is the one that counts." + do)
    if p.get("answer") == psq.YES:
        return f"This was answered {p.get('mark')}, and the schedule no longer lists that mark." + do
    if p.get("tapped"):
        before = p.get("said_before") or {}
        return ("The yellow box marks the place you tapped." + (
            f" {before.get('answered_by_name') or 'A team member'} answered \"Not a tag\" here before." if before else "") + do
            + psq.typical_words(doc))
    if str(p.get("words") or "").strip():
        return (f"The yellow box marks an outline drawn like a tag. The app reads \"{str(p['words']).strip()[:24]}\" in it, "
                "and no schedule it read lists that mark." + do + psq.typical_words(doc))
    return "The yellow box marks an outline drawn like a tag with no tag the app can read in it." + do + psq.typical_words(doc)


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
        qs.append(outlines_question(plain))
    return qs


def outlines_question(plain: Sequence[Tuple[Dict[str, Any], Dict[str, Any]]]) -> Dict[str, Any]:
    """Several outlines with no readable tag as ONE question: is any of them a tag?"""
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
    return psq._stamp(q, "aside", [(d["_id"], p["id"]) for d, p in plain])


def floor_questions(docs: Sequence[Dict[str, Any]], with_group: Sequence[Tuple[str, str]]) -> List[Dict[str, Any]]:
    """The one completeness question of a sheet whose tag shape could not be learned and that no group's question covers. One a
    person answered stays, with their answer, also when the app has since learned the shape and checks the sheet itself.
    Plans that are the same drawing with the same tags (typical floors) are one question."""
    out = []
    same: Dict[Any, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = {}
    for doc in sorted(docs, key=lambda d: psq.floor_order_key(_where(d))):
        done = floor_answer(doc)
        if not doc.get("unlearned") and done not in (psq.YES, psq.NO) or not doc.get("reads") or open_places(doc) \
                or (doc.get("track"), doc.get("sheet_number")) in set(with_group):
            continue
        cw = psq.complete_text(doc)
        q = {"kind": "complete", "group_id": doc["_id"], "spot_id": psq.COMPLETE, "tag": "", "sheet": doc.get("sheet_number"),
             "floor": _where(doc), "question": cw["question"], "where": cw["where"], "help": cw["help"],
             "buttons": {"yes": cw["yes"], "no": cw["no"], "not_sure": cw["not_sure"]}, "tap": True,
             "answer": done, "seen": stamp(doc, psq.COMPLETE),
             "finishes": "This last look is what lets this floor's counts be confirmed.", "building_blocked_by": []}
        q = psq._stamp(q, "floor", [(doc["_id"], psq.COMPLETE)])
        key = doc["_id"] if done is not None or not doc.get("drawing") else (
            doc.get("track"), doc["drawing"],
            tuple(sorted((r["mark"], round(r["x"]), round(r["y"])) for r in doc.get("reads") or [])))
        same.setdefault(key, []).append((doc, q))
    for got in same.values():
        out.append(got[0][1] if len(got) == 1 else _same_floors(got))
    return out


# ── IS THE LOOK AT A FLOOR WORTH A PERSON'S TIME? (ruling 2026-12-30) ──
def known_short(records: Sequence[Dict[str, Any]]) -> set:
    """{(set, sheet)} where the app KNOWS "are all the tags circled?" is No: it read the tags from a picture, which it says itself
    gives only some of them, or it read a tag there that no schedule lists and that has no circle (a person may have said it is none)."""
    out = set()
    for r in records:
        px = r.get("payload") if isinstance(r.get("payload"), dict) else {}
        if _opening_row(r) and px.get("count_basis") == OCR_BASIS:
            out.add((str(px.get("track") or "filed"), str(r.get("sheet_number"))))
        elif r.get("record_type") == "set_health" and (r.get("kind") == "tag_outline_unread" or (
                # (one that is counted from the plans has its circle; one no outline was read round is a word on the sheet)
                r.get("kind") == UNLISTED and not r.get("proven") and not r.get("said_no") and not r.get("another_thing") and not str(r.get("unlisted_why") or "").endswith("no tag outline read"))):
            out.add((str(r.get("track") or "filed"), str(r.get("sheet"))))
    return out


def settled_by_a_yes(records: Sequence[Dict[str, Any]], blocked: Any = ()) -> set:
    """{(set, sheet)} where "yes, every tag has a circle" changes what the report says: a count there, or a total this sheet belongs
    to, is "at least" ONLY because the app could not look for tags it missed, or because of that and other questions a person can
    answer. Where something no answer settles holds it open too, a yes leaves it as it was. `records`: with every answer given so
    far (mark_open). `blocked`: the (set, mark) whose total no answer finishes."""
    out, totals, pictured = set(), set(), set()
    for r in records:
        px = r.get("payload")
        if not _opening_row(r):
            continue
        track, mark = str(px.get("track") or "filed"), str(r.get("label"))
        if px.get("count_basis") == OCR_BASIS:
            pictured.add((track, mark))
            continue
        # (what the elevations contradict stays open whatever a person says of the plan: lib.plan_elevation_marks)
        if px.get("open") and not px.get("untagged") and not px.get("doubt") and not px.get("differs"):
            out.add((track, str(r.get("sheet_number"))))
        if px.get("open_any") and not px.get("untagged_any") and not px.get("doubt_any") and not px.get("differs_any") and (track, mark) not in blocked:
            totals.add((track, mark))
    totals -= pictured
    for h in records:
        if h.get("record_type") == "set_health" and h.get("kind") == HEALTH and h.get("unlooked", bool(h.get("unlearned"))):
            track, unknown = str(h.get("track") or "filed"), set(h.get("unlearned") or [])
            if any((track, str(m)) in totals for m, f in (h.get("marks") or {}).items() if f in unknown):
                out.add((track, str(h.get("sheet"))))
    return out


def looks_worth_asking(questions: Sequence[Dict[str, Any]], docs: Dict[str, Dict[str, Any]], records: Sequence[Dict[str, Any]],
                       blocked: Any = ()) -> List[Dict[str, Any]]:
    """The questions without the looks at a floor that are not worth asking: the app knows the answer is No, or a Yes would settle
    nothing. One that has its answer stays, to be seen and changed. `docs`: every question's own document by its id.

    A sheet with a tag that is one letter from a listed mark ("D05E" beside D05) keeps its look: tapping that tag in the picture and
    naming it is the only way a person can settle which mark it is."""
    known, settles = known_short(records), settled_by_a_yes(records, blocked)
    named_there = {(str(h.get("track") or "filed"), str(h.get("sheet"))) for h in records if h.get("record_type") == "set_health"
                   and h.get("kind") == HEALTH and h.get("unlooked", bool(h.get("unlearned"))) and any(d.get("tag") for d in h.get("doubts") or [])}
    known, settles = known - named_there, settles | named_there

    def worth(q):
        d = docs.get(str(q["group_id"])) or {}
        key = (str(d.get("track") or "filed"), str(d.get("sheet_number")))
        # (the look that belongs to one tag's places is what makes that tag's number: a yes there always settles something)
        return key not in known and (not str(q["group_id"]).startswith(PREFIX) or key in settles)
    out = []
    for q in questions:
        looks = q.get("singles") or [q]
        if q.get("kind") not in _FLOOR_KINDS or q.get("answer") in (psq.YES, psq.NO) or all(worth(x) for x in looks):
            out.append(q)
        elif q.get("singles"):                  # floors asked together: those still worth it, one_floor_question joins them again
            out += [x for x in looks if worth(x)]
    return out


def _same_floors(got) -> Dict[str, Any]:
    floors = [_where(d) for d, _q in got]
    key = "sc-floors-" + hashlib.sha1("|".join(sorted(d["_id"] for d, _q in got)).encode()).hexdigest()[:16]
    q = {"kind": "complete_group", "group_id": key, "spot_id": key, "tag": "", "sheet": None, "floor": ", ".join(floors),
         "question": "Are all the door and window tags circled on each of these floors?",
         "where": "The same drawing on " + ", ".join(floors), "callout": "", "hidden": False, "answer": None,
         "help": "These floors are one drawing with the same tags. Look at every picture.", "not_sure_opens_singles": True,
         "buttons": {"yes": "Yes, every one has a circle", "no": "No: let me look floor by floor",
                     "not_sure": "Not sure: show me floor by floor"},
         "members": [{"group_id": d["_id"], "spot_id": psq.COMPLETE, "seen": stamp(d, psq.COMPLETE), "floor": _where(d),
                      "sheet": d.get("sheet_number"), "label": _where(d)} for d, _q in got],
         "singles": [s for _d, s in got], "finishes": f"One answer confirms {len(got)} floors.",
         "building_blocked_by": []}
    return psq._stamp(q, "floorset", [(d["_id"], psq.COMPLETE) for d, _q in got])


# ── AT MOST THREE QUESTIONS A DRAWING SET ──
MAX_QUESTIONS = 3
BUDGET = "plan_question_budget"
NOT_ASKED_WHY = ("the app asks at most three door and window questions for a drawing set, and this one was not among them: "
                 "the count stays \"at least\", so count it on the drawing")
_FLOOR_KINDS = ("complete", "complete_group")


def _floor_members(q: Dict[str, Any]) -> List[Dict[str, Any]]:
    return q.get("members") or [{"group_id": q["group_id"], "spot_id": q["spot_id"], "seen": q.get("seen"),
                                 "floor": q.get("floor"), "sheet": q.get("sheet")}]


def one_floor_question(questions: Sequence[Dict[str, Any]], track_of: Callable[[str], str]) -> List[Dict[str, Any]]:
    """The floor looks a set still has to take are ONE question, its floors swiped through."""
    open_: Dict[str, List[Dict[str, Any]]] = {}
    for q in questions:
        if q.get("kind") in _FLOOR_KINDS and q.get("answer") not in (psq.YES, psq.NO):
            open_.setdefault(track_of(_floor_members(q)[0]["group_id"]), []).append(q)
    out = list(questions)
    for qs in open_.values():
        if len(qs) < 2:
            continue
        members, singles = [], []
        for q in qs:
            seen_floor = False
            for m in _floor_members(q):
                members.append(dict(m, label=m.get("label") or m.get("floor"), same_picture=seen_floor))
                seen_floor = q["kind"] == "complete"        # the groups of one floor share its picture
            singles += q.get("singles") or [q]
        floors = list(dict.fromkeys(str(m.get("floor")) for m in members))
        key = "sc-floors-" + hashlib.sha1("|".join(sorted(m["group_id"] for m in members)).encode()).hexdigest()[:16]
        one = {"kind": "complete_group", "group_id": key, "spot_id": key, "tag": "", "sheet": None, "floor": ", ".join(floors),
               "question": "Are all the door and window tags circled on each of these floors?",
               "where": f"{len(floors)} floors: " + ", ".join(floors), "callout": "", "hidden": False, "answer": None,
               "help": "Swipe through the floors and look at each picture.", "not_sure_opens_singles": True,
               "buttons": {"yes": "Yes, every one has a circle", "no": "No: let me look floor by floor",
                           "not_sure": "Not sure: show me floor by floor"},
               "members": members, "singles": singles, "finishes": f"One answer confirms {len(floors)} floors.",
               "building_blocked_by": []}
        psq._stamp(one, "floorset", [(m["group_id"], m["spot_id"]) for m in members])
        at = out.index(qs[-1])
        out[at] = one
        out = [q for q in out if not any(q is x for x in qs)]
    return out


def kinds_counted(fams: Sequence[Any]) -> set:
    """the kinds of tag these families are ("DOOR AND WINDOW SCHEDULE" is both); empty when one of them says neither"""
    fams = [str(f or "").upper() for f in fams]
    kinds = {k for k in ("door", "window") if any(k.upper() in f for f in fams)}
    return kinds if all(any(k.upper() in f for k in kinds) for f in fams) else set()


def once_per_drawing(questions: Sequence[Dict[str, Any]], docs: Dict[str, Dict[str, Any]], circles: Dict[Tuple[str, Any], str]
                     ) -> List[Dict[str, Any]]:
    """THE SAME PICTURE OF THE SAME SHEET IS ASKED ONCE, whichever drawing sets hold it. The same page of the same file
    (`page_hash`) IS one drawing: a question of a later set, all of whose places (the same tag, the same spot) are in an open
    question of an earlier one, is not shown. The answer is written on both (server._spot_carry_answers). So is the look at a
    floor whose picture shows the same circles, and it waits while a place on that page is still being asked in the earlier set.
    `docs`: the document of every place by its id; `circles`: {(set, page_hash): the circles its picture shows}. Anything else is
    another drawing, or another question, and is asked as before."""
    open_: List[Tuple[Any, ...]] = []             # (set, page, what is asked, x, y) of the open questions shown so far

    def places(q):
        for m in q.get("members") or [q]:
            d = docs.get(str(m["group_id"])) or {}
            head = (str(d.get("track") or "filed"), d.get("page_hash"))
            if m["spot_id"] == psq.COMPLETE:
                yield head + (("floor", q.get("tags")), 0.0, 0.0)
                continue
            p = next((p for k in ("spots", "places") for p in d.get(k) or [] if str(p.get("id")) == str(m["spot_id"])), None)
            yield head + ((("tag", d.get("tag")) if d.get("tag") else ("outline", p.get("mark_read"))) if p else None,
                          float((p or {}).get("x") or 0), float((p or {}).get("y") or 0))

    def asked(at):
        t, page, what, x, y = at
        if not page or what is None:
            return False
        for t2, page2, what2, x2, y2 in open_:
            if t2 == t or page2 != page:
                continue
            if what[0] == "floor":
                if (what2 == what or what2[0] != "floor") and circles.get((t, page)) == circles.get((t2, page), ""):
                    return True
            elif what2 == what and abs(x2 - x) < 2 and abs(y2 - y) < 2:
                return True
        return False
    order = sorted(range(len(questions)), key=lambda i: (str((docs.get(str(_first(questions[i]))) or {}).get("track") or "filed") != "filed", i))
    keep = set()
    for i in order:
        q = questions[i]
        at = list(places(q))
        if q.get("answer") is None and at and all(asked(a) for a in at):
            continue
        keep.add(i)
        if q.get("answer") is None:
            open_ += [a for a in at if a[1] and a[2] is not None]
    return [q for i, q in enumerate(questions) if i in keep]


def kinds_with_no_marks(fams: Dict[str, Dict[str, Any]]) -> List[str]:
    """the kinds of tag with a schedule none of whose marks the app counts (bare numbers, or marks it could not read)"""
    return sorted({k for n, f in fams.items() if not f.get("tags") for k in kinds_counted([n])})


def one_kind_counted(checks: Sequence[Dict[str, Any]], items: Sequence[Dict[str, Any]]) -> Optional[str]:
    """the one kind of tag the app counts on these sheets, else None. A schedule's title alone does not say it (a door schedule may list
    W1): every mark must be of that kind by its letter ("D-3"), or the set have a schedule of the other kind whose marks are not
    counted (the reading's items say so) and no mark speak of it."""
    marks = {m: f for c in checks for m, f in (c.get("marks") or {}).items()}
    kinds = kinds_counted(list(marks.values()))
    if len(kinds) != 1 or any(c.get("widths") or (item_for(items, c.get("track"), c.get("sheet_number")) or {}).get("width_doors") for c in checks):
        return None                             # (doors counted by the width printed at them are counted doors)
    kind = next(iter(kinds))
    other = "window" if kind == "door" else "door"
    of_kind = lambda k, m: bool(re.match(k[0].upper() + r"[-. ]?\d", str(m).upper()))  # noqa: E731
    apart = all(other in ((item_for(items, c.get("track"), c.get("sheet_number")) or {}).get("kinds_not_counted") or ()) for c in checks)
    return kind if all(of_kind(kind, m) for m in marks) or apart and not any(of_kind(other, m) for m in marks) else None


#: psq.complete_text's words for what the picture circles
_CIRCLES = "Every door tag that is counted has a green circle and every window tag a blue one."


def ask_what_is_circled(questions: Sequence[Dict[str, Any]], docs: Dict[str, Dict[str, Any]], checks: Sequence[Dict[str, Any]],
                        items: Sequence[Dict[str, Any]] = ()) -> None:
    """THE LOOK AT A FLOOR ASKS ONLY ABOUT THE KIND THE APP COUNTS. Where the door marks are bare numbers the app does not count, no
    door tag ever has a circle: "are all the door and window tags circled?" has no honest Yes, and the windows would never be
    confirmed. `docs`: every question's own document by its id; `checks` hold what is counted on each sheet. Changes the words
    (never what is asked about: the ids and the answer are the same)."""
    of = {(str(c.get("track") or "filed"), str(c.get("sheet_number"))): c for c in checks}

    def circled(q, on):
        """what has a circle in these pictures, and in which colour: only what is there"""
        have = {what for c in on for _x, _y, what in psq.floor_marks([], c)[0]}
        kinds = [k for k in ("door", "window") if k in have]
        texts = sorted({str(t["text"]) for c in on for t in c.get("widths") or []}, key=lambda t: (len(t), t))
        old = any("widths" not in c and (item_for(items, c.get("track"), c.get("sheet_number")) or {}).get("width_doors") for c in on)
        if not (texts or old):
            return
        some = ", ".join(texts[:3]) + (" ..." if len(texts) > 3 else "")
        said = ["every counted door tag"] if "door" in kinds else []
        said += [f"every door counted by the width printed at it ({some}, a small circle)"] if texts else []
        green = "Green circles: " + " and ".join(said) + ". " if said else ""
        blue = "Blue circles: every counted window tag. " if "window" in kinds else ""
        left = ("The doors counted by the width printed at them (an oval such as 36\") are counted too, but have no circle in "
                "this picture: do not tap those. ") if old else ""
        rest = str(q.get("help") or "").replace(_CIRCLES + " ", "")
        q["help"] = green + blue + left + rest
        q["circles_say"] = (green + blue + left).strip()

    def say(q):
        for s in q.get("singles") or []:
            say(s)
        if q.get("kind") not in _FLOOR_KINDS:
            return
        on = [of.get((str(d.get("track") or "filed"), str(d.get("sheet_number"))))
              for d in (docs.get(str(m["group_id"])) or {} for m in q.get("members") or [q])]
        kind = one_kind_counted(on, items) if all(on) else None
        if kind is None:
            circled(q, [c for c in on if c])
            return
        q["tags"] = kind
        q["question"] = q["question"].replace("door and window tags", f"{kind} tags")
        q["help"] = str(q.get("help") or "").replace(_CIRCLES, (
            f"Every {kind} tag that is counted has a circle. This is only about the {kind} tags: the app does not count "
            f"{'window' if kind == 'door' else 'door'} tags on these drawings.")).replace("If a door or window tag has", f"If a {kind} tag has")
    for q in questions:
        say(q)


def _unanswered(q: Dict[str, Any]) -> bool:
    return not q.get("followup") and q.get("answer") not in (psq.YES, psq.NO)


def fold_to_fit(questions: Sequence[Dict[str, Any]], chosen: Dict[str, List[List[str]]], track_of: Callable[[str], str],
                spot_of: Callable[[str, str], Any], floor_later: Sequence[str] = (), most: Optional[int] = None
                ) -> List[Dict[str, Any]]:
    """WHEN A SET HAS MORE TO ASK THAN IT MAY, its places are asked together instead of being left out: three different D36
    places and the floor look are two questions (the three pictures, then the floor), never three answers that settle
    nothing. `floor_later`: the sets whose floor look comes once their places are answered; it keeps its slot. First the
    places of one mark together, then every place of the set, then every unread outline. Nothing is folded while all of it
    fits; what was asked as one stays one."""
    most = MAX_QUESTIONS if most is None else most
    out = list(questions)

    def fold(qs):
        nonlocal out
        qs = [q for q in qs if any(q is o for o in out)]
        if len(qs) < 2 or sum(len(q.get("members") or [q]) for q in qs) > psq.MAX_GROUP:
            return
        one = (outlines_question(sum(([spot_of(m["group_id"], m["spot_id"]) for m in q.get("members") or [q]] for q in qs), []))
               if str(_slot(qs[0])[0]).startswith(PREFIX) else psq.fold_question(qs, spot_of))
        i = next(i for i, q in enumerate(out) if q is qs[0])
        out[i] = one
        out = [q for q in out if not any(q is x for x in qs)]

    def places(track):
        """the place questions of a set that can stand in one question with others: [(kind, mark), question]"""
        got = []
        for q in out:
            if q.get("kind") in _FLOOR_KINDS or q.get("dispute") or not _unanswered(q) or track_of(_first(q)) != track:
                continue
            if str(_first(q)).startswith(PREFIX):
                if q.get("kind") == "spot" or q["verdicts"]["yes"] == psq.V_NOT_TAG:
                    got.append((("outline", ""), q))
            elif q["verdicts"].get("yes") == psq.V_TAG and not q.get("table_rows"):
                got.append((("hidden" if q.get("hidden") else "plain", q.get("tag")), q))
        return got
    for track in sorted({track_of(_first(q)) for q in out}):
        slots = [set(s) for s in chosen.get(track) or []]
        for s in slots:                                     # one slot, one question
            again = [(k, q) for k, q in places(track) if set(_slot(q)) & s]
            for kind in ("plain", "hidden", "outline"):
                fold([q for k, q in again if k[0] == kind])

        def over():
            new = [q for q in out if _unanswered(q) and track_of(_first(q)) == track and not any(set(_slot(q)) & s for s in slots)]
            n = len([q for q in new if q.get("kind") not in _FLOOR_KINDS])
            floor = (track in set(floor_later) or len(new) > n) and not any("floor" in s for s in slots)
            return n > 0 and n + int(floor) > most - len(slots)
        fresh = lambda: [(k, q) for k, q in places(track) if not any(set(_slot(q)) & s for s in slots)]
        for key in dict.fromkeys(k for k, _q in fresh() if k[0] != "outline"):
            if over():
                fold([q for k, q in fresh() if k == key])
        for kind in ("plain", "hidden", "outline"):
            if over():
                fold([q for k, q in fresh() if k[0] == kind])
    return out


def _first(q: Dict[str, Any]) -> str:
    return str((q.get("members") or [q])[0]["group_id"])


def _slot(q: Dict[str, Any]) -> List[str]:
    if q.get("kind") in _FLOOR_KINDS:
        return ["floor"]
    if q.get("slot"):                       # (its id says what it holds; the kind of mark it is about stays the same question)
        return [q["slot"]]
    return sorted(f"{m['group_id']}/{m['spot_id']}" for m in (q.get("members") or [q]))


def within_cap(questions: Sequence[Dict[str, Any]], chosen: Dict[str, List[List[str]]], track_of: Callable[[str], str],
               most: Optional[int] = None, floor_later: Sequence[str] = (), floor_waits: Sequence[str] = ()) -> Tuple[List[Dict[str, Any]], Dict[str, List[List[str]]], List[Dict[str, Any]]]:
    """(the questions to show, what is now chosen per set, the ones not asked). The three most valuable questions of a set
    are chosen once: a place in dispute first, then the answers that settle the most places; a question about which size to
    order comes after every question a count waits for (its type is counted either way), and one about marks with no door drawn at
    them (`unproven`, lib.plan_mark_questions) after the others. A chosen question stays (its
    places opened one at a time are the same question); a place the person tapped follows from their own "No" and is free.
    THE FLOOR LOOK KEEPS A SLOT (`floor_later`: it comes once the places are answered): without it no answer settles a floor. It
    is ONE look, after the last place shown is answered (`floor_waits`: the sets with a floor that has one), never one look now
    and another for the next floor."""
    most = MAX_QUESTIONS if most is None else most
    chosen = {t: [list(s) for s in slots] for t, slots in chosen.items()}
    order = sorted(range(len(questions)), key=lambda i: (not questions[i].get("dispute"), questions[i].get("kind") == "size", bool(questions[i].get("unproven")),
                                                         -int(questions[i].get("count") or len(questions[i].get("members") or [1])), i))
    keep, dropped = set(), []
    looks = set(floor_later) | {track_of(_first(q)) for q in questions if q.get("kind") in _FLOOR_KINDS and _unanswered(q)}
    for i in order:
        q = questions[i]
        # nothing is being asked of anybody; and a size that waits for the architect stays where his answer is written down, whichever
        # types a new reading counts more doors of
        if q.get("followup") or q.get("answer") in (psq.YES, psq.NO) or q.get("kind") == "size" and q.get("waiting"):
            keep.add(i)
            continue
        track = track_of(_first(q))
        slots = chosen.setdefault(track, [])
        key = _slot(q)
        kept = int(track in looks and q.get("kind") not in _FLOOR_KINDS and most > 1 and not any("floor" in s for s in slots))
        if any(set(key) & set(s) for s in slots):
            keep.add(i)
        elif len(slots) < most - kept:
            slots.append(key)
            keep.add(i)
        else:
            dropped.append(q)
    shown = [q for i, q in enumerate(questions) if i in keep]
    first = {track_of(_first(q)) for q in shown if q.get("kind") not in _FLOOR_KINDS and q.get("answer") is None} & set(floor_waits)
    return [q for q in shown if not (q.get("kind") in _FLOOR_KINDS and _unanswered(q) and track_of(_first(q)) in first)], chosen, dropped


def twins(docs: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{id of a sheet's check: the check it is a copy of}: the same page of the same file in two drawing sets, read the same
    way (plan_spot_questions.twins). It is asked once and both hold its answers."""
    first: Dict[Any, Dict[str, Any]] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for d in sorted((d for d in docs if d.get("page_hash") and d.get("content")),
                    key=lambda d: (str(d.get("track") or "filed") != "filed", str(d.get("track")), str(d["_id"]))):
        one = first.setdefault((d["page_hash"], d["content"]), d)
        if one is not d and (one.get("track") or "filed") != (d.get("track") or "filed"):
            out[str(d["_id"])] = one
    return out


def with_twins(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    copy_of = twins(docs)
    return [dict(d, places=copy_of[str(d["_id"])].get("places") or [], completeness=copy_of[str(d["_id"])].get("completeness"))
            if str(d["_id"]) in copy_of else d for d in docs]


# ── the takeoff ────────────────────────────────────────────────────────────

def apply(records: Sequence[Dict[str, Any]], docs: Sequence[Dict[str, Any]],
          pages: Dict[Tuple[Any, int], Dict[str, Any]], groups: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """The records with each sheet's answers: a place a person named a mark is counted (through the one path every person
    answer counts by: plan_spot_questions.apply_to_records), and the sheet's item says how many places are still open."""
    recs = list(records)
    by_key = {(d.get("track") or "filed", d.get("sheet_number")): d for d in docs
              if current(d, psq.page_of(pages, d))}
    pseudo, markers = [], []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}          # what a person looked at, sheet by sheet, and said every one is circled
    for g in groups:
        if psq._completeness(g) == psq.YES and psq.confirmed_count(g) is not None and current(g, psq.page_of(pages, g)):
            seen.setdefault((str(g.get("track") or "filed"), str(g.get("sheet_number"))), {"marks": set(), "widths": False})["marks"].add(str(g.get("tag")))
    for key in {(str(h.get("track") or "filed"), str(h.get("sheet"))) for h in recs if h.get("record_type") == "set_health" and h.get("kind") == UNLISTED}:
        recs = _named_otherwise(recs, key, _said_on(key, by_key.get(key), groups))
    for h in list(recs):
        if h.get("record_type") != "set_health" or h.get("kind") != HEALTH:
            continue
        i = next(j for j, r in enumerate(recs) if r is h)        # where it is NOW: a sheet before it may have lost a row
        key = (str(h.get("track") or "filed"), str(h.get("sheet")))
        doc = by_key.get(key)
        if any(d.get("tag") for d in h.get("doubts") or []):      # what a person says a tag no schedule lists is, it is
            said = _said_on(key, doc, groups)
            h = dict(h, doubts=[d for d in h["doubts"] if not d.get("tag") or not any(
                _speaks_of(p, d) and (m is not None or p.get("mark_no") in (None, d["mark"])) for p, m in said)])
            recs[i] = h
        if doc is None:
            recs[i] = dict(h, open=len(h.get("places") or []), unlooked=bool(h.get("unlearned")))
            continue
        reads = h.get("reads") or []
        said_no = [(str(g.get("tag")), sp) for g in groups if str(g.get("track") or "filed") == str(doc.get("track") or "filed")
                   and str(g.get("sheet_number")) == str(doc.get("sheet_number")) for sp in g.get("spots") or [] if sp.get("answer") == psq.NO]
        if h.get("doubts"):                            # a place a person says is no tag, or names this one mark, leaves nothing in doubt
            here_no = [p for p in doc.get("places") or [] if p.get("answer") == psq.NO]
            here_yes = [p for p in doc.get("places") or [] if p.get("answer") == psq.YES]
            h = dict(h, doubts=[d for d in h["doubts"] if not any(m == d["mark"] and _near(sp, d) for m, sp in said_no)
                                and (d.get("tag") or not any(_near(p, d) for p in here_no))
                                and not (d.get("one") and any(p.get("mark") == d["mark"] and _near(p, d) for p in here_yes))])
        # (a person who said a tag has no circle, and showed none, is not overruled by what the app finds itself)
        looked = floor_answer(doc)
        shown = any(p.get("tapped") for p in doc.get("places") or [])
        if looked == psq.YES:                          # (a look given before the width tags had circles was not a look at them)
            on = seen.setdefault(key, {"marks": set(), "widths": False})
            on["marks"] |= {str(m) for m in doc.get("marks") or {}}
            on["widths"] = bool(doc.get("widths")) and (doc.get("completeness") or {}).get("tags") == signature(doc)
        unlooked = looked == psq.NO and not shown or bool(h.get("unlearned") or doc.get("unlearned")) and looked != psq.YES
        # a check made from another reading of the sheet hides nothing: the sheet is open until it is built again
        old = stale(doc, h)
        at_odds = [p for p in doc.get("places") or [] if disputed(doc, p, reads)]
        recs[i] = dict(h, open=max(len(open_places(doc)), int(old), len(at_odds)), unlooked=unlooked,
                       alone=[] if looked == psq.YES else h.get("alone") or [],
                       named_at=[at for at in h.get("named_at") or [] if not any(p.get("answer") in (psq.YES, psq.NO) and _near(p, {"x": at[0], "y": at[1]})
                                                                                for p in doc.get("places") or [])])
        # the tags the sheet's own questions already counted from a person's yes: one of them is never counted again here
        asked = [{"mark": str(r.get("label")), "x": r["payload"]["label_at"][0], "y": r["payload"]["label_at"][1]} for r in recs
                 if _opening_row(r) and r["payload"].get("count_basis") == psq.PERSON_BASIS and r["payload"].get("label_at")
                 and str(r.get("sheet_number")) == str(doc.get("sheet_number"))
                 and str(r["payload"].get("track") or "filed") == str(doc.get("track"))]
        named: Dict[str, List[Dict[str, Any]]] = {}
        taken: List[Tuple[str, Dict[str, Any]]] = []          # a tag read since stands for ONE place a person named
        for p in doc.get("places") or []:
            if p.get("answer") not in (psq.YES, psq.NO) or p in at_odds:
                continue                                       # in dispute: the read tag counts, "at least", until it is settled
            here = [r for r in reads if r["mark"] in reads_at(reads, p) and _apart(r, p) < FINGER_PT]
            for r in here:
                # a tag the app read, and a person who was shown that reading says is not that one: its row is taken out
                if r["mark"] != (p.get("mark") if p["answer"] == psq.YES else None) and _near(r, p):
                    recs, _n = psq.withdraw_row(recs, str(doc.get("track")), str(doc.get("sheet_number")), r["mark"], r)
            if p["answer"] != psq.YES or family_named(doc, p) is None:
                continue
            here += [r for r in asked if r["mark"] in reads_at(asked, p) and _apart(r, p) < FINGER_PT]
            same = next((r for r in sorted(here, key=lambda r: _apart(r, p)) if r["mark"] == p["mark"]
                         and not any(r is t for _m, t in taken)
                         and (_near(r, p) or not any(q is not p and q.get("answer") == psq.YES and q.get("mark") == p["mark"] and _near(r, q)
                                                     for q in doc.get("places") or []))), None)      # another place's own tag
            if same is not None:                               # read since: counted once
                taken.append((p["mark"], same))
                if p.get("tapped") and not p.get("box") and _apart(same, p) > SAME_TAP_PT + 0.5:      # as near as a tap is still that tag
                    # THE TAG THEY TAPPED, MISSED BY A FINGER, OR ITS NEIGHBOUR? Nothing drawn says which: one door, and "at least"
                    j = next(j for j, r in enumerate(recs) if r.get("record_type") == "set_health" and r.get("kind") == HEALTH
                             and str(r.get("track") or "filed") == str(h.get("track") or "filed") and str(r.get("sheet")) == str(h.get("sheet")))
                    recs[j] = dict(recs[j], doubts=list(recs[j].get("doubts") or []) + [{
                        "mark": p["mark"], "x": p["x"], "y": p["y"],
                        "why": f": a tag {p.get('answered_by_name') or 'a person'} tapped stands close to one the app read later, and is counted as the same one"}])
            elif psq.width_tag_at(h if "widths" in h else doc, p) is not None:
                continue                                       # counted by the width printed at it: said in not_counted
            elif not any(one_tag(p, q) for q in named.get(p["mark"], [])):
                named.setdefault(p["mark"], []).append(p)
        for mark in [m for m in sorted(named) if m in (doc.get("unlisted") or []) or m not in (doc.get("marks") or {})]:
            recs = _more_unlisted(recs, doc, mark, named.pop(mark))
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
        # a yes that added no row (the answers could not be applied) is still a tag that is not counted: the sheet stays open
        for g in pseudo:
            have = sum(1 for r in recs if r.get("record_type") == "glyph" and str(r.get("label")) == g["tag"]
                       and str(r.get("sheet_number")) == g["sheet_number"])
            had = sum(1 for r in records if r.get("record_type") == "glyph" and str(r.get("label")) == g["tag"]
                      and str(r.get("sheet_number")) == g["sheet_number"])
            if have - had < len(g["spots"]):
                recs = [dict(r, open=max(1, r.get("open") or 0)) if r.get("record_type") == "set_health" and r.get("kind") == HEALTH
                        and str(r.get("sheet")) == g["sheet_number"] and str(r.get("track") or "filed") == g["track"] else r
                        for r in recs]
    return _looked_at(settle_unread(recs, docs, groups, pages), seen)


def _looked_at(records: List[Dict[str, Any]], seen: Dict[Tuple[str, str], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A PERSON WHO SAID EVERY TAG IS CIRCLED LOOKED AT THOSE COUNTS (`looked`): of that drawing, and of the marks that picture circled."""
    out = []
    for r in records if seen else ():
        px = r["payload"] if _opening_row(r) else r
        on = seen.get((str(px.get("track") or "filed"), str(r.get("sheet_number") if px is not r else r.get("sheet"))))
        if on and px is not r and str(r.get("label")) in on["marks"]:
            r = dict(r, payload=dict(px, looked=True))
        elif on and px is r and (r.get("kind") == UNLISTED and str(r.get("subject")) in on["marks"] or r.get("kind") == PLAN_TAGS and (
                on["widths"] if r.get("class") in ("width", "sliding") else r.get("class") == "mark" and str(r.get("subject")) in on["marks"])):
            r = dict(r, looked=True)
        out.append(r)
    return out if seen else records


def _speaks_of(p: Dict[str, Any], at: Dict[str, Any]) -> bool:
    """is the place a person spoke about the printed tag at `at`"""
    return _near(p, at) or (_in(p["box"], at) if p.get("box") else bool(p.get("tapped")) and _apart(p, at) < SAME_TAP_PT)


def _said_on(key: Tuple[str, str], doc: Optional[Dict[str, Any]], groups: Sequence[Dict[str, Any]]) -> List[Tuple[Dict[str, Any], Optional[str]]]:
    """[(place, the mark a person gave it, None: no)] of one sheet, from its check and its tag questions. A No to a tag question
    is a No to that question's mark alone (`mark_no`)."""
    out = [(p, p.get("mark") if p["answer"] == psq.YES else None) for p in (doc or {}).get("places") or [] if p.get("answer") in (psq.YES, psq.NO)]
    return out + [(sp if sp["answer"] == psq.YES else dict(sp, mark_no=str(g.get("tag"))), str(g.get("tag")) if sp["answer"] == psq.YES else None)
                  for g in groups if (str(g.get("track") or "filed"), str(g.get("sheet_number"))) == key
                  for sp in g.get("spots") or [] if sp.get("answer") in (psq.YES, psq.NO)]


def _named_otherwise(recs: List[Dict[str, Any]], key: Tuple[str, str], said: Sequence[Tuple[Dict[str, Any], Optional[str]]]) -> List[Dict[str, Any]]:
    """ONE TAG IS ONE DOOR: a tag no schedule lists that a person said is another mark (or no tag) leaves the unlisted mark's own
    count. A mark with none left has no line."""
    out = []
    for h in recs:
        if h.get("record_type") == "set_health" and h.get("kind") == UNLISTED \
                and (str(h.get("track") or "filed"), str(h.get("sheet"))) == key:
            mine = str(h.get("subject"))
            key_ = next((k for k in ("proven", "held") if h.get(k)), None)    # (held: the count a yes would give, lib.plan_mark_questions)
            places = h[key_].get("places") or [] if key_ else [{"x": x, "y": y} for x, y in h.get("printed_at") or []]
            # (a no to a mark that waits for a person is weighed against the answer for its kind there)
            left = [q for q in places if not any(m != mine and not p.get("mark_no") and not (m is None and h.get("place_no")) and _speaks_of(p, q) for p, m in said)]
            if places and not left:
                continue
            if key_ and len(left) < len(places):
                h = dict(h, **{key_: dict(h[key_], count=int(h[key_]["count"]) - (len(places) - len(left)), places=left)})
        out.append(h)
    return out


def _more_unlisted(recs: List[Dict[str, Any]], doc: Dict[str, Any], mark: str, places: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The places a person named a mark that no schedule lists, added to that mark's own count from the plans (it has no rows of a
    schedule to join). A place the app read already is that one tag; a sheet the app could not prove keeps no number at all."""
    mine = [i for i, h in enumerate(recs) if h.get("record_type") == "set_health" and h.get("kind") == UNLISTED
            and str(h.get("track") or "filed") == str(doc.get("track") or "filed") and str(h.get("sheet")) == str(doc.get("sheet_number"))
            and str(h.get("subject")) == mark]                 # the reading may write the item once a tag: they all say one count
    at = mine[0] if mine else None
    if at is not None and not recs[at].get("proven"):
        return recs
    was = (recs[at]["proven"] if at is not None else {"count": 0, "size": None, "places": [], "basis": "named by a person"})
    new = [p for p in places if not any(one_tag(p, dict(q, mark=mark)) or _in(q["box"], p) for q in was.get("places") or [])]
    if not new:
        return recs
    by = sorted({str(p.get("answered_by_name") or "a person") for p in new} | set(was.get("named_by") or []))
    proven = dict(was, count=int(was["count"]) + len(new), named_by=by, named=int(was.get("named") or 0) + len(new),
                  places=list(was.get("places") or []) + [
                      {"x": p["x"], "y": p["y"], "box": p.get("box") or [p["x"] - 9, p["y"] - 9, p["x"] + 9, p["y"] + 9]} for p in new])
    if at is not None:
        return [dict(h, proven=proven) if i in mine else h for i, h in enumerate(recs)]
    return recs + [{"record_type": "set_health", "kind": UNLISTED, "sheet": doc.get("sheet_number"), "subject": mark,
                    "track": doc.get("track") or "filed", "family": (doc.get("marks") or {}).get(mark) or places[0].get("mark_family"), "project_id": doc.get("project_id"),
                    "detail": f"{mark} was named by a person on {doc.get('sheet_number')}; no door or window schedule lists it", "proven": proven}]


#: the basis of a count whose tags were read from a picture: a minimum by itself (plan_takeoff_export._is_minimum)
OCR_BASIS = "tag_symbol_ocr"
#: the health item of a mark the plans print and no schedule lists
UNLISTED = "plan_tag_not_in_schedule"
#: ... and of a count of tags or drawn doors no schedule row stands for (lib.plan_plan_tags)
PLAN_TAGS = "tags_counted_from_plans"


def _opening_row(r: Dict[str, Any]) -> bool:
    return r.get("record_type") == "glyph" and isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"


def _names_nothing(r: Dict[str, Any]) -> bool:
    """a door or window the pass found drawn (or a tag with nothing drawn beside it) that no mark could be given to"""
    return _opening_row(r) and not r.get("label") and str(r.get("glyph_status") or "").upper() in ("UNREAD", "CONTESTED")


def settle_unread(records: Sequence[Dict[str, Any]], docs: Sequence[Dict[str, Any]], groups: Sequence[Dict[str, Any]],
                  pages: Dict[Tuple[Any, int], Dict[str, Any]]) -> List[Dict[str, Any]]:
    """THE DRAWN DOOR A PERSON'S ANSWER NAMES IS NO LONGER ONE WITHOUT A TAG. A tag with no symbol beside it is settled by the
    answer given at that very place; an untagged symbol by the nearest place a person said is a tag, within the reach a
    read tag has to its own, one symbol for one answer. Its rows are taken out with the numbers that count them."""
    from lib import plan_openings as op
    from lib import plan_search as S
    recs = list(records)
    if not any(_names_nothing(r) for r in recs):
        return recs
    reach = {(str(h.get("track") or "filed"), str(h.get("sheet"))): h.get("reach") or {} for h in recs
             if h.get("record_type") == "set_health" and h.get("kind") == HEALTH}
    drop: set = set()
    for d in list(docs) + list(groups):
        if not current(d, psq.page_of(pages, d)):
            continue
        key = (str(d.get("track") or "filed"), str(d.get("sheet_number")))
        here = [r for r in recs if _names_nothing(r) and str(r.get("sheet_number")) == key[1]
                and str(r["payload"].get("track") or "filed") == key[0]]
        for p in d.get("places") or d.get("spots") or []:
            if p.get("answer") not in (psq.YES, psq.NO) or not here:
                continue
            for r in here:
                at = r["payload"].get("label_at")
                if at and abs(at[0] - p["x"]) < SAME_PLACE_PT and abs(at[1] - p["y"]) < SAME_PLACE_PT:
                    drop.add(id(r))
            if p["answer"] != psq.YES:
                continue
            fam = family_named(d, p) or d.get("family")
            near = sorted((op._dist_to_box(p["x"], p["y"], r["payload"]["symbol_bbox"]), tuple(r["payload"]["symbol_bbox"]))
                          for r in here if id(r) not in drop and r["payload"].get("symbol_bbox") and not r["payload"].get("label_at")
                          and r["payload"].get("family") == fam)
            if near and near[0][0] <= max(24.0, float(reach.get(key, {}).get(fam) or 0)):
                drop |= {id(r) for r in here if tuple(r["payload"].get("symbol_bbox") or ()) == near[0][1]}
    if not drop:
        return recs
    less: Dict[Any, int] = {}
    for r in recs:
        if id(r) in drop:
            k = (str(r["payload"].get("track") or "filed"), r["payload"].get("family"))
            less[(*k, str(r.get("page_id")))] = less.get((*k, str(r.get("page_id"))), 0) + 1
            less[k] = less.get(k, 0) + 1
    out = []
    for r in recs:
        if id(r) in drop:
            continue
        if _opening_row(r) and r["payload"].get("mech_count") is not None:
            n = less.get((str(r["payload"].get("track") or "filed"), r["payload"].get("family"), str(r.get("page_id"))))
            if n:
                r = dict(r, payload=dict(r["payload"], mech_count=int(r["payload"]["mech_count"]) - n))
        elif r.get("record_type") == S.GLYPH_CENSUS and r.get("kind") == "family" and r.get("scope") == S.OPENING:
            n = less.get((str(r.get("track") or "filed"), r.get("family")))
            if n:
                r = dict(r, count=int(r.get("count") or 0) - n)
        out.append(r)
    return out


# ── A DOUBTFUL PLACE IS OPEN: the count is "at least N" wherever it is said ──
OPEN_WHY = "places on the drawings that may be this tag are waiting for an answer"


def _unasked(here: bool, any_: bool) -> Dict[str, bool]:
    return {"unasked": here, "unasked_any": any_} if here or any_ else {}


def mark_open(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`_opened`, and then what a second drawing settles: a count that is "at least" only because the plans alone say it is exact when a
    schedule says the same number (lib.plan_schedule_exact) or the elevations show the same ones (lib.plan_elevation_marks). One that no
    second drawing gives stands on the plans where every sheet, tag and title it needs is proven (lib.plan_counted_on_plans)."""
    from lib import plan_counted_on_plans as pcp
    from lib import plan_elevation_marks as pem
    from lib import plan_schedule_exact as pse
    how = dict(check=HEALTH, refused=psq.KIND, unlisted=UNLISTED)
    return pcp.settle(pem.settle(pse.settle(_opened(records), **how), **how), **how)


def how_sure(rows: Sequence[Dict[str, Any]], health: Sequence[Dict[str, Any]]) -> Tuple[set, set]:
    """({(set, mark)} whose number over the whole set is a minimum, {(set, mark)} whose number stands on the plans alone), for every text
    that counts the located symbols itself: it says of a number what the takeoff says of it."""
    from lib import plan_counted_on_plans as pcp
    least, plans = set(), set()
    for r in mark_open([dict(h, record_type="set_health") for h in health] + [dict(r, record_type=r.get("record_type") or "glyph") for r in rows]):
        p = r.get("payload")
        if r.get("record_type") == "set_health" or not isinstance(p, dict) or not r.get("label"):
            continue
        key = (str(p.get("track") or "filed"), str(r["label"]))
        if p.get("open_any"):
            least.add(key)
        elif p.get(pcp.PLANS_ANY):
            plans.add(key)
    return least, plans - least


def _opened(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """THE ONE PLACE A ROW IS TOLD ITS COUNT IS NOT CONFIRMED (called after every answer is applied). A tag printed more
    often than it was read (`tag_count_refused`) or a sheet with an unanswered tag outline: the tag's rows on that sheet
    say `open`, and every row of that tag in that drawing set says `open_any` (a building total holds that sheet). No row
    is removed: what was read is counted, as at least that many.

    EXACT NEEDS A SECOND DRAWING OR A PERSON (ruling 2026-12-31). A plan whose every tag was read is one drawing agreeing with itself,
    however it was read: a row nothing else holds open says `alone` (`alone_any`), only the plans give its number. A schedule or the
    elevations that give the same number settle it (mark_open); so does a person who looked at that count (`looked`)."""
    sheets, tags, sets, everywhere = set(), set(), set(), set()
    whole = set()                         # (set, sheet) where a tag prints a mark no schedule lists
    asked: set = set()                    # what holds a count open besides the tags the app could not look for: ("on", ...) or ("in", ...)
    for h in records:
        if h.get("record_type") != "set_health":
            continue
        track, sheet = str(h.get("track") or "filed"), str(h.get("sheet"))
        if h.get("kind") == HEALTH and h.get("unlooked", bool(h.get("unlearned"))):
            # a tag shape that could not be learned: those marks are open until a person says every one has a circle
            unknown = set(h.get("unlearned") or [])
            marks = [m for m, f in (h.get("marks") or {}).items() if f in unknown]
            if marks:
                sheets.update((track, sheet, str(m)) for m in marks)
                tags.update((track, str(m)) for m in marks)
            else:
                sets.add((track, sheet))
                everywhere.add(track)
        if h.get("kind") == HEALTH:
            whole |= {(track, sheet)} if h.get("named_at") else set()
        if h.get("kind") == psq.KIND:
            sheets.add((track, sheet, str(h.get("subject"))))
            tags.add((track, str(h.get("subject"))))
            asked |= {("on", track, sheet, str(h.get("subject"))), ("in", track, str(h.get("subject")))}
        elif h.get("kind") == HEALTH and h.get("open", len(h.get("places") or [])):
            sets.add((track, sheet))
            everywhere.add(track)
            asked |= {("on", track, sheet, None), ("in", track, None)}
    # WHAT NO ANSWER SETTLES (the sheet's `doubts`): the mark is "at least" on its sheet and in its set's total, with its own reason
    doubt: Dict[Any, List[str]] = {}
    for h in records:
        if h.get("record_type") == "set_health" and h.get("kind") == HEALTH:
            for d in h.get("doubts") or []:
                t_ = str(h.get("track") or "filed")
                for k in ((t_, str(h.get("sheet")), str(d["mark"])), (t_, str(d["mark"]))):
                    if d["why"] not in doubt.setdefault(k, []):
                        doubt[k].append(d["why"])
    # A DOOR DRAWN WITH NO TAG THE APP CAN READ takes nothing from the ones that were read: the family's counts are "at least",
    # on its sheet and in its set's total, and say why
    blank: Dict[Any, set] = {}
    for r in records:
        if _names_nothing(r):
            px = r["payload"]
            what = tuple(px.get("symbol_bbox") or px.get("label_at") or (id(r),))
            track, fam = str(px.get("track") or "filed"), px.get("family")
            blank.setdefault((track, fam, str(r.get("sheet_number"))), set()).add(what)
            blank.setdefault((track, fam), set()).add((str(r.get("sheet_number")), what))
    with_others = {(str(h.get("track") or "filed"), str(h.get("subject"))) for h in records
                   if h.get("record_type") == "set_health" and h.get("kind") == UNLISTED and h.get("also_in")}
    # (counted by a person's yes, or to be: `held`, lib.plan_mark_questions)
    said_yes = {(str(h.get("track") or "filed"), str(h.get("subject"))) for h in records if h.get("record_type") == "set_health"
                and h.get("kind") == UNLISTED and h.get("found_by_shape") and (h.get("proven") or h.get("held"))}
    # the counts no person looked at: (set, mark), of the schedule's marks and of the marks no schedule lists
    unseen = {(str(r["payload"].get("track") or "filed"), str(r.get("label"))) for r in records if _opening_row(r) and r.get("label") and not r["payload"].get("looked")}
    unseen |= {(str(h.get("track") or "filed"), str(h.get("subject"))) for h in records if h.get("record_type") == "set_health"
               and h.get("kind") == UNLISTED and (h.get("proven") or h.get("held")) and not h.get("looked")}

    def alone(track, sheet, mark, here, any_, looked):
        """(this sheet's, the whole set's) number is only the plans', where nothing else holds it open; {} when neither is"""
        one = not here and (not looked or (track, sheet) in whole or (track, mark) in said_yes)
        all_ = not any_ and ((track, mark) in unseen or (track, mark) in said_yes or any(t == track for t, _s in whole))
        return {"alone": one, "alone_any": all_} if one or all_ else {}

    # nobody is asked about a sheet that draws several floors ("A-101 [level 1]"): its places are not "waiting for an answer"
    raised = [(t, m, s) for t, s, m in sheets] + [(t, None, s) for t, s in sets]

    def unasked(track, mark, sheet=None):
        on = [s for t, m, s in raised if t == track and m in (None, mark) and sheet in (None, s)]
        return bool(on) and all(" [level " in s for s in on)

    def drawn_on(track, fam):
        return sorted({s for s, _w in blank.get((track, fam), ())})
    out = []
    for r in records:
        if r.get("record_type") == "set_health" and r.get("kind") == UNLISTED and (r.get("proven") or r.get("held")):
            # A MARK NO SCHEDULE LISTS is counted from the same drawings, so the same doubts keep it "at least"
            track, sheet = str(r.get("track") or "filed"), str(r.get("sheet"))
            alike = [f for f in {k[1] for k in blank if k[0] == track} if psq.noun(f) == psq.noun(r.get("family"))]
            n = len({w for f in alike for w in blank.get((track, f, sheet), ())})
            n_any = len({w for f in alike for w in blank.get((track, f), ())})
            here, any_ = (track, sheet) in sets or bool(r.get("also_in")), track in everywhere or (track, str(r.get("subject"))) in with_others
            d, d_any = doubt.get((track, sheet, str(r.get("subject"))), []), doubt.get((track, str(r.get("subject"))), [])
            only = alone(track, sheet, str(r.get("subject")), here or n > 0 or bool(d), any_ or n_any > 0 or bool(d_any), bool(r.get("looked")))
            out.append(dict(r, open=here or n > 0 or bool(d) or bool(only.get("alone")), open_any=any_ or n_any > 0 or bool(d_any) or bool(only.get("alone_any")),
                            waiting=here, waiting_any=any_, **only,
                            untagged=n, untagged_any=n_any, untagged_on=sorted({s for f in alike for s in drawn_on(track, f)}),
                            **({"doubt": d, "doubt_any": d_any} if d_any else {}),
                            **_unasked(unasked(track, str(r.get("subject")), sheet), unasked(track, str(r.get("subject"))))) if here or any_ or n_any or d_any or only else r)
            continue
        if r.get("record_type") == "set_health" and r.get("kind") == PLAN_TAGS and r.get("counted") and not r.get("looked") and not r.get("person_confirmed"):
            out.append(dict(r, open=True, alone=True))
            continue
        if not _opening_row(r) or _names_nothing(r):
            out.append(r)
            continue
        px = r["payload"]
        track = str(px.get("track") or "filed")
        key = (track, str(r.get("sheet_number")))
        here = key in sets or (*key, str(r.get("label"))) in sheets
        any_ = track in everywhere or (track, str(r.get("label"))) in tags
        n, n_any = len(blank.get((track, px.get("family"), key[1]), ())), len(blank.get((track, px.get("family")), ()))
        more = dict(untagged=n, untagged_any=n_any, waiting=here, waiting_any=any_,
                    untagged_on=drawn_on(track, px.get("family"))) if n_any else {}
        d, d_any = doubt.get((*key, str(r.get("label"))), []), doubt.get((track, str(r.get("label"))), [])
        not_asked = _unasked(unasked(track, str(r.get("label")), key[1]), unasked(track, str(r.get("label"))))
        if d_any or not_asked:
            more = dict(more, **not_asked, waiting=here, waiting_any=any_, doubt=d, doubt_any=d_any)
        # NOTHING WAITS FOR AN ANSWER: only the app could not look for tags it missed (their outline was not learned), and it says that
        mine = str(r.get("label"))
        blind = here and not asked & {("on", *key, None), ("on", *key, mine)}
        blind_any = any_ and not asked & {("in", track, None), ("in", track, mine)}
        if blind or blind_any:
            more = dict(more, unlooked=blind, unlooked_any=blind_any)
        only = alone(track, key[1], mine, here or n > 0 or bool(d), any_ or n_any > 0 or bool(d_any), bool(px.get("looked")))
        out.append(dict(r, payload=dict(px, open=here or n > 0 or bool(d) or bool(only.get("alone")),
                                        open_any=any_ or n_any > 0 or bool(d_any) or bool(only.get("alone_any")), **more, **only))
                   if here or any_ or n_any or d_any or only else r)
    return out
