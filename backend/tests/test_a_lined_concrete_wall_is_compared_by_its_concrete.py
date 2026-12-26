"""The architect draws a poured wall with what is fixed to it, the engineer draws the pour alone. The takeoff's wall is the whole of
it; the structure is laid over the concrete between its own two lines (plan_walls.mark_concrete, plan_structural.bodies_of)."""
import copy
from types import SimpleNamespace

import pytest

from lib import plan_structural as S
from lib import plan_walls as W

PPI = 1.5                                   # 1/4" = 1'-0"


def lines(*rows):
    return SimpleNamespace(drawings=[{"items": [("l", (x0, y0), (x1, y1))]} for x0, y0, x1, y1 in rows])


def wall(rect, axis="h", **more):
    return {"axis": axis, "pieces": [list(rect)], "fill": "concrete", "thick_in": 14.0, "lf": 20.0, **more}


def dots(x0, y0, x1, y1, step=6.0):
    out, x = [], x0 + 1
    while x < x1:
        out += [(x, y0 + 1), (x, (y0 + y1) / 2), (x, y1 - 1)]
        x += step
    return out


#: 10 in of concrete (15 pt) from y 100 to 115, 4 in of insulation to y 121
RECT, POUR = (0.0, 100.0, 300.0, 121.0), (0.0, 100.0, 300.0, 115.0)
FACES = [(0, 100, 300, 100), (0, 115, 300, 115), (0, 121, 300, 121)]


def marked(w, points, page):
    W.mark_concrete([w], points, page, lambda _w: PPI)
    return w


@pytest.mark.parametrize("turned", (False, True))
def test_the_concrete_is_the_band_between_its_own_lines(turned):
    t = (lambda r: (r[1], r[0], r[3], r[2])) if turned else (lambda r: r)
    w = wall(t(RECT), "v" if turned else "h")
    before = copy.deepcopy(w)
    marked(w, [(p[1], p[0]) if turned else p for p in dots(*POUR)], lines(*[t(f) for f in FACES]))
    assert w.pop("concrete") == [list(t(POUR))]
    assert w == before                       # nothing of the takeoff's wall is changed


def test_a_face_drawn_as_a_rectangle_is_a_face():
    page = SimpleNamespace(drawings=[{"items": [("re", POUR)]}, {"items": [("re", RECT)]}])
    assert marked(wall(RECT), dots(*POUR), page)["concrete"] == [list(POUR)]


@pytest.mark.parametrize("why, points, faces", [
    ("no line between the concrete and what is fixed to it", dots(*POUR), [FACES[0], FACES[2]]),
    ("the line runs along a part of the wall only", dots(*POUR), [FACES[0], (0, 115, 200, 115), FACES[2]]),
    ("the fill goes on beyond the line", dots(*RECT), FACES),
    ("the whole wall is concrete", dots(*RECT), [FACES[0], FACES[2]]),
    ("what is left is no poured wall", dots(0, 100, 300, 106), [FACES[0], (0, 106, 300, 106), FACES[2]]),
    ("no fill", [], FACES),
])
def test_nothing_is_said_where_the_drawing_does_not_say_it(why, points, faces):
    assert "concrete" not in marked(wall(RECT), points, lines(*faces)), why


def test_a_piece_with_no_line_of_its_own_inside_stays_as_wide_as_it_is():
    far = [400.0, 100.0, 500.0, 121.0]
    w, fill = wall(RECT), dots(*POUR) + dots(400, 100, 500, 115)
    w["pieces"].append(far)
    assert marked(w, fill, lines(*FACES, (400, 100, 500, 100), (400, 121, 500, 121)))["concrete"] == [list(POUR), far]
    w = wall(RECT)                           # ... and one whose faces are not drawn at all leaves the wall whole
    w["pieces"].append(far)
    assert "concrete" not in marked(w, fill, lines(*FACES))


def test_a_wall_with_no_concrete_is_left_alone():
    w = wall(RECT)
    del w["fill"]
    assert "concrete" not in marked(w, dots(*POUR), lines(*FACES))


def rect_poly(r):
    return S._rect_poly(*r)


def core(lined):
    """The plan's bodies of a core 25 ft by 12 ft of 10 in walls, each with 4 in of lining outside; `lined`: read whole."""
    pours = {"h": [(0, 100, 450, 115), (0, 301, 450, 316)], "v": [(0, 115, 15, 301), (435, 115, 450, 301)]}
    whole = {"h": [(-6, 94, 456, 115), (-6, 301, 456, 322)], "v": [(-6, 115, 15, 301), (435, 115, 456, 301)]}
    walls = [{"axis": a, "pieces": [list(q)], **({} if lined else {"concrete": [list(p)]})}
             for a in "hv" for p, q in zip(pours[a], whole[a])]
    return pours["h"] + pours["v"], {**S.bodies_of({"walls": walls}), "ppi": PPI}


def check(pours, bodies, shift=0.0):
    els = [{"element": "shear_wall", "tag": None, "polygon": rect_poly(p)} for p in pours]
    rg = {"dx": shift, "dy": 0.0, "scale": 1.0, "usable": True, "margin": 2.0}
    return S.wall_check(els, {"bodies": bodies}, rg)


def test_the_structure_stands_in_the_concrete_and_not_four_inches_beside_it():
    pours, bodies = core(lined=False)
    got = check(pours, bodies)
    assert got["ok"] and got["wall_share_best"] == 1.0
    off = check(pours, bodies, shift=6 * PPI)
    assert not off["ok"]


def test_the_body_of_a_wall_with_no_outline_of_its_own_is_the_wall():
    walls = [{"axis": "h", "pieces": [[0, 100, 300, 121]]}, {"axis": "h", "pieces": [[0, 200, 300, 221]], "concrete": [[0, 200, 300, 215]]}]
    assert S.bodies_of({"walls": walls})["walls"] == [rect_poly((0, 100, 300, 121)), rect_poly((0, 200, 300, 215))]
