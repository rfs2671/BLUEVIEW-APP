"""A wall-type tag that can only stand on a wall that has its type already is not listed as one that names no wall, and the face of
a wall at a column is listed once (lib.plan_tag_said). Made-up drawings, 1/4" = 1'-0" (18 points a foot)."""
import random

import pytest

from lib import plan_tag_said as S
from lib import plan_takeoff_trades as T

SCALE = '1/4" = 1\'-0"'
WHY = "its leader crosses one wall and ends in the end of another: which it names is asked"
PAGE = {"page_id": "p1", "file_id": "f1", "file_name": "AR.pdf", "page_number": 1, "sheet_number": "A-101.00",
        "sheet_title": "2ND FLOOR PLAN"}


def row(status, **p):
    return dict(PAGE, _id=str(random.random()), status=status, payload={"track": "filed", "floor": "FLOOR_2", "scale_text": SCALE, **p})


def wall(rect, tags=(), typ=None):
    axis = "h" if rect[2] - rect[0] >= rect[3] - rect[1] else "v"
    lf = max(rect[2] - rect[0], rect[3] - rect[1]) / 18.0
    return row("typed" if typ else "untyped", kind="wall", rect=list(rect), pieces=[list(rect)], axis=axis, lf=round(lf, 2), drawn_lf=round(lf, 2),
               joint_lf=0, opening_lf=0, thick_in=8.0, tags=list(tags), wall_type=typ, why="")


def tag(at, text="5", why=WHY, **kw):
    return row("unattached", kind="unattached_tag", tag=text, at=list(at), why=why, **kw)


#: a wall down to a corner, the wall that goes on from the corner to the right, the tag under the corner
DOWN = (100, 0, 112, 100)
RIGHT = (112, 100, 300, 112)
UNDER = (106, 140)


def listed(rows):
    got = T.wall_lines(rows, [], {})
    return [x for x in got.refused if x.item == "Wall-type tag"], got


def feet(got):
    return sorted((x.item, x.qty) for x in got.lines if x.qty)


def turn(b, k):
    """A box or a point turned k quarters about (500, 500)."""
    for _ in range(k):
        b = (1000 - b[3], b[0], 1000 - b[1], b[2]) if len(b) == 4 else (1000 - b[1], b[0])
    return b


@pytest.mark.parametrize("k", range(4))
def test_a_tag_on_a_wall_that_has_its_type_by_its_own_tag_is_not_left_out(k):
    rows = [wall(turn(DOWN, k), ["5"], "5"), wall(turn(RIGHT, k)), tag(turn(UNDER, k))]
    left, got = listed(rows)
    assert left == []
    assert feet(got) == feet(listed(rows[:2])[1])                     # no foot moves
    assert any(x.qty == round(188 / 18, 2) for x in got.lines), "the wall with no type is still said"


@pytest.mark.parametrize("name,rows", [
    ("the wall it ends in has no type", [wall(DOWN), wall(RIGHT)]),
    ("... has another type", [wall(DOWN, ["2"], "2"), wall(RIGHT)]),
    ("... got its type another way than by a tag", [wall(DOWN, [], "5"), wall(RIGHT)]),
    ("... has two tags", [wall(DOWN, ["5", "2"], "5"), wall(RIGHT)]),
    ("a wall runs across the leader", [wall(DOWN, ["5"], "5"), wall((20, 100, 300, 112))]),
    ("a wall broken at the leader runs across it", [wall(DOWN, ["5"], "5"), wall(RIGHT), wall((20, 100, 100, 112))]),
    ("a wall stands in its line on the other side too", [wall(DOWN, ["5"], "5"), wall(RIGHT), wall((100, 170, 112, 300), ["5"], "5")]),
    ("the wall is far away", [wall((100, 0, 112, 40), ["5"], "5")]),
])
def test_anything_else_stays_listed(name, rows):
    assert len(listed(rows + [tag(UNDER)])[0]) == 1, name


def test_every_other_reason_stays_listed():
    for why in ("its leader ends in a column, and no wall is drawn there", "its leader reaches no wall",
                "its leader ends in the corner where two walls meet: which it names is asked"):
        assert len(listed([wall(DOWN, ["5"], "5"), tag(UNDER, why=why)])[0]) == 1, why


def test_a_stored_leader_must_end_in_that_wall():
    walls = [wall(DOWN, ["5"], "5"), wall(RIGHT)]
    assert listed(walls + [tag(UNDER, leaders=[[106, 128, 106, 80]])])[0] == []
    assert len(listed(walls + [tag(UNDER, leaders=[[118, 140, 200, 105]])])[0]) == 1      # it goes to the other wall, at an angle


def test_the_reader_keeps_where_such_a_leader_runs():
    from lib.plan_walls import wall_rows
    res = {"walls": [], "viewports": [], "unattached": [{"text": "5", "x": 1, "y": 2, "why": WHY, "leaders": [[1, 2, 1, 50]]},
                                                        {"text": "5", "x": 1, "y": 2, "why": "its leader reaches no wall", "leaders": [[1, 2, 1, 50]]}]}
    got = [r["payload"].get("leaders") for r in wall_rows(res, dict(PAGE)) if r["payload"]["kind"] == "unattached_tag"]
    assert got == [[[1, 2, 1, 50]], None]


def _ink(what, places, tags=()):
    lf = sum(max(b[2] - b[0], b[3] - b[1]) for b in places) / 18.0
    return row("refused", kind="not_measured", what=what, why=what, lf=round(lf, 2), n=len(places), places=[list(b) for b in places], tags=list(tags))


def _said(rows):
    return {x.item + " " + str(x.reason).split(" ft of ")[-1].split(":")[0]: x.held_lf for x in T.wall_lines(rows, [], {}).refused if x.held_lf}


def test_the_face_of_a_wall_at_a_column_is_listed_once():
    col, face, other = (100, 200, 136, 217), (102, 217, 134, 217), (400, 50, 436, 50)
    got = _said([_ink("wall at a column", [col], ["5"]), _ink("one face only", [face, other])])
    assert got == {"Wall lines not measured wall at a column": 2.0, "Wall lines not measured one face only": 2.0}
    assert _said([_ink("wall at a column", [col], ["5"]), _ink("one face only", [face])]) == {"Wall lines not measured wall at a column": 2.0}
    assert _said([_ink("one face only", [face, other])]) == {"Wall lines not measured one face only": round(68 / 18, 2)}


def test_no_feet_are_taken_from_a_row_whose_places_are_not_all_kept():
    r = _ink("one face only", [(102, 217, 134, 217)])
    r["payload"]["n"] = 9
    assert S.once([_ink("wall at a column", [(100, 200, 136, 217)]), r], T.pt_per_inch)[1] is r
