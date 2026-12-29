"""A drawing file that was sent and never arrived, left out by a person: it is no longer waited for and no longer said to be missing.

It is kept on the project's run (lib/plan_set_run) by the file's name, with who said so and when. It covers what was sent BEFORE that moment:
the same name sent again, or arriving after all, is an ordinary file again, by itself. A person can take it back at any time.
Nothing is deleted: there is nothing here to delete, as the file never came. Pure, but for the two writes at the end."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

FIELD = "left_out"


def key(name: Any) -> str:
    return hashlib.md5(str(name).encode("utf-8")).hexdigest()


def _when(at: Any) -> Optional[datetime]:
    return at.replace(tzinfo=timezone.utc) if isinstance(at, datetime) and at.tzinfo is None else at if isinstance(at, datetime) else None


def of(run: Optional[dict]) -> Dict[str, dict]:
    got = (run or {}).get(FIELD)
    return got if isinstance(got, dict) else {}


def wanted(run: Optional[dict], names: Dict[str, str]) -> Dict[str, str]:
    """{key: name} without the ones a person left out."""
    return {k: n for k, n in names.items() if k not in of(run)}


def still_sent(run: Optional[dict], files: List[dict]) -> List[dict]:
    """The files a phone said it sends, without the ones left out since: only what was begun before that moment and is not here."""
    out, here, gone = [], (run or {}).get("here") or {}, of(run)
    for f in files:
        said = gone.get(key(f.get("name")))
        first, at = _when(f.get("first")), _when((said or {}).get("at"))
        if said and not (f.get("id") and here.get(key(f["id"]))) and not (first and at and first > at):
            continue
        out.append(f)
    return out


def sent_again(run: Optional[dict], had: Dict[str, dict], files: Dict[str, dict]) -> Dict[str, str]:
    """The $unset for names left out earlier that are now sent anew."""
    return {f"{FIELD}.{key(f['name'])}": "" for k, f in files.items() if k not in had and key(f.get("name")) in of(run)}


def shown(run: Optional[dict]) -> List[dict]:
    return [{"name": v.get("name"), "by": v.get("by_name") or ""} for v in of(run).values()]


_ALL_THERE = {"Ready": "Your drawings are ready", "Read": "Every sheet is read"}


def said_again(view: dict, old: tuple, new: tuple) -> dict:
    """The words of a finished run after its list of missing things changed from `old` to `new`: each (for the headline, sentences), as
    server._not_in_the_numbers gives them. What cannot be found in the words is left as it stands."""
    words, detail = str(view.get("words") or ""), str(view.get("detail") or "")
    lead, _sep, rest = words.partition(", but ")
    if not rest:
        lead = next((k for k, w in _ALL_THERE.items() if w == words), "")
    if lead in _ALL_THERE and (not old[0] or old[0] in rest):
        rest = rest.replace(old[0], new[0], 1) if old[0] else " and ".join(x for x in (rest, new[0]) if x)
        rest = " and ".join(x.strip() for x in rest.split(" and ") if x.strip())
        words = f"{lead}, but {rest}" if rest else _ALL_THERE[lead]
        view = {**view, "words": words, "gaps": bool(rest)}
    if old[1] and old[1] in detail:
        detail = detail.replace(old[1], new[1], 1).strip()
    elif not old[1] and new[1]:
        detail = f"{new[1]} {detail}".strip()
    return {**view, "detail": " ".join(detail.split())}


async def leave_out(db, runs: str, project_id: str, name: str, by: Any, by_name: str) -> None:
    await db[runs].update_one({"_id": str(project_id)}, {"$set": {f"{FIELD}.{key(name)}": {
        "name": str(name), "by": str(by or ""), "by_name": str(by_name or ""), "at": datetime.now(timezone.utc)}}, "$inc": {"asks": 1}})


async def put_back(db, runs: str, project_id: str, name: str) -> None:
    await db[runs].update_one({"_id": str(project_id)}, {"$unset": {f"{FIELD}.{key(name)}": ""}, "$set": {f"never_came.{key(name)}": str(name)},
                                                          "$inc": {"asks": 1}})
