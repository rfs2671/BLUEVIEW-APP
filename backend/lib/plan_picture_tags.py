"""A SHEET WHOSE DOOR TAGS ARE PART OF A PICTURE says so first, before any other reason its doors were not counted.

    reason(page, door_tags, listed, counted, other)    why doors with no tag were not counted on the page, or None when no picture is why
    unread_mark(pages, mark)                           why a scheduled mark was proven on none of these plans, or ""
    floors_note(floors, sheets, health)                what a "no tag was found on floors ..." adds when the tags there are in a picture

Some offices print the plan as one large picture and only the notes over it as text. A tag in the picture is read by
lib.plan_tag_ocr when its letters are plain enough, and is counted then; no line of a door is there to be read. Such a sheet was said
to have "plans at two different scales", which is true of it and is not why.

A page that is mostly a picture under a plan drawn in lines (a stamp, a paper's texture) is not such a sheet: the tags are said to be in
the picture only when tags were READ in it, or none is anywhere else, and never when a door tag is there as text."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

#: how every reason of this module says it: the sentence is known by it further on
IN_PICTURE = "part of a picture"


def _read_in_it(page) -> List[Dict[str, Any]]:
    """The tags lib.plan_tag_ocr read in the page's picture (kept on the page, or for the whole pass); nothing is read here."""
    from lib import plan_tag_ocr as pto
    reads = getattr(page, "_tag_ocr_cache", None)
    shared = getattr(page, "_tag_ocr_shared", None)
    if reads is None and shared is not None:
        reads = shared[0].get((shared[1], pto.RENDER_DPI))
    return [r for r in reads or [] if r.get("text") and pto._MARK.match(pto.squash(r["text"]))]


def reason(page, door_tags: Sequence[Any], listed: Sequence[str], counted: Sequence[Any], other: str) -> Optional[str]:
    """`door_tags`: the page's door tags that are text; `listed`: the door marks of the schedule; `counted`: the tags counted on the
    page by another path; `other`: the reason said until now, kept after this one where the tags are not known to be in the picture."""
    from lib import plan_tag_ocr as pto
    from lib import plan_tag_symbols as pts
    if door_tags or not pto.page_is_picture(page):
        return None
    if any(pts.printed_places(page, sorted(m for m in listed if pto._MARK.match(pto.squash(m)))).values()):
        return None                                         # (its door marks are text, in no outline that was read)
    if not _read_in_it(page):
        return f"most of this sheet is a picture, and a door drawn in a picture cannot be told. Also, {other}"
    if counted:
        return (f"the door tags on this sheet are {IN_PICTURE}. The tags the app could read are counted. A door whose tag it could not "
                f"read, or with no tag, is not. Look for them on the plan")
    if listed:
        return f"the door tags on this sheet are {IN_PICTURE}, and the app could not read them. Count this sheet's doors on the plan"
    return f"the tags on this sheet are {IN_PICTURE}, and the app read no door tag in it. Count this sheet's doors on the plan"


def unread_mark(pages: Sequence[Any], mark: str) -> str:
    """`pages`: the plans with no tag layers. "" when none of them has its tags in a picture."""
    n = sum(1 for p in pages if _read_in_it(p))
    if not n:
        return ""
    where = "the plans" if n == len(pages) else f"{n} of the {len(pages)} plans"
    return f"no plan prints it in a tag symbol that could be read: the tags on {where} are {IN_PICTURE}, and no {mark} could be read there"


def floors_note(floors: Sequence[str], sheets: Dict[str, Sequence[str]], health: Sequence[Dict[str, Any]], words) -> str:
    """`floors`: the floors a mark was not found on; `sheets`: {floor: its sheets}; `words`: how floors are said."""
    there = {str(h.get("sheet")) for h in health if h.get("class") == "untagged" and IN_PICTURE in str(h.get("detail") or "")}
    drawn = [f for f in floors if there & {str(s) for s in sheets.get(f) or ()}]
    if not drawn:
        return ""
    return f", where the tags are {IN_PICTURE}" if len(drawn) == len(set(floors)) else f" (the tags on {words(drawn)} are {IN_PICTURE})"
