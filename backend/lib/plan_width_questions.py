"""ONE QUESTION PER WIDTH PER SET for the doors whose width only the drawing gives.

lib.plan_plan_tags lists, sheet by sheet, the untagged doors with no printed width as "about W, from the drawing",
left out of the count. Here all of a set's sheets with one width are ONE picture question ("Are these doors 36"
wide?"), never one per door or per sheet; answering yes counts them, and nothing else changes a count. A width
with no door waiting is not asked.

At most MAX_PER_SET questions a drawing set, the widths with the most doors first, and never more than three together with
the other door and window questions of the set (lib.plan_sheet_check.within_cap): the rest stay named as "about W" on the takeoff. An answered question keeps its place, so answering never brings up a new one.

The question has the shape of the shared picture-question screen (lib.plan_spot_questions) for one place: kind
"spot", group_id, spot_id, question, where, help, buttons, verdicts, shown, seen. Pure: no database, no network.
"Is C01 a door tag?" (lib.plan_mark_questions) is asked, stored and answered the same way, with ids of its own under PREFIX.
One answer to it is a row for each mark (docs_of). server.py stores the answers (COLLECTION) and applies them where the person-confirmed tag counts are applied."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Sequence, Tuple

from lib import plan_mark_questions as pmq

PREFIX = "wq-"
COLLECTION = "plan_width_answers"
MAX_PER_SET = 3
#: the set-health items these are read from (lib.plan_plan_tags.KIND)
ITEMS = "tags_counted_from_plans"
YES, NO, NOT_SURE = "yes", "no", "not_sure"
VERDICTS = {"yes": "width_is_right", "no": "width_is_wrong", "not_sure": "not_sure"}
PERSON_SAYS = "confirmed by a person from the drawing"


def items_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """what these questions are made from: the doors with no printed width, and the marks that may be a door's (lib.plan_mark_questions)"""
    return [r for r in records if r.get("kind") == ITEMS] + pmq.items_of(records)


def answer_of(verdict: str) -> str | None:
    return next((a for v in (VERDICTS, pmq.VERDICTS) for a, w in v.items() if w == verdict), None)


def stamp(answers: Dict[str, Dict[str, Any]] | None, gid: str) -> str:
    prev = (answers or {}).get(gid) or {}
    return f"{prev.get('answer')}|{prev.get('answered_at')}"


def _waiting(items: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, int, int], List[Dict[str, Any]]]:
    """{(set, leaves, inches): the items a Yes counts}. A sheet whose floor is not read adds to no floor's number, whatever is
    answered (lib.plan_takeoff_export): nothing would change, so its doors are named and not asked"""
    out: Dict[Tuple[str, int, int], List[Dict[str, Any]]] = {}
    for it in items:
        if it.get("class") == "untagged" and it.get("confirm_width_in") and not it.get("counted") and it.get("count") and it.get("levels") != []:
            key = (str(it.get("track") or "filed"), int(it.get("leaves") or 1), int(it["confirm_width_in"]))
            out.setdefault(key, []).append(it)
    return out


