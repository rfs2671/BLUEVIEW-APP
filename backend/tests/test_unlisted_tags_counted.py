"""A tag the plans print that no schedule lists (Baily S18) is counted from the plans when every sheet proves it, as its OWN
line with the schedule's silence beside it, and is left refused exactly as before when any one sheet does not.

Synthetic fixtures only (the repo is public). Each test was written to fail on the tree before the change."""
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_plain as PL  # noqa: E402

SHEETS = {"A-101.00": ("1st", 2), "A-102.00": ("2nd", 7), "A-103.00": ("3rd", 7), "A-104.00": ("4th", 10), "A-105.00": ("5th, 6th, 7th", 10)}


def _row(sheet):
    p = {"kind": "opening", "track": "filed"}
    if sheet == "A-105.00":
        p["typical_levels"] = ["5", "6", "7"]
    return {"record_type": "glyph", "sheet_number": sheet, "file_id": "f", "page_number": 1, "payload": p}


def _health(sheet, n, size=(18.0, 84.0), proven=True):
    h = {"record_type": "set_health", "kind": "plan_tag_not_in_schedule", "sheet": sheet, "subject": "S18", "track": "filed",
         "detail": f"S18 is printed in a door/window tag on {sheet} (filed set) but no door or window schedule lists it"}
    if proven:
        h["proven"] = {"count": n, "size": list(size), "basis": "x", "places": []}
    return h


def _book(records):
    titles = {}
    for s, (word, _n) in SHEETS.items():
        k = X.S._row_floor(_row(s))
        titles[k] = f"PROPOSED {word.upper()} FLOOR PLAN"
    return SimpleNamespace(tracks={"filed": SimpleNamespace(
        families={"DOOR SCHEDULE": SimpleNamespace(tags=["S24", "S36"])}, titles=titles)}, labels={"filed": "the filed set"})


def _run(healths):
    ctx = SimpleNamespace(refused=[], out=[], sources={}, records=[])
    recs = [_row(s) for s in SHEETS] + list(healths)
    X._unscheduled_tag_lines(ctx, recs, _book(recs))
    return ctx


def _all(**kw):
    return [_health(s, n, **kw) for s, (_w, n) in SHEETS.items()]


def test_every_sheet_proven_is_counted_per_floor_and_for_the_building_in_its_own_item():
    ctx = _run(_all())
    assert ctx.refused == []
    floors = {ln.level: ln.qty for ln in ctx.out if ln.scope == "Floor"}
    assert sorted(floors.values()) == [2, 7, 7, 10, 10, 10, 10], floors
    (b,) = [ln for ln in ctx.out if ln.scope == "Building"]
    assert b.qty == 56 and b.item == "Doors left out of the list" and b.item != "DOOR SCHEDULE"
    assert b.sentence == "S18, 18 x 84, 56, counted from the plans. Not in the door schedule: ask the architect for the type."
    assert not any(ln.item == "DOOR SCHEDULE" for ln in ctx.out)


def test_one_sheet_without_the_proof_leaves_today_s_refusal_and_counts_nothing():
    hs = _all()
    del hs[3]["proven"]
    ctx = _run(hs)
    assert ctx.out == []
    (ln,) = ctx.refused
    assert ln.qty is None and "not in the door schedule, so it is not counted" in ln.reason


def test_two_printed_sizes_leave_it_refused():
    hs = _all()
    hs[1]["proven"]["size"] = [18.0, 80.0]
    ctx = _run(hs)
    assert ctx.out == [] and len(ctx.refused) == 1


def test_the_plain_page_carries_the_line_with_the_architect_note():
    ctx = _run(_all())
    p = PL.plain(SimpleNamespace(lines=ctx.out, refused=ctx.refused, trades=None, height=None))
    text = repr(p)
    assert "S18" in text and "56" in text, text[:600]
