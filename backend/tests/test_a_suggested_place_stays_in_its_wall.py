"""A suggested hole (lib.plan_sleeve_spread) is held against the architect's walls and doors as well as the structure (lib.plan_sleeve_walls): one that would stand
in a door opening, out of its wall, or past a wall of its shaft is not offered, and the row stays as the plan draws it, with the reason. Made-up building."""
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from test_a_suggested_spread_is_never_the_plan import ROW, doc, pipe  # noqa: E402
from lib import plan_sleeve_spread as SP  # noqa: E402

PAGE = "a" * 24


def wall(*boxes, page=PAGE, kind="wall", **k):
    return {"page_id": page, "payload": dict({"kind": kind, "rect": list(boxes[0]), "pieces": [list(b) for b in boxes]}, **k)}


def openings(**k):
    return {"page_id": PAGE, "pt_per_ft": 12.0, **{name: [dict({"axis": "h", "c": 0.0, "t": 6.0}, a0=a, a1=b) for a, b in got] for name, got in k.items()}}


def spread(d, walls=(), doors=()):
    from lib import plan_sleeve_walls as W
    d["frame"]["a_page_id"] = PAGE
    return SP.spread(d, SP.GAP_IN, W.of_pages(walls, doors))


def why(e):
    r, = e["spread"]["left"]
    return r["why"]


LONG = wall((60, -3, 150, 3))


def test_a_row_that_stays_in_its_wall_is_offered_and_the_note_says_what_it_was_held_against():
    e = spread(doc(*ROW), [LONG])
    assert e["spread"]["moved"] == [1, 3] and "held against the walls, doors and windows read on the architect's plan" in " ".join(SP.words(e))


@pytest.mark.parametrize("name, said", [("doors", "a door opening"), ("openings", "an opening in a wall"), ("windows", "a window")])
def test_a_place_in_an_opening_of_the_wall_is_not_offered(name, said):
    e = spread(doc(*ROW), [wall((60, -3, 112, 3), (142, -3, 200, 3))], [openings(**{name: [(112, 142)]})])
    assert not e["spread"]["moved"] and said in why(e) and "sleeve 3" in why(e)
    assert [s["at_pt"] for s in e["sleeves"]] == [s["at_pt"] for s in ROW]


def test_a_place_past_the_end_of_its_wall_is_not_offered():
    e = spread(doc(*ROW), [wall((60, -3, 110, 3))])
    assert not e["spread"]["moved"] and why(e) == "sleeve 3 would come out of its wall as that was read on the architect's plan"


def test_a_place_past_the_wall_of_its_shaft_is_not_offered():
    e = spread(doc(*ROW), [wall((90, -30, 94.5, 30)), wall((111, -30, 113, 30)), wall((90, 30, 113, 33))])
    assert not e["spread"]["moved"] and "a wall of the architect's plan" in why(e)


def test_a_step_right_across_a_thin_wall_is_seen():
    from lib import plan_sleeve_walls as W
    from lib import plan_sleeve_engineer as E
    old, new = (E._Hole(1, at, 1.0, True, 0.5, {"pipe_size": {"inches": 1.0}}) for at in ((0, 0), (10, 0)))
    page = W.of_pages([wall((4, -20, 6, 20))], ())[PAGE]
    assert W.in_the_way(old, new, page, 1.0) == "sleeve 1 would stand on the other side of a wall of the architect's plan"
    assert W.in_the_way(old, old, page, 1.0) is None


def test_a_row_with_room_in_its_shaft_is_offered():
    assert spread(doc(*ROW), [wall((80, -30, 86, 30)), wall((122, -30, 128, 30))])["spread"]["moved"] == [1, 3]


def test_a_pipe_drawn_partly_in_the_wall_may_move_along_it_and_not_into_it():
    assert spread(doc(*ROW), [wall((60, 1, 150, 7))])["spread"]["moved"] == [1, 3]
    e = spread(doc(*ROW), [wall((60, 1, 112, 7), (112, -3, 118, 7))])
    assert not e["spread"]["moved"] and "drawn clear of" in why(e)


def test_a_slanted_wall_is_its_own_outline_and_not_the_box_about_it():
    q = [[60, 40], [150, 60], [150, 66], [60, 46]]
    e = spread(doc(*ROW), [wall((60, -40, 150, 66), quads=[q])])
    assert e["spread"]["moved"] == [1, 3]


def test_lines_that_were_not_measured_as_a_wall_are_none():
    assert spread(doc(*ROW), [wall((111, -30, 113, 30), kind="not_counted"), LONG])["spread"]["moved"] == [1, 3]


def test_a_plan_whose_walls_were_not_read_says_so():
    for walls in ((), [wall((60, -3, 110, 3), page="b" * 24)]):
        e = spread(doc(*ROW), walls)
        assert e["spread"]["moved"] == [1, 3] and "not held against the architect's walls" in " ".join(SP.words(e))