def _places(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(({"sheet": str(it.get("sheet") or ""), "box": list(b)} for it in items for b in it.get("places") or []),
                  key=lambda p: (p["sheet"], p["box"]))


def _key(project_id: Any, track: str, n: int, w: int) -> str:
    return PREFIX + hashlib.sha1(f"{project_id}|{track}|{n}|{w}".encode()).hexdigest()[:20]


def _adds(got: Sequence[Dict[str, Any]], k: int) -> str:
    """WHAT A YES CHANGES IN THE TAKEOFF, in one line: a typical plan's doors are added on each of its floors"""
    from lib.plan_takeoff_export import _each_floor
    n = sum(it["count"] * max(1, len(_each_floor(it.get("levels") or []))) for it in got)
    pair = all(int(it.get("leaves") or 1) == 2 for it in got)           # (two leaves in one opening are one pair, not two doors and not one)
    what = f"{'pairs' if n > 1 else 'pair'} of doors" if pair else f"door{'s' if n > 1 else ''}"
    return (f"A Yes adds {n} {what} to the takeoff"
            + (f": {k} {'are' if k > 1 else 'is'} drawn, and a plan that stands for several floors counts on each of them." if n != k else "."))


def _shown(places: Sequence[Dict[str, Any]]) -> str:
    text = "|".join(f"{p['sheet']}:{round(p['box'][0])},{round(p['box'][1])}" for p in places)
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def _measures(got: Sequence[Dict[str, Any]], n: int, w: int) -> str:
    """What was measured, in words: the leaf, and the wall opening when the two are not one size."""
    seen = {(round(m["leaf"]), round(m["opening"]) if m.get("opening") else None)
            for it in got for m in [it.get("measured") or {}] if m.get("leaf")}
    if len(seen) != 1 or not all(it.get("measured") for it in got):
        return f'The drawing measures about {w}"'
    leaf, opening = seen.pop()
    each = "each leaf" if n == 2 else "the leaf"
    if opening is None or opening == leaf == w:
        return f'On the drawing {each} is about {leaf}" long'
    return f'On the drawing {each} is about {leaf}" long and the opening in the wall is about {opening}" wide' \
        + (" for each leaf" if n == 2 else "")


def every(project_id: Any, items: Sequence[Dict[str, Any]],
          answers: Dict[str, Dict[str, Any]] | None = None, sets: Dict[str, str] | None = None) -> List[Dict[str, Any]]:
    """The questions of the set, answered or not: MAX_PER_SET a drawing set, most doors first. `sets`: {track: how that drawing
    set is called}. On a job with more than one set each question names its own."""
    from lib.plan_search import _track_label
    from lib.plan_spot_questions import article
    out: List[Dict[str, Any]] = []
    asked: Dict[str, int] = {}
    waiting = sorted(_waiting(items).items(), key=lambda kv: (kv[0][0], -sum(it["count"] for it in kv[1]), kv[0]))
    many = len({k[0] for k, _got in waiting} | set(sets or {})) > 1
    for (track, n, w), got in waiting:
        places = _places(got)
        if not places or asked.get(track, 0) >= MAX_PER_SET:
            continue
        asked[track] = asked.get(track, 0) + 1
        gid = _key(project_id, track, n, w)
        shown = _shown(places)
        prev = (answers or {}).get(gid) or {}
        current = prev.get("shown") == shown
        k = sum(it["count"] for it in got)
        sheets = sorted({p["sheet"] for p in places})
        one = f'pair of {w}" doors' if n == 2 else f'{w}" door'
        others = (f"the one in the picture and {k - 1} other{'s' if k > 2 else ''} like it" if k > 1
                  else "the one in the picture")
        out.append({"kind": "spot", "group_id": gid, "spot_id": gid, "tag": f'{w}"', "track": track,
                    "sheet": places[0]["sheet"], "floor": ", ".join(sheets), "callout": "", "hidden": False,
                    "question": f"Is this {article(one)} {one}{f' ({(sets or {}).get(track) or _track_label(track, [])})' if many else ''}?",
                    "where": f"No width is printed at {others}: {', '.join(sheets)}.",
                    "help": f'{_measures(got, n, w)}. One answer counts {"all " + str(k) if k > 1 else "it"}.',
                    "buttons": {"yes": f'Yes, {w}"', "no": "No", "not_sure": "Not sure"}, "verdicts": dict(VERDICTS),
                    "places": places, "count": k, "shown": shown,
                    "answer": prev.get("answer") if current else None, "seen": stamp(answers, gid),
                    "answered_by": str(prev.get("answered_by_name") or "") if current and prev.get("answer") else "",
                    "building_blocked_by": [],
                    "finishes": _adds(got, k)})
    return out + pmq.every(project_id, items, answers, sets, prefix=PREFIX)


def stored_in_part(stored: Sequence[str], lost: Sequence[str]) -> str:
    """what a person is told whose answer to several marks came in while somebody else answered some of them"""
    one = len(lost) == 1
    return (f"Your answer is stored for {pmq._and(stored, len(stored))}. {pmq._and(lost, len(lost))} {'was' if one else 'were'} answered by someone else "
            f"since you loaded {'it' if one else 'them'}, and that answer stays: look at {'it' if one else 'them'} again.")


def docs_of(project_id: Any, q: Dict[str, Any], said: Dict[str, Any], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """the rows an answer `said` to the question `q` writes (lib.plan_mark_questions.docs_of); none for a width, which is one row of its own"""
    return pmq.docs_of(project_id, q, said, answers, prefix=PREFIX) if q.get("asked") else []


def questions(project_id: Any, items: Sequence[Dict[str, Any]],
              answers: Dict[str, Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    """The open ones: not yet answered yes or no for the places as they now are."""
    return [q for q in every(project_id, items, answers) if q["answer"] not in (YES, NO)]


def render_place(page: Any, box: Sequence[float], *, width_px: int = 900) -> bytes:
    """A PNG of one of the doors: `page` is a lib.plan_page.PlanPage, `box` the door's box, outlined in yellow."""
    from io import BytesIO
    from PIL import ImageDraw
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    half = max(90.0, 2.0 * max(box[2] - box[0], box[3] - box[1]))
    clip = (max(0.0, cx - half), max(0.0, cy - 0.7 * half), min(page.width, cx + half),
            min(page.height, cy + 0.7 * half))
    img = page.render(clip, max(72, int(72 * width_px / (clip[2] - clip[0]))))
    k = img.width / (clip[2] - clip[0])
    d = ImageDraw.Draw(img)
    x0, y0 = (box[0] - 4 - clip[0]) * k, (box[1] - 4 - clip[1]) * k
    x1, y1 = (box[2] + 4 - clip[0]) * k, (box[3] + 4 - clip[1]) * k
    for i in range(6):
        d.rectangle((x0 - i, y0 - i, x1 + i, y1 + i), outline=(250, 204, 21))
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def apply(project_id: Any, items: Sequence[Dict[str, Any]],
          answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The items with every answered width counted: yes moves its doors into the count of that width on their sheet.
    An answer holds only for the places it was shown; any change asks again."""
    out = [dict(it) for it in pmq.apply(project_id, items, answers, prefix=PREFIX)]
    for (track, n, w), got in _waiting(out).items():
        ans = answers.get(_key(project_id, track, n, w)) or {}
        if ans.get("answer") != YES or ans.get("shown") != _shown(_places(got)):
            continue
        subject = f'pair of {w}" doors' if n == 2 else f'{w}" doors'
        who = ", ".join(str(ans[k]) for k in ("answered_by_name", "answered_by_role", "answered_at") if ans.get(k))
        said = f'no width is printed; {w}" {PERSON_SAYS}' + (f" ({who})" if who else "")
        for it in got:
            here = next((o for o in out if o is not it and o.get("class") == "untagged" and o.get("counted")
                         and o.get("subject") == subject and o.get("sheet") == it.get("sheet")
                         and str(o.get("track") or "filed") == track), None)
            if here is not None:
                here.update(count=here["count"] + it["count"], places=list(here.get("places") or []) + list(it["places"]),
                            detail=f"{here['detail']}; {it['count']} of them: {said}")
                out = [o for o in out if o is not it]
            else:
                it.update(subject=subject, width_in=w, counted=True, detail=said, person_confirmed=True)
    return out
