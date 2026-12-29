"""The takeoff asked for by trade and floor (lib.plan_takeoff_pick): the same numbers, cut, and nothing dropped without a word. Made-up building."""
import io
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from openpyxl import load_workbook  # noqa: E402

from lib import plan_design_sheets as D  # noqa: E402
from lib import plan_takeoff_export as X  # noqa: E402
from lib import plan_takeoff_pick as K  # noqa: E402
from lib import plan_takeoff_plain as P  # noqa: E402
import test_takeoff_plain_list as TP  # noqa: E402


def item(trade, what, qty, floors=(), unit="each", checked=True, **kw):
    return P.Item("filed", trade, what, qty, unit, checked, kw.pop("why", ""), tuple(floors), **kw)


def room(name, floor, sf, kind="plan"):
    return P.PrintedRoom("filed", "", name, kind, "", f"A-10{floor}.00", "", sf, f"FLOOR_{floor}")


ROWS = [
    item("Doors and windows", "Door A", 9, (("1", 4), ("2", 5))),
    item("Walls", "Framed walls P1 (length)", 90, (("1", 40), ("2", 50)), "LF"),
    item("Walls", "Wall type 9 (length)", 12, (("2", 12),), "LF"),
    item("Plumbing", "Lavatory", 7, (("1", 3), ("2", 4))),
    item("Equipment", "PTAC unit", 11),
    item("Structure", "Steel posts", 6, (("1", 6),)),
]


def src(rows=ROWS, printed=(), **kw):
    return K.Source(P.Plain(list(rows), [], None, printed=tuple(printed), **kw), {"Wall type 9": set()}, {})


def names(got):
    return [r.what for r in got.plain.rows]


def test_a_trade_and_a_floor_give_that_floors_own_number():
    got = K.pick(src(), ["doors"], ["2"])
    assert [(r.what, r.qty, r.floors) for r in got.plain.rows] == [("Door A", 5, (("2", 5),))]
    assert (got.title, got.where) == ("Doors and windows", "Floor 2")


def test_every_floor_added_up_is_the_building_and_nothing_asked_is_everything():
    whole = {r.what: r.qty for r in K.pick(src()).plain.rows}
    assert whole == {r.what: r.qty for r in ROWS}
    for w in ("Door A", "Framed walls P1 (length)", "Lavatory"):
        assert sum(r.qty for f in ("1", "2") for r in K.pick(src(), (), [f]).plain.rows if r.what == w) == whole[w]


def test_a_number_the_drawings_do_not_split_by_floor_stays_without_a_number_and_says_so():
    r, = K.pick(src(), ["equipment"], ["1"]).plain.rows
    assert r.qty is None and not r.checked and r.why == K.NO_SPLIT
    assert K.pick(src(), ["equipment"]).plain.rows[0].qty == 11


def test_a_wall_goes_to_every_job_that_buys_it_and_one_of_unknown_make_up_to_all_marked():
    for job in ("framing", "sheetrock"):
        assert names(K.pick(src(), [job])) == ["Framed walls P1 (length)", "Wall type 9 (length)"]
    got = K.pick(src(), ["concrete"])
    assert names(got) == ["Wall type 9 (length)"] and K.NOT_KNOWN in got.plain.rows[0].caveat


def test_an_at_least_floor_keeps_its_at_least_and_a_finished_floor_is_not_blamed_for_it():
    row = item("Doors and windows", "Door B", 9, (("1", 4), ("2", 5)), checked=False, minimum=True, minimum_why="a tag could not be read", least_floors=("2",))
    two, = K.pick(src([row]), ["doors"], ["2"]).plain.rows
    one, = K.pick(src([row]), ["doors"], ["1"]).plain.rows
    assert two.minimum and "Floor 2" in two.minimum_why and "a tag could not be read" in two.minimum_why
    assert not one.minimum and one.checked and one.qty == 4


def test_a_floor_the_drawings_refused_is_said_and_not_left_out():
    row = item("Doors and windows", "Door C", 4, (("1", 4),), not_counted=("2",), why="its plan could not be read")
    r, = K.pick(src([row]), ["doors"], ["2"]).plain.rows
    assert r.qty is None and "Not counted on Floor 2" in r.why


def test_tile_is_bathroom_floors_only_and_mirrors_are_never_a_count():
    s = src(printed=[room("BATHROOM", 1, 40.0), room("BATH 2", 2, 35.5), room("BEDROOM", 2, 120.0)])
    got = K.pick(s, ["tile"])
    assert [(r.what, r.qty) for r in got.plain.rows] == [(K.TILE_ROW, 75.5), ("Bathrooms in that area", 2)]
    assert got.notes == (K.TILE_NOTE, D.said((), "Wall tile and tile in other rooms"))
    m = K.pick(s, ["mirrors"], ["2"])
    assert m.plain.rows == [] and m.notes == (D.said((), "Mirrors") + " For your own check: 4 bathroom sinks were counted.",)


def test_the_buttons_are_the_trades_and_floors_that_have_something():
    c = K.choices(src())
    assert [j["key"] for j in c["jobs"]] == ["framing", "sheetrock", "concrete", "steel", "doors", "plumbing", "equipment", "tile", "mirrors"]
    assert K.choices(src([]))["jobs"] == []
    assert [f["key"] for f in c["floors"]] == ["1", "2"]


def test_an_unknown_trade_is_refused_by_name():
    with pytest.raises(ValueError, match="roofing"):
        K.pick(src(), ["roofing"])
    import server
    with pytest.raises(server.HTTPException) as e:
        server._takeoff_picked(src(), "roofing", None)
    assert e.value.status_code == 422
    assert server._takeoff_picked(src(), "", None) is None and server._takeoff_picked(src(), " doors ,", "2").floors == ("2",)


def test_on_a_whole_takeoff_no_row_is_lost_between_the_trades():
    s = K.source(TP._takeoff())
    each = [K.pick(s, [j]).plain.rows for j, _l in K.JOBS if j not in ("tile", "mirrors")]
    found = {(r.set_key, r.trade, r.what) for rows in each for r in rows}
    assert {(r.set_key, r.trade, r.what) for r in s.plain.rows} == found


def test_the_files_hold_the_same_rows_as_the_screen_and_say_what_they_are():
    t = TP._takeoff()
    got = K.pick(K.source(t), ["doors"], ["1"])
    wb = load_workbook(io.BytesIO(X.write(t, project_name="Made Up", generated="2026-12-27", picked=got)))
    words = "\n".join(str(c) for ws in wb for r in ws.iter_rows(values_only=True) for c in r if c is not None)
    page = P.html(got.plain, project_name="Made Up", picked=got)
    assert not [n for n in wb.sheetnames if n.startswith("Details")]
    for r in K.view(got)["rows"]:
        name = r["what"].removesuffix(P.AT_LEAST_NAME)
        assert name in words and name in page
    for w in ("Doors and windows", "Floor 1"):
        assert w in words and w in page
