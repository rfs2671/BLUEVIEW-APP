"""IS EVERY ONE OF THEM RINGED? A PERSON SETTLES A COUNT TWO SOURCES DISAGREE ON.

The takeoff gives no number for a mark when the plans show one number and the schedule another ("we found 132 PTAC-7, the
schedule says 134"), or when nothing in the set backs the tags of a plumbing plan. What a person can settle by looking is
how many the PLAN shows. So each plan is one picture with a numbered ring round every one the app counted, and one question:
"Does every PTAC-7 on this plan have a ring?"

  yes        the rings are the number on that plan, as "confirmed by a person from the drawing"
  no         the person taps what is wrong: a place with no ring gets one, a ring round something else is taken off. The same
             plan is then asked about once more with the rings as they are now, and only a yes on THAT picture gives a number
             (a No with no place shown is kept: no number, and the takeoff says a person said so)
  not_sure   no number; it is asked again

WHAT AN ANSWER REACHES. Its own plan only: the file's content, the page, the mark and the exact places that had a ring. The
same page in two drawing sets is one look; another page is another question. When the drawing or the app's places change, the
old answer is not used and the plan is asked about again (`stale`); so it is when the plan is read as being for other floors.

EACH FLOOR ONCE. A mark's number is a sum over floors. A floor that stands on two sheets (a duct plan and a piping plan) is
asked about on one of them when both show the same ones, and the question says so; when they differ, or one is a part of the
floor, or the floor of a sheet is not known, nothing of theirs is asked or added, and the takeoff says why.

THE DISAGREEMENT NEVER GOES AWAY. A person's number stands beside what the schedule, the riser diagram or the architect's
plans say, and that they differ is listed under "Counted, but check" for the engineer.

NOT ASKED WHEN THE PLANS PROVE IT. Where the file prints the tag at every counted place, the picture reads the same, and
nothing else on those sheets could be taken for one (lib.plan_text_marks.prove), and each floor has one plan with a proven
title, the plans' number is given floor by floor, and only the schedule's other number is listed for the engineer.

AT MOST MAX_ASKED PLANS A SET. First the marks whose own tags the app has a reason to doubt (as many kitchens as sinks are not
tagged), then those the schedule gives another number for, then those nothing confirms; in each the most pieces first, and a mark is asked about only if all its plans fit (so
that the building's number can come out of it), unless it alone needs more than MAX_ASKED: then its fullest plans. Which are
asked does not depend on the answers. What is not asked says so on the takeoff.

Pure: no database, no network. render() and tapped() draw on or measure a page they are handed.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_dates import day_words

COLLECTION = "plan_count_answers"
KIND = "count_ringed"
PREFIX = "cnt_"
YES, NO, NOT_SURE = "yes", "no", "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
BUTTONS = {YES: "Yes, every one has a ring", NO: "No, let me show you", NOT_SURE: "Not sure"}
#: how many plans of one drawing set are asked about
MAX_ASKED = 6
MAX_TAPS = 24
#: a ring round a counted place (drawing points); smaller where two stand closer than that
RING_PT, RING_MIN_PT = 30.0, 9.0
#: a finger's reach round a ring's middle, as a share of the picture's width: 18 px on a phone at the largest size of the tap picture
REACH = 0.005

EQUIPMENT, PLUMBING = "equipment", "plumbing"

Box = Sequence[float]


def _sha(v: Any, n: int = 16) -> str:
    return hashlib.sha1(repr(v).encode("utf-8")).hexdigest()[:n]


def is_count_id(question_id: Any) -> bool:
    return str(question_id).startswith(PREFIX)


def answer_doc_id(project_id: Any, question_id: Any) -> str:
    return "cntq:" + _sha(f"{project_id}|{question_id}", 24)


# ── what is in doubt ───────────────────────────────────────────────────────

def _boxes(bs: Iterable[Box]) -> List[List[float]]:
    return sorted(([round(float(v), 1) for v in b] for b in bs), key=lambda b: (b[1], b[0]))


def _title_floors(title: Any) -> List[str]:
    from lib.plan_plumbing_fixtures import level_name, title_levels
    try:
        return [level_name(str(lv)) for lv in title_levels(str(title or "")) or ()]
    except Exception:
        return []


def _proven(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]], held: Any) -> bool:
    """The plans' own number stands without a person: every counted place is printed as text (plan_text_marks.prove), each
    sheet is a whole floor (or the floors its title names) and no floor is on two sheets. `held`: something else keeps these
    numbers back."""
    if not rows or held or not all((r.get("payload") or {}).get("tag_printed") is True for r in rows):
        return False
    from lib.plan_tag_words import floor_title
    if any(p.get("mixed") or p.get("lost") or not p.get("sure") or not floor_title(p.get("sheet_title")) for p in pages):
        return False
    lv = [x for p in pages for x in p["levels"]]
    return not any(_same_level(a, b) for i, a in enumerate(lv) for b in lv[:i])


# ── each floor once ────────────────────────────────────────────────────────

#: the same thing on two plans of one floor stands this near, once the plans are laid over each other (drawing points)
SAME_PLACE = 36.0


def _floors(p: Dict[str, Any]) -> Optional[frozenset]:
    """the floors a sheet's count is for, or None when they are not proven"""
    from lib.plan_sheet_roles import title_levels
    from lib.plan_takeoff_plain import floor_key
    if p.get("sure") is False or p.get("mixed"):
        return None
    out = set()
    for lv in p["levels"]:
        got = title_levels(str(lv)) or [k for k in [floor_key(str(lv))] if k != "Other"]
        if len(got) != 1:
            return None
        out.add(str(got[0]))
    return frozenset(out) or None