def test_a_row_that_is_left_keeps_its_line_for_the_engineer():
    d = doc(*ROW)
    e = spread(d, [wall((60, -3, 110, 3))])
    assert len(e["trouble"]) == len(d["trouble"]) and "Left as the plan draws them" in " ".join(t["text"] for t in e["trouble"])


def test_the_button_counts_what_the_walls_leave():
    from lib import plan_sleeve_walls as W
    d = doc(*ROW)
    d["frame"]["a_page_id"] = PAGE
    assert SP.payload([d], None, (), W.of_pages([wall((60, -3, 110, 3))], ()))["sleeves"] == 0 and SP.payload([d], None, (), W.of_pages([LONG], ()))["sleeves"] == 2


def test_two_rows_of_one_plan_are_told_apart():
    d = doc(*ROW, pipe(4, "P-2", 300), pipe(5, "P-2", 304, d=4.0), pipe(6, "P-2", 308))
    e = spread(d, [LONG, wall((280, -3, 310, 3))])
    assert e["spread"]["moved"] == [1, 3] and [r["riser"] for r in e["spread"]["left"]] == ["P-2"]


def test_the_screen_and_the_drawing_use_the_walls_that_were_read():
    """Real requests: the stored walls and doors reach the suggestion, and walls that are read later are used without a restart."""
    import test_a_suggested_spread_is_never_the_plan as T
    W = T.W
    for c in (W.server._SLEEVE_FLOORS, W.server._SLEEVE_SHEETS, W.server._SLEEVE_PICTURES):
        c.clear()
    db = W.db_with(T.held())
    look = lambda *more: W.ask(db, "admin", *more, ("GET", "", None))[-1].json()["spread"]                       # noqa: E731
    assert look(("PUT", "/rule", {"add_in": 2}), ("PUT", "/spread", {"on": True}))["sleeves"] == 4
    db["plan_walls"].docs.extend({"project_id": str(W.PROJ), "created_at": "2026-12-28", **wall((130, 145, 166, 155), page=f"A{f}")} for f in "123")
    after = look()
    assert after["on"] and after["sleeves"] == 0 and after["left"] == 2
    db["plan_walls"].docs[:] = [{"project_id": str(W.PROJ), "created_at": "2026-12-29", **wall((0, 145, 300, 155), page=f"A{f}")} for f in "123"]
    assert look()["sleeves"] == 4
    db["plan_model3d"].docs.extend({"project_id": str(W.PROJ), "record_type": "model3d_doors", "created_at": "2026-12-29", "pt_per_ft": 12 * T.M.PPI,
                                    "doors": [{"axis": "h", "c": 150.0, "t": 10.0, "a0": 172.0, "a1": 220.0}], "openings": [], "windows": [], "page_id": f"A{f}"} for f in "123")
    assert look()["sleeves"] == 0


def test_an_opening_without_a_round_measure_is_looked_at_by_its_middle():
    from lib import plan_sleeve_walls as W
    from lib import plan_sleeve_engineer as E
    old, new, on = (E._Hole(1, at, 0.0, True, 0.5, {}) for at in ((100, 0), (105, 0), (116, 0)))
    page = W.of_pages([wall((60, -3, 110, 3))], ())[PAGE]
    assert W.in_the_way(old, new, page, 1.0) is None and "come out of its wall" in W.in_the_way(old, on, page, 1.0)


def test_a_place_in_a_wall_that_crosses_its_own_is_not_offered():
    along, across = wall((60, -3, 112, 3), axis="h"), wall((112, -40, 120, 40), axis="v")
    e = spread(doc(*ROW), [along, across])
    assert not e["spread"]["moved"] and why(e) == "sleeve 3 would stand in a wall that crosses its own on the architect's plan"
    assert [s["at_pt"] for s in e["sleeves"]] == [s["at_pt"] for s in ROW]


def test_a_wall_that_runs_on_in_pieces_or_beside_it_is_no_crossing_wall():
    assert spread(doc(*ROW), [wall((60, -3, 112, 3), axis="h"), wall((112, -3, 116, 3), axis="h"), wall((116, -3, 150, 3), axis="h")])["spread"]["moved"] == [1, 3]
    assert spread(doc(*ROW), [LONG, wall((112, 3, 150, 9), axis="h")])["spread"]["moved"] == [1, 3]


def test_a_wall_that_ends_against_its_own_wall_is_none_in_the_way():
    assert spread(doc(*ROW), [LONG, wall((108, 3, 116, 60), axis="v")])["spread"]["moved"] == [1, 3]


def test_a_slanted_wall_that_crosses_is_seen():
    e = spread(doc(*ROW), [wall((60, -3, 112, 3), axis="h"), wall((100, -20, 130, 20), axis="h", quads=[[[118, -20], [126, -20], [112, 20], [104, 20]]])])
    assert "crosses its own" in why(e)
