"""ONE QUESTION PER WIDTH PER SET for the doors whose width only the drawing gives.

lib.plan_plan_tags lists, sheet by sheet, the untagged doors with no printed width as "about W, from the drawing",
left out of the count. Here all of a set's sheets with one width are ONE picture question ("Are these doors 36"
wide?"), never one per door or per sheet; answering yes counts them, and nothing else changes a count. A width
with no door waiting is not asked.

The question has the shape of the shared picture-question screen (lib.plan_spot_questions): group_id, spot_id,
question, help, buttons, verdicts, shown, seen. Pure: no database, no network. The routes and the storage are the
caller's."""
from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Sequence, Tuple

PREFIX = "wq-"
YES, NO, NOT_SURE = "yes", "no", "not_sure"
VERDICTS = {"yes": "width_is_right", "no": "width_is_wrong", "not_sure": "not_sure"}
PERSON_SAYS = "confirmed by a person from the drawing"


def _waiting(items: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, int, int], List[Dict[str, Any]]]:
    out: Dict[Tuple[str, int, int], List[Dict[str, Any]]] = {}
    for it in items:
        if it.get("class") == "untagged" and it.get("confirm_width_in") and not it.get("counted") and it.get("count"):
            key = (str(it.get("track") or "filed"), int(it.get("leaves") or 1), int(it["confirm_width_in"]))
            out.setdefault(key, []).append(it)
    return out


def _places(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(({"sheet": str(it.get("sheet") or ""), "box": list(b)} for it in items for b in it.get("places") or []),
                  key=lambda p: (p["sheet"], p["box"]))


def _key(project_id: Any, track: str, n: int, w: int) -> str:
    return PREFIX + hashlib.sha1(f"{project_id}|{track}|{n}|{w}".encode()).hexdigest()[:20]


def _shown(places: Sequence[Dict[str, Any]]) -> str:
    text = "|".join(f"{p['sheet']}:{round(p['box'][0])},{round(p['box'][1])}" for p in places)
    return hashlib.sha1(text.encode()).hexdigest()[:20]


def questions(project_id: Any, items: Sequence[Dict[str, Any]],
              answers: Dict[str, Dict[str, Any]] | None = None) -> List[Dict[str, Any]]:
    """The open questions. `answers` is {group_id: {"answer", "shown", ...}} as stored."""
    out = []
    for (track, n, w), got in sorted(_waiting(items).items()):
        gid, places = _key(project_id, track, n, w), _places(got)
        shown = _shown(places)
        prev = (answers or {}).get(gid) or {}
        if prev.get("shown") == shown and prev.get("answer") in (YES, NO):
            continue
        k = sum(it["count"] for it in got)
        what = f'pairs of {w}" doors' if n == 2 else f'{w}" doors'
        sheets = sorted({p["sheet"] for p in places})
        out.append({"kind": "spot_group", "group_id": gid, "spot_id": gid, "tag": "", "sheet": None,
                    "floor": ", ".join(sheets), "question": f"Are these {what}?" if k > 1 else
                    f'Is this a {("pair of " + str(w)) if n == 2 else w}" door?',
                    "where": f"{k} door{'s' if k > 1 else ''} with no printed width: " + ", ".join(sheets),
                    "help": f'No width is printed at {"these doors" if k > 1 else "this door"}. The drawing measures about '
                            f'{w}". One answer covers all {k}.',
                    "buttons": {"yes": f'Yes, {w}"', "no": "No", "not_sure": "Not sure"}, "verdicts": dict(VERDICTS),
                    "places": places, "count": k, "shown": shown, "answer": prev.get("answer"),
                    "seen": f"{prev.get('answer')}|{prev.get('answered_at')}"})
    return out


def apply(project_id: Any, items: Sequence[Dict[str, Any]],
          answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The items with every answered width counted: yes moves its doors into the count of that width on their sheet.
    An answer holds only for the places it was shown; any change asks again."""
    out = [dict(it) for it in items]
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