def _same_ones(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Two plans of one floor show the same things: both are whole floors by their titles, and each place of one is a place of
    the other, where they stand or (three or more) with one plan moved as a whole. An equal number alone is no proof: the two
    halves of a floor may have as many each."""
    from lib.plan_tag_words import floor_title
    if len(a["boxes"]) != len(b["boxes"]) or not all(floor_title(p.get("sheet_title")) for p in (a, b)):
        return False
    pa, pb = [_centre(x) for x in a["boxes"]], [_centre(x) for x in b["boxes"]]
    mid = lambda ps: (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))  # noqa: E731
    moves = [(0.0, 0.0)] + ([tuple(u - v for u, v in zip(mid(pb), mid(pa)))] if len(pa) >= 3 else [])
    for dx, dy in moves:
        left = list(pb)
        for x, y in pa:
            near = min(left, key=lambda q: math.dist(q, (x + dx, y + dy)))
            if math.dist(near, (x + dx, y + dy)) > SAME_PLACE:
                break
            left.remove(near)
        else:
            return True
    return False


def _sheet(p: Dict[str, Any]) -> str:
    return str(p.get("sheet_number") or f"page {p.get('page_number')}")


def _each_floor_once(pages: List[Dict[str, Any]]) -> None:
    """A count is a sum over floors, each floor once. Every page gets the floors it is counted for (`levels`), and one of
      once      its floors are counted on the sheets named here, which show the same ones
      not_added why its number is not added to the others and not asked about: its floor is not known, or two sheets of one
                floor differ"""
    if len(pages) < 2:
        return
    from lib.plan_takeoff_plain import floors_phrase
    on = {id(p): _floors(p) for p in pages}
    for p in pages:
        if on[id(p)] is None:
            p["not_added"] = (f"Not asked: the app cannot tell which floor sheet {_sheet(p)} shows, so it may be a floor that another sheet shows too. "
                              "Count it by hand")
    known = [p for p in pages if on[id(p)]]
    groups: List[List[Dict[str, Any]]] = []
    for p in known:                                      # sheets that share a floor, also through a third one
        touch = [g for g in groups if any(on[id(p)] & on[id(q)] for q in g)]
        groups = [g for g in groups if not any(g is t for t in touch)] + [[q for g in touch for q in g] + [p]]
    for g in groups:
        if len(g) < 2:
            continue
        if any(on[id(a)] & on[id(b)] and not _same_ones(a, b) for i, a in enumerate(g) for b in g[:i]):
            shared = {f for i, a in enumerate(g) for b in g[:i] for f in on[id(a)] & on[id(b)]}
            why = (f"Not asked: the app has {floors_phrase([f if f.isdigit() else f.capitalize() for f in shared])} on sheets {_and(sorted(map(_sheet, g)))}, and it "
                   "cannot tell that they show the same ones, so their numbers are not added. Count that floor by hand")
            for p in g:
                p["not_added"] = why
            continue
        taken: Dict[str, Dict[str, Any]] = {}
        for p in sorted(g, key=lambda p: (-len(on[id(p)]), str(p.get("sheet_number")), p.get("page_number") or 0)):
            mine = on[id(p)] - set(taken)
            for q in g:
                if q is not p and on[id(q)] & on[id(p)]:
                    p.setdefault("also", []).append(_sheet(q))
            if not mine:
                p["once"] = _and(sorted({_sheet(taken[f]) for f in on[id(p)]}))
                continue
            p["levels"] = [lv for lv in p["levels"] if _floors({"levels": [lv]}) & mine]
            taken.update({f: p for f in mine})


def equipment_items(records: Sequence[Dict[str, Any]], sources: Dict[str, dict]) -> List[Dict[str, Any]]:
    """The equipment marks whose number on the plans is not the schedule's, with every counted place."""
    from lib import plan_search as S
    from lib import plan_takeoff_export as X
    gb = S.glyph_books(records)
    if gb.totals is None:
        return []
    per_set = len(gb.tracks) > 1
    books = list(gb.tracks.items()) if per_set else [(None, gb.totals)]
    out: List[Dict[str, Any]] = []
    for track, book in books:
        for name, fam in sorted(book.families.items()):
            if fam.why or fam.plan_only is not None or S._building_refused(book):
                continue
            for tag in fam.tags:
                rows = S._resolved(fam, [tag])
                n = S._resolved_n(fam, [tag])
                state, q = S._qty_check(fam, [tag], n)
                if not n or state != "disagrees":
                    continue
                label = gb.labels.get(track) or S._FILED_LABEL if per_set else \
                    "; ".join(sorted({X._row_set(r, sources) for r in rows}))
                pages: Dict[tuple, Dict[str, Any]] = {}
                for r in rows:
                    p = pages.setdefault((str(r.get("file_id")), int(r.get("page_number") or 0)), {
                        **{k: r.get(k) for k in ("file_id", "file_hash", "file_name", "page_number", "page_id", "sheet_number", "sheet_title")},
                        "boxes": [], "levels": []})
                    if r.get("bbox"):
                        p["boxes"].append(r["bbox"])
                    else:
                        p["lost"] = True                 # a counted place nobody can be shown
                    if not S.typical_levels(r) and len(_title_floors(r.get("sheet_title"))) > 1:
                        p["mixed"] = True                # several floors' plans on one sheet: which floor a new ring is on is not known
                    if not p["levels"]:
                        k = S._row_floor(r)
                        many = S.typical_levels(r)
                        p["sure"], p["typical"] = bool(many or k or len(_title_floors(r.get("sheet_title"))) == 1), list(many or ())
                        p["levels"] = [X._floor_word(lv) for lv in many] or (
                            [str(book.titles.get(k) or k)] if k else _title_floors(r.get("sheet_title"))[:1] or [str(r.get("sheet_title") or r.get("sheet_number"))])
                out.append({"source": EQUIPMENT, "track": str(track or "filed"), "set_label": label, "trade": X._trade(fam),
                            "item": name, "mark": str(tag), "noun": str(tag), "found": n, "says": q,
                            "base": f"we found {n} on the plans but the schedule says {q}, so no number is given",
                            "against": f"the schedule says {q}", "pages": list(pages.values()), "scope": "building",
                            "proven": _proven(rows, list(pages.values()),
                                              book.invariant or sum(str(r.get("label")) == str(tag) for r in fam.rows) != len(rows))})
    return out


def plumbing_items(rows: Sequence[Dict[str, Any]], sources: Dict[str, dict]) -> List[Dict[str, Any]]:
    """The plumbing marks nothing in the set confirms (lib.plan_plumbing_fixtures: `evidence.ask`, the tags' places)."""
    from lib import plan_search as S
    from lib.plan_plumbing_fixtures import TRADE, level_name
    out: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        ev = r.get("evidence") if isinstance(r.get("evidence"), dict) else {}
        if r.get("status") != "refused" or not isinstance(ev.get("ask"), list):
            continue                                      # (a reading from before the places were kept has no "ask")
        t = r.get("track")
        place = next((p for p in r.get("places") or [] if isinstance(p, dict)), {})
        label = (sources.get(str(place.get("file_id") or "")) or {}).get("set_name") or r.get("track_label") or (
            S._FILED_LABEL if t in (None, S._FILED) else f"the {t} set")           # as _plumbing_lines names it
        said = str(r.get("item") or "")
        it = out.setdefault((str(t or "filed"), str(r["mark"])), {
            "source": PLUMBING, "track": str(t or "filed"), "set_label": label, "trade": TRADE, "item": said, "mark": str(r["mark"]),
            "noun": re.sub(r"\s*\(.*\)$", "", said).lower() or str(r["mark"]), "found": 0, "says": None, "base": "", "against": "",
            "pages": [], "scope": str(r.get("scope") or "building"), "whys": []})
        it["whys"].append(str(r.get("refused") or ""))
        if not ev["ask"]:
            it["mixed"] = True
        if ev.get("against"):
            it["against"] = "; ".join(x for x in (it["against"], str(ev["against"])) if x)
        for a in ev["ask"]:
            names = [level_name(str(lv)) for lv in a["levels"]]
            p = next((p for p in it["pages"] if (p["file_id"], p["page_number"]) == (a.get("file_id"), a.get("page_number"))), None)
            if p is None:
                it["pages"].append({**{k: a.get(k) for k in ("file_id", "file_hash", "file_name", "page_number", "page_id",
                                                             "sheet_number", "sheet_title")},
                                    "boxes": list(a["boxes"]), "levels": names})
            else:
                p["levels"] += [n for n in names if n not in p["levels"]]
    for it in out.values():
        it["found"] = sum(len(p["boxes"]) * len(p["levels"]) for p in it["pages"])
    return list(out.values())


def drop_gone(items: Sequence[Dict[str, Any]], live: Iterable[Tuple[Any, Any, Any]]) -> None:
    """A page that is not one of the job's current drawings any more is asked about by nobody, and no answer to it is used."""
    now = {(str(f), int(n or 0), str(h)) for f, n, h in live}
    for it in items:
        for p in it["pages"]:
            if (str(p.get("file_id")), int(p.get("page_number") or 0), str(p.get("file_hash"))) not in now:
                p["gone"] = True


def is_proven(it: Dict[str, Any]) -> bool:
    return bool(it.get("proven")) and bool(it["pages"]) and not any(p.get("gone") for p in it["pages"])


def _doubt(it: Dict[str, Any]) -> int:
    """0: something in the set says the plans' own tags are not all there; 1: the schedule gives another number; 2: nothing
    confirms the tags"""
    return 0 if it["source"] == PLUMBING and it["against"] else 1 if it["source"] == EQUIPMENT else 2


def questions(items: Sequence[Dict[str, Any]], project_id: Any = "") -> Dict[str, Any]:
    """{"units": [the plans asked about], "items": the marks, each page with its `unit` id or `why_not`}. A page two sets share
    (one file, one page, the same places) is one unit, for both."""
    items = [dict(it, pages=[dict(p) for p in it["pages"]]) for it in items]
    units: Dict[str, Dict[str, Any]] = {}
    per: Dict[str, List[Dict[str, Any]]] = {}
    for it in items:
        per.setdefault(it["track"], []).append(it)
    for track in sorted(per):
        left = MAX_ASKED
        weigh = lambda p: len(p["boxes"]) * max(1, len(p["levels"]))  # noqa: E731
        for it in sorted(per[track], key=lambda i: (_doubt(i), -i["found"], i["mark"], i["item"])):
            pages = sorted(it["pages"], key=lambda p: (str(p.get("sheet_number")), p.get("page_number") or 0))
            it["pages"] = pages
            if is_proven(it):
                continue
            if it.get("mixed") or any(p.get("mixed") for p in pages):
                it["why_not"] = "Not asked: one sheet shows several plans, or one floor is drawn more than once. Count it by hand"
                continue
            if any(p.get("gone") for p in pages):
                it["why_not"] = "Not asked: the app looks at the newest drawings first. Read the drawings again"
                continue
            if any(p.get("lost") or not p["boxes"] or not p.get("file_id") or not p.get("file_hash") for p in pages) or not pages:
                it["why_not"] = "Not asked: the app has no picture of every place"
                continue
            _each_floor_once(pages)
            whys = [p["not_added"] for p in pages if p.get("not_added")]
            it["why_not"] = ". ".join(dict.fromkeys(whys)) or None
            again = [p for p in pages if p.get("once")]
            pages = [p for p in pages if not p.get("once") and not p.get("not_added")]
            if again:
                there = _and([f"{_sheet(p)} shows the same ones as {p['once']}" for p in again])
                it["base"] = f"we found {it['found']} on the plans, but {there}" + (f", and {it['against']}" if it["against"] else "") + ", so no number is given"
                it["found"] = sum(weigh(p) for p in pages)
            if len(pages) <= left:
                pick = pages
            elif len(pages) > MAX_ASKED and left == MAX_ASKED:
                pick = sorted(pages, key=lambda p: -weigh(p))[:left]
            else:
                pick = []
            left -= len(pick)
            for p in pages:
                if not any(p is x for x in pick):
                    cap = f"Not asked: the app asks about {MAX_ASKED} plans at most. Count it by hand"
                    it["why_not"] = ". ".join(dict.fromkeys(whys + [cap]))
                    continue
                at = _boxes(p["boxes"])
                uid = PREFIX + _sha([str(project_id), it["mark"], str(p["file_hash"]), int(p["page_number"] or 0)], 20)
                u = units.get(uid)
                if u is not None and (u["boxes"], u["levels"]) != (at, list(p["levels"])):      # the same page, counted another way in another set: its own look
                    uid = PREFIX + _sha([str(project_id), track, it["mark"], str(p["file_hash"]), int(p["page_number"] or 0)], 20)
                    u = units.get(uid)
                if u is None:
                    u = units[uid] = {"id": uid, "mark": it["mark"], "noun": it["noun"], "source": it["source"], "boxes": at, "tracks": [],
                                      "against": it["against"], "levels": list(p["levels"]), "settles": weigh(p), "also": list(p.get("also") or ()),
                                      **{k: p.get(k) for k in ("file_id", "file_hash", "page_number", "page_id", "sheet_number", "sheet_title")}}
                    u["base_hash"] = _sha([str(p["file_hash"]), int(p["page_number"] or 0), it["mark"], [[round(v) for v in b] for b in at],
                                            sorted(_floors(p) or map(str, p["levels"]))])        # (read as more floors later: asked again)
                u["tracks"].append(track)
                p["unit"] = uid
    return {"units": list(units.values()), "items": items}


def _centre(b: Box) -> Tuple[float, float]:
    return (float(b[0]) + float(b[2])) / 2, (float(b[1]) + float(b[3])) / 2


# ── what a person said ─────────────────────────────────────────────────────

def _doc(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    return (answers or {}).get(u["id"])


def edits(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Tuple[List[List[float]], List[int]]:
    """(the places a person added, the numbers of the rings a person took off), of an answer to THIS picture's places"""
    a = _doc(u, answers)
    if not a or a.get("base_hash") != u["base_hash"]:
        return [], []
    return ([[float(v) for v in p] for p in a.get("added") or []],
            [int(i) for i in a.get("removed") or [] if 0 <= int(i) < len(u["boxes"])])


def geometry_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    """the rings the picture shows"""
    return _sha([u["base_hash"], *edits(u, answers)])


def state(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], bool]:
    """(the answer that holds, stale). A No that showed places is no answer yet: the rings changed, and the plan is open."""
    a = _doc(u, answers)
    if not a:
        return None, False
    if a.get("base_hash") != u["base_hash"]:
        return None, True
    if a.get("answer") == NO and a.get("showed"):
        return None, False
    return (a.get("answer") if a.get("answer") in ANSWERS else None), False


def ring_count(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    added, removed = edits(u, answers)
    return len(u["boxes"]) - len(set(removed)) + len(added)


def rev_of(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> int:
    a = _doc(u, answers)
    return int(a.get("rev") or 1) if a else 0


def evidence_hash(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> str:
    return _sha([u["id"], geometry_hash(u, answers), rev_of(u, answers)])


def rings(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """[{x, y, r, n, by, i}] every ring of the picture: `by` "app" | "person" | "off" (taken off by a person, no number)."""
    added, removed = edits(u, answers)
    out = [{"x": _centre(b)[0], "y": _centre(b)[1], "by": "off" if i in removed else "app", "i": i} for i, b in enumerate(u["boxes"])]
    out += [{"x": x, "y": y, "by": "person", "i": i} for i, (x, y) in enumerate(added)]
    n = 0
    for a in out:
        near = min((math.dist((a["x"], a["y"]), (b["x"], b["y"])) for b in out if b is not a), default=RING_PT * 4)
        a["r"] = max(RING_MIN_PT, min(RING_PT, near * 0.48))
        if a["by"] != "off":
            n += 1
            a["n"] = n
    return out


def ring_share(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], width_pt: float) -> float:
    """the smallest ring's width as a share of the picture's: the tap picture opens so large that a finger hits it"""
    return round(min((2 * r["r"] for r in rings(u, answers)), default=2 * RING_PT) / max(1.0, width_pt), 5)


def tapped(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], points: Sequence[Sequence[float]],
           reach: float = 0.0) -> Tuple[List[List[float]], List[int]]:
    """(added, removed) after a person tapped these places (drawing points): on a ring (or within `reach` of its middle) takes it off, or puts one that was taken
    off back; anywhere else puts one on."""
    added, removed = edits(u, answers)
    for x, y in points:
        now = rings(u, {u["id"]: {"base_hash": u["base_hash"], "added": added, "removed": removed}})
        hit = min((r for r in now if math.dist((r["x"], r["y"]), (x, y)) <= max(r["r"] * 1.1, reach)), key=lambda r: math.dist((r["x"], r["y"]), (x, y)), default=None)
        if hit is None:
            added = added + [[round(float(x), 1), round(float(y), 1)]]
        elif hit["by"] == "person":
            added = [p for i, p in enumerate(added) if i != hit["i"]]
        elif hit["by"] == "off":
            removed = [i for i in removed if i != hit["i"]]
        else:
            removed = sorted(removed + [hit["i"]])
    return added, removed


def make_answer(project_id: Any, company_id: Any, u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], answer: str, *,
                points: Sequence[Sequence[float]] = (), reach: float = 0.0, user_id: str, name: str, role: str, now: Any) -> Dict[str, Any]:
    added, removed = tapped(u, answers, points, reach) if answer == NO and points else edits(u, answers)
    return {"project_id": str(project_id), "company_id": company_id, "question_id": u["id"], "answer": answer, "mark": u["mark"],
            "showed": bool(answer == NO and points), "geometry_hash": geometry_hash(u, answers), "base_hash": u["base_hash"],
            "added": added, "removed": removed,
            "file_hash": u["file_hash"], "page_number": u["page_number"], "sheet_number": u.get("sheet_number"), "tracks": u["tracks"],
            "answered_by": user_id, "answered_by_name": name, "answered_by_role": role, "answered_at": now}


def _who(a: Dict[str, Any]) -> str:
    from lib.plan_spot_questions import role_name
    clean = lambda s: re.sub(r"[;:]", " ", str(s or "")).strip()  # noqa: E731
    return f"{clean(a.get('answered_by_name')) or 'a team member'}, {clean(role_name(a.get('answered_by_role')))}, {day_words(a.get('answered_at'))}"


def provenance(a: Dict[str, Any]) -> str:
    return f"answered by {_who(a)}"


# ── the question on the screen ─────────────────────────────────────────────

def _and(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _things(noun: str, n: int) -> str:
    if n == 1 or noun[:1].isupper():
        return noun
    return noun if noun.endswith("s") else noun + "s"


def person_question(u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], number: int = 0, of: int = 0) -> Dict[str, Any]:
    a = _doc(u, answers) or {}
    ans, stale = state(u, answers)
    n = ring_count(u, answers)
    added, removed = edits(u, answers)
    noun, mark = u["noun"], u["mark"]
    drawn = "" if noun == mark else f" The drawing writes {mark} beside {'it' if n == 1 else 'them'}."
    changed = ", ".join(x for x in (f"{len(added)} put on" if added else "", f"{len(removed)} taken off" if removed else "") if x)
    many = len(u["levels"]) > 1
    return {"kind": KIND, "id": u["id"], "group_id": "counts", "spot_id": u["id"], "number": number, "of": of, "tap": True,
            "title": f"{_things(noun, 2)} on {u.get('sheet_number')}", "tag": mark, "sheet": str(u.get("sheet_number") or ""),
            "question": f"Does every {noun} on this plan have a ring{' now' if changed else ''}?",
            "where": f"{_and(u['levels'])} (sheet {u.get('sheet_number')})",
            "help": (("The drawings changed since this was answered, so it is asked again. " if stale else "")
                     + (f"The rings are as you left them ({changed}). " if changed and ans is None else "")
                     + f"There {'is 1 ring' if n == 1 else f'are {n} rings'}, each with a number.{drawn} Make the picture bigger and look "
                     f"over the whole plan. If one has no ring, or a ring is round something else, answer No and tap it."
                     + (f" The same floor is also on sheet{'s' if len(u['also']) > 1 else ''} {_and(u['also'])}: it is counted once, from this sheet." if u.get("also") else "")
                     + (f" This one plan is for {len(u['levels'])} floors, and each floor counts the same." if many else "")),
            "finishes": "A Yes makes this the number for this plan" + (f". It stays listed that {u['against']}." if u["against"] and u["source"] == EQUIPMENT
                                                                        else ", with your name on it."),
            "tap_title": "Tap what is wrong",
            "tap_help": f"Tap each {noun} that has no ring. Tap a ring that is round something else to take it off. Then look once more.",
            "rings": n, "buttons": dict(BUTTONS), "picture_hash": geometry_hash(u, answers), "geometry_hash": geometry_hash(u, answers),
            "rev": rev_of(u, answers), "evidence_hash": evidence_hash(u, answers), "answer": ans, "stale": stale,
            "answered_by": str(a.get("answered_by_name") or "") if ans else "", "provenance": provenance(a) if ans else ""}


# ── the picture ────────────────────────────────────────────────────────────

GREEN, BLUE, GREY = (22, 163, 74), (37, 99, 235), (120, 120, 120)


def render(page: Any, u: Dict[str, Any], answers: Dict[str, Dict[str, Any]], *, width_px: int = 3200) -> Tuple[bytes, int, int, Tuple[float, ...]]:
    """(png, width, height, the part of the sheet it shows): the whole plan, a numbered ring round each counted place - green
    the app's, blue a person's, a grey broken one with no number where a person took it off."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    from lib.plan_spot_questions import _font, floor_box
    clip = floor_box(page)
    img = page.render(clip, max(24, int(72 * width_px / (clip[2] - clip[0])))).convert("RGB")
    k = img.width / (clip[2] - clip[0])
    over = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    all_ = [dict(r, px=(r["x"] - clip[0]) * k, py=(r["y"] - clip[1]) * k, pr=r["r"] * k) for r in rings(u, answers)]
    for r in all_:
        if r["by"] != "off":
            od.ellipse((r["px"] - r["pr"], r["py"] - r["pr"], r["px"] + r["pr"], r["py"] + r["pr"]), fill=(GREEN if r["by"] == "app" else BLUE) + (45,))
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    d = ImageDraw.Draw(img)
    w = max(3, int(round(k * 2.2)))
    for r in all_:
        x, y, q = r["px"], r["py"], r["pr"]
        if r["by"] == "off":
            for s in range(0, 360, 40):
                d.arc((x - q, y - q, x + q, y + q), s, s + 20, fill=GREY, width=w)
            continue
        colour = GREEN if r["by"] == "app" else BLUE
        d.ellipse((x - q - w, y - q - w, x + q + w, y + q + w), outline=colour, width=w)
        size = max(14, int(min(q * 0.7, 15 * k)))
        font, text = _font(size), str(r["n"])
        tw = d.textlength(text, font=font)
        # the number stands on the ring's top right, clear of the tag inside it
        cx, cy = min(x + q * 0.8, img.width - tw - size * 0.5), max(size * 0.7, y - q * 0.8)
        d.rounded_rectangle((cx - size * 0.3, cy - size * 0.65, cx + tw + size * 0.3, cy + size * 0.65), radius=size * 0.4, fill=colour)
        d.text((cx, cy - size * 0.6), text, fill=(255, 255, 255), font=font)
    buf = BytesIO()
    img = img.quantize(64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    img.save(buf, "PNG")
    return buf.getvalue(), img.width, img.height, tuple(clip)


# ── what the takeoff says ──────────────────────────────────────────────────

#: how a number got here that the plans prove by themselves
PRINTED = "counted: the tag is printed at each place"
_OWN = re.compile(r"^\S+: the plans show \d+, but the schedule says |\bNot asked: the app |[Qq]uestions? about it (?:is|are) open|\b[Aa] person (?:counted|said)\b")


def is_own(reason: Any) -> bool:
    """a sentence this module wrote whole: shown as it is"""
    return bool(_OWN.search(str(reason or "")))


def _same_level(a: str, b: str) -> bool:
    from lib.plan_takeoff_plain import floor_key
    return a == b or floor_key(a) == floor_key(b)


def apply(takeoff: Any, model: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> Any:
    """The takeoff with every number a person confirmed put in, and with the true state of the others said."""
    from lib.plan_takeoff_export import BUILDING, FLOOR, Line, typical_check
    units = {u["id"]: u for u in model["units"]}
    lines, refused = list(takeoff.lines), list(takeoff.refused)
    for it in model["items"]:
        mine = lambda ln: (ln.trade, ln.item, ln.tag, ln.set_label) == (it["trade"], it["item"], it["mark"], it["set_label"])  # noqa: B023,E731
        old = [ln for ln in refused if mine(ln) and (ln.scope == BUILDING or it["scope"] == "floor")]
        if not old:
            continue                                      # another part of the takeoff said something else about it
        if is_proven(it):
            new = [Line(it["trade"], it["item"], it["mark"], FLOOR, lv, float(len(p["boxes"])), "ea", it["set_label"], str(p.get("sheet_number") or ""),
                        f"{p.get('sheet_number')}: {p.get('file_name') or ''} p{p.get('page_number')}",
                        "; ".join([PRINTED] + ([typical_check(p["typical"])] if p.get("typical") else [])), "")
                   for p in it["pages"] for lv in p["levels"]]
            lines = [ln for ln in lines if not mine(ln)] + new
            refused = [ln for ln in refused if not any(ln is o for o in old)] + [old[0]._replace(scope=BUILDING, level="", counted=True, reason=(
                f"{it['mark']}: the plans show {it['found']}, but {it['against']}. Ask the engineer which one is right"))]
            continue
        done, opened, said_no = [], 0, 0
        for p in it["pages"]:
            u = units.get(p.get("unit"))
            ans = state(u, answers)[0] if u else None
            if ans == YES:
                done.append((p, u, ring_count(u, answers), _doc(u, answers)))
            elif u is not None:
                said_no += ans == NO
                opened += ans != NO
        new: List[Any] = []
        for p, u, n, a in done:
            by = f"counted by {_who(a)}: confirmed by a person from the drawing"
            for lv in p["levels"]:
                if n:
                    new.append(Line(it["trade"], it["item"], it["mark"], FLOOR, lv, float(n), "ea", it["set_label"], str(p.get("sheet_number") or ""),
                                    f"{p.get('sheet_number')}: {p.get('file_name') or ''} p{p.get('page_number')}", by, ""))
        whole = bool(done) and len(done) == sum(not p.get("once") for p in it["pages"])      # (a mark with no plan to show is never settled)
        lines = [ln for ln in lines if not (mine(ln) and any(_same_level(ln.level, x.level) for x in new))] + new
        total = sum(n * len(p["levels"]) for p, _u, n, _a in done)
        on = _and([lv for p, _u, _n, _a in done for lv in p["levels"]])
        head = old[0]
        # the plans that are settled have nothing left out any more
        settled = old if whole else [ln for ln in old if ln.scope == FLOOR and any(_same_level(ln.level, x.level) for x in new)]
        refused = [ln for ln in refused if not any(ln is o for o in settled)]
        if done and it["against"] and (whole or it["scope"] == "floor") and not (whole and it["says"] is not None and total == it["says"]):
            name = it["mark"] if it["source"] == EQUIPMENT else f"{it['mark']} ({it['noun']})"
            refused.append(head._replace(scope=BUILDING, level="", counted=True, reason=(
                f"{name}: a person counted {total} on {'the plans' if whole and it['scope'] == 'building' else on}, but {it['against']}. "
                "Ask the engineer which one is right")))
        rest = [ln for ln in old if not any(ln is o for o in settled)]
        bits = []
        if done and it["scope"] == "building":
            bits.append(f"a person counted {total} on {on}")
        if said_no:
            bits.append(f"a person said that not every one is counted on {said_no} plan{'s' if said_no != 1 else ''}, and did not show which: "
                        "count them by hand")
        if opened:
            bits.append("a question about it is open" if opened == 1 else f"questions about it are open ({opened} plans)")
        if it.get("why_not"):
            bits.append(it["why_not"])
        if bits and rest:
            tail = ". ".join(b[:1].upper() + b[1:] for b in bits)
            refused = [ln._replace(reason=f"{(it['base'] or ln.reason).rstrip('.')}. {tail}") if any(ln is o for o in rest) else ln for ln in refused]
    return takeoff._replace(lines=lines, refused=refused)
