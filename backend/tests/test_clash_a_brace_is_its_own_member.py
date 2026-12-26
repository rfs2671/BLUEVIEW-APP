"""A steel braced wall is the outline its brace strokes fill, whatever of the architect's plan is seen through under it: the same members and the same
marks with and without that plan, however the plan's walls are outlined, whatever their layer is called, turned or not."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_structural as T                                                            # noqa: E402
from tests.test_clash_final_material_and_words import GRID, STUDS, Page, path                   # noqa: E402

LAYERS = ["X-REF|A-WALL", "X-ARCH|I-WALL", "ARCH PLAN|WALLS", "A-WALL-PATT"]
WALL = (700.0, 300.0, 712.0, 900.0)                # the architect's wall
BRACE = (701.5, 480.0, 710.5, 630.0)               # the braced wall in it, shorter


def flip(pts, turn):
    return [(y, x) for x, y in pts] if turn else list(pts)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def under(kind, layer, turn):
    x0, y0, x1, y1 = WALL
    shapes = {"none": [], "pieces": [rect(*WALL), rect(400, 288, 1000, 300), rect(400, 900, 1000, 912)],
              "one outline": [[(400, 288), (1000, 288), (1000, 300), (x1, 300), (x1, 900), (1000, 900), (1000, 912), (400, 912), (400, 900), (x0, 900), (x0, 300), (400, 300)]],
              "rooms": [rect(400, 300, x0, 900), rect(x1, 300, 1000, 900)]}[kind]
    return [path(flip(p, turn), layer) for p in shapes]


def strokes(box, turn, n=16):
    x0, y0, x1, y1 = box
    s = (y1 - y0) / n
    return [path(flip(q, turn), "X-REF|S-HATCH", close=False) for k in range(n)
            for q in ([(x0, y0 + s * k), (x1, y0 + s * (k + 1))], [(x1, y0 + s * k), (x0, y0 + s * (k + 1))])]


def members(kind, layer, turn, outline=True, mark=(730.0, 555.0)):
    own = [path(flip(rect(*BRACE), turn), "X-REF|S-CONC WALL")] if outline else []
    at, = flip([mark], turn)
    pg = Page([path(flip([(q[1][0], q[1][1]), (q[2][0], q[2][1])], turn), "S-GRID", close=False) for g in GRID for q in g["items"]] + under(kind, layer, turn) + own + strokes(BRACE, turn),
              STUDS + [("SW-1", *at)])
    got = T.read_elements(pg)
    return ([(e["element"], e["tag"], e["attrs"]["length_in"], e["attrs"]["thickness_in"]) for e in got["elements"] if e["element"] in ("shear_wall", "braced_frame", "bearing_wall", "wall")],
            [u["tag"] for u in got["unassigned_tags"]])


@pytest.mark.parametrize("turn", [False, True])
@pytest.mark.parametrize("layer", LAYERS)
@pytest.mark.parametrize("kind", ["pieces", "one outline", "rooms"])
def test_the_same_members_and_marks_with_and_without_the_architects_plan(kind, layer, turn):
    alone = members("none", layer, turn)
    assert [m[:2] for m in alone[0]] == [("shear_wall", "SW 1")] and not alone[1]
    assert members(kind, layer, turn) == alone


@pytest.mark.parametrize("turn", [False, True])
@pytest.mark.parametrize("kind", ["pieces", "one outline"])
def test_a_brace_drawn_only_inside_the_architects_wall_is_as_long_as_its_hatch(kind, turn):
    (one,), lost = members(kind, "X-REF|A-WALL", turn, outline=False)
    drawn = members("none", "", turn)[0][0]
    assert one[:2] == ("shear_wall", "SW 1") and not lost and abs(one[2] - drawn[2]) <= 1.0


@pytest.mark.parametrize("layer", LAYERS)
def test_a_mark_out_of_reach_of_the_brace_is_named_and_not_given_to_the_background(layer):
    ms, lost = members("pieces", layer, False, mark=(730.0, 330.0))
    assert lost == ["SW 1"] and [m[1] for m in ms] == [None]
