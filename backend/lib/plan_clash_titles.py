"""Plans that are not titled as the plan of the new work: "EXISTING 3RD FLOOR PLAN", "3RD FLOOR PLAN - ALTERNATE".

Beside the floor's own plan such a sheet is never taken (lib.plan_sheet_kind.preferred). When it is the only plan of its floor the drawings are still
compared, because a set of an alteration may have no other; but nobody knows that the building will look like it. So the list says it in a line, and a
place found on such a sheet is a place to check on site, never one for the engineer."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib.plan_text import SHEET_LEAD

_EXISTING = re.compile(r"\bEXIST(?:ING|\.)?(?![A-Z])|\bAS[- ]BUILT\b|\bEXST\b", re.I)
_ALTERNATE = re.compile(r"\bALTERNATIVE\b|\bALTERNATE\b(?!\s+FL)|\bALT\.?\s*(?:NO\.?|#)\s*\d|\bOPTION\s+(?:[A-Z]|\d{1,2})\b", re.I)
_THE_WORK = re.compile(r"\bPROPOSED\b|\bNEW\b|\bTO\s+REMAIN\b", re.I)

SITE_WHY = "Why check on site"


def other_work(title: Any) -> Optional[str]:
    """"existing" or "alternate" when a title says the sheet is not the plan of the new work, else None."""
    t = str(title or "")
    if _THE_WORK.search(t):
        return None
    return "existing" if _EXISTING.search(t) else "alternate" if _ALTERNATE.search(t) else None


def _no(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or "").strip())


def _said(no: str, word: str) -> str:
    return f"{no} is titled as {'the plan of the existing building' if word == 'existing' else 'an alternate plan'}, so it may not show what will be built"


def lines(job: Dict[str, Any]) -> List[dict]:
    """One line for each sheet of that sort that the comparison used."""
    used: Dict[str, Any] = {}
    for key in ("structure", "plumbing", "sleeves", "sleeve_sheets"):
        for r in job.get(key) or ():
            for pid in [(r.get(k) or {}).get("page_id") for k in ("a_sheet", "s_sheet", "sheet") if isinstance(r.get(k), dict)] + [r.get("plumbing_page_id"), r.get("arch_page_id")]:
                if pid:
                    used.setdefault(str(pid), r.get("track"))
    out = []
    for p in job.get("pages") or ():
        word = other_work(p.get("sheet_title"))
        if word and str(p.get("page_id")) in used:
            no = _no(p.get("sheet_number")) or "A sheet"
            out.append({"record_type": "clash_line", "state": "not_compared", "kind": "titles", "track": used[str(p.get("page_id"))], "what": f"{no} as the plan of the new work",
                        "why": _said(no, word) + ". It was compared as it is drawn, and every place found on it is one to check on site",
                        "page_id": str(p.get("page_id")), "sheet": no, "other_work": word})
    return out


def on_site_only(items: Sequence[dict], rows: Iterable[dict], flag: str, site: str) -> List[dict]:
    """The items, those found on such a sheet turned from the engineer's to a check on site, with the reason."""
    odd: Dict[Tuple[Any, str], str] = {(r.get("track"), _no(r.get("sheet"))): r["other_work"] for r in rows if r.get("record_type") == "clash_line" and r.get("other_work")}
    if not odd:
        return list(items)
    out = []
    for it in items:
        sheets = it.get("sheets") or ()
        sheets = re.findall(SHEET_LEAD + r"[A-Z]{1,3}-?\d[\w.-]*", sheets) if isinstance(sheets, str) else [str(s) for s in sheets]
        hit = [(_no(s), odd[(it.get("track"), _no(s))]) for s in sheets if (it.get("track"), _no(s)) in odd]
        if not hit:
            out.append(it)
            continue
        why = "; ".join(_said(n, w) for n, w in dict.fromkeys(hit)) + "."
        it = dict(it, detail=list(it.get("detail") or []) + [{"label": SITE_WHY if it.get("status") == flag else "Mind the title", "value": why}])
        if it.get("status") == flag:
            it["status"] = site
            it["story"] = [_to_site(s) for s in it.get("story") or []]
        out.append(it)
    return out


def _to_site(s: str) -> str:
    s = re.sub(r"Flag for engineer review: which plan is right\?", "Check on site and ask the engineer which plan is right.", str(s))
    return re.sub(r"Flag for engineer review", "Check on site and ask the engineer", s)
