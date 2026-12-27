"""A made-up list of problems for the tests of its answers: the rows a reading stores (field names of lib/plan_clash.py), no customer's drawing."""
from datetime import datetime, timezone

from lib import plan_clash as C

BOX = 190.0, 140.0


def item(n, title, x, y, *, status="flag", kind="vertical_through_beam", floors=("2",), sheet="P-201.00", page="page-2", track="filed", r=4.0, member=True, story=None, **more):
    """One line of the list, as lib/plan_clash_* stores it (record type clash_more_item)."""
    crop = {"page_id": page, "sheet": sheet.replace(".00", ""), "box": [x - BOX[0], y - BOX[1], x + BOX[0], y + BOX[1]], "marks": [[x, y, r]], "hits": [], "runs": [], "tint": [],
            "member": [[x - 30, y - 8], [x + 30, y - 8], [x + 30, y + 8], [x - 30, y + 8]] if member else []}
    place = f"Middle of sheet {crop['sheet']}, place {n}."
    return dict({"record_type": "clash_more_item", "id": f"{track}:{page}:{x:g}:{y:g}:{n}", "kind": kind, "track": track, "level": None, "floors": list(floors), "floor": floors[0],
                 "floors_text": "floor " + ", ".join(floors), "title": title, "a": title, "b": place, "place": place, "where": place, "status": status, "rank": 1, "crop": crop,
                 "story": story or ["A hole in a beam can cut its steel bars.", "Flag for engineer review before pouring."], "detail": [], "note": title, "label": "flag for engineer review",
                 "sheets": [sheet], "counts": {}, "per_floor": [], "less_certain_floors": [], "tag": None}, **more)


def unread(x, y, *, track="filed", places=1, sheet="P-201"):
    return {"record_type": "clash_not_checked", "what": "concrete not read", "id": f"{track}:unread:{x:g}:{y:g}", "track": track, "level": None, "floors_text": "floor 2", "place": "Left of the stair",
            "reason": "The app could not read this shape.", "crosses": ["1 pipe"], "places": places,
            "crop": {"page_id": "page-2", "sheet": sheet, "box": [x - 190, y - 140, x + 190, y + 140], "marks": [[x, y, 3.0]], "hits": [], "tint": [], "tint_of": "unread"}}


def differs(level="FLOOR_3"):
    return {"record_type": "clash_inconsistency", "flag_id": "filed:inc:1", "track": "filed", "level": level, "a_sheet": {"sheet_number": "S-103"}, "message": "A braced wall", "detail": "it is drawn on one plan only", "kind": "drawing_inconsistency"}


def rows(*lines, project_id="p", company_id="co-a", when=None):
    when = when or datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
    head = {"record_type": "clash_summary", "emit_version": C.EMIT_VERSION, "computed_at": when.isoformat(), "summary": {}, "limits": []}
    return [dict(r, project_id=str(project_id), company_id=company_id) for r in (head, *lines)]


BEAM = item(1, "1 waste pipe drawn in a concrete beam", 300, 300)
STAIR = item(2, "1 pipe drawn in the stair", 900, 300, kind="exit_width", member=False, rank=2)
ROOM = item(3, "1 pipe comes up in the open floor", 300, 900, status="within_tolerance", kind="pipes_in_open_floor", member=False, story=["Check on site before pouring."])
FEW = (BEAM, STAIR, ROOM, unread(900, 900))


def many(n=14):
    """A list so long that places of one sort stand under one line."""
    return [item(k, f"{k + 1} waste pipes drawn in a concrete beam", 100.0 + 120 * k, 300) for k in range(n)] + [STAIR]
