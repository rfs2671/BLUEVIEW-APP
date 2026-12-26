"""Every piece of concrete that EITHER plan draws ends as one thing: drawn alike, a difference that is told, or named as not compared.

The comparison used to walk along the structural members only, so concrete the architect draws beyond them (a wall that runs on, a doorway he closes, a
return, a column cast against a wall) was skipped without a word. Invented shapes only; no drawing is read here."""
import os
import sys

import pytest
from shapely.geometry import box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import test_structure_vs_architect as T  # noqa: E402
from lib import plan_clash_concrete as X  # noqa: E402
from lib import plan_member_ledger as ML  # noqa: E402

W = (0, 0, 240, 10)                                                  # a wall 20 ft long, 10 in thick
CORE = [(0, 0, 240, 10), (0, 10, 10, 120), (230, 10, 240, 120)]      # a core with an open side


@pytest.fixture(autouse=True, params=[1.5, 1.125])
def scale(request, monkeypatch):
    monkeypatch.setattr(T, "PPI", request.param)


def fill(g, colour=None):
    """One filled path for a shape: its outline and, the other way round, the outline of each room in it."""
    d = T.poly_shape(list(g.exterior.coords)[:-1], colour or T.CONC)
    g = orient(g)
    d["items"] = [("l", p[i], p[i + 1]) for p in (list(r.coords) for r in (g.exterior, *g.interiors)) for i in range(len(p) - 1)]
    return d


def compare(structure, architect, level="FLOOR_1", legend=None, summary=None, apart=(), spread=((-500, -500), (-500, 900), (900, -500), (900, 900), (200, -500), (200, 900))):
    """`structure`, `architect`: rectangles in inches; the architect's that touch are one outline, those of `apart` stay by themselves. Six columns both
    plans draw stand round it all."""
    k = T.PPI
    at = lambda r: box(*(900 + v * k for v in r))                                                                                                 # noqa: E731
    rows, his = [], []
    for x, y in spread:
        c = at((x, y, x + 12, y + 24))
        rows.append(T.col_row(level, c.bounds[0], c.bounds[1], 12, 24))
        his.append(c)
    for kind, r in structure:
        q = at(r).bounds
        row = T.col_row(level, q[0], q[1], r[2] - r[0], r[3] - r[1])
        row["element"], row["tag"] = kind, "W"
        rows.append(row)
    his += getattr(unary_union([at(r) for r in architect]), "geoms", None) or [unary_union([at(r) for r in architect])]
    his += [at(r) for r in apart]
    d, words = legend or T.legend()
    from lib import plan_structure_vs_arch as V
    page = T.Page(d + [fill(g) for g in his if not g.is_empty], words)
    pairs = {"pairs": [{"level": level, "registration": {"rms_in": 0.4, "max_in": 1.0}, **(summary or {})}]}
    return V.check({"rows": rows, "summary": pairs}, lambda ref: page)


def walls(*rs):
    return [("shear_wall", r) for r in rs]


def told(out):
    return [(v["title"], " ".join(v["story"])) for v in X.plan_difference_views(out, "filed") if v["status"] == "plan_difference"]


def named(out):
    return [g["line"] for g in X.plan_difference_gaps(out, "filed")]


def state(out):
    return [e["state"] for e in out["ledger"] if e.get("tag") == "W"]


def test_the_same_concrete_on_both_plans_makes_no_line():
    for s in ([W], CORE):
        out = compare(walls(*s), s)
        assert told(out) == [] and named(out) == [] and set(state(out)) == {ML.SAME}


@pytest.mark.parametrize("more,words", [(24, "2 ft 0 in"), (60, "5 ft 0 in"), (144, "12 ft 0 in")])
def test_a_wall_that_runs_on_past_the_structural_one_is_told_the_right_way_round(more, words):
    out = compare(walls(W), [(0, 0, 240 + more, 10)])
    (title, story), = told(out)
    assert title == "Concrete wall longer on the architect's plan" and f"The architect draws this concrete wall about {words} longer than the structural plan" in story
    assert "where the architect draws none" not in story
    assert state(out) == [ML.SIZE]                                   # and the ledger does not call it drawn alike


def test_an_opening_the_architect_draws_solid_is_told():
    out = compare(walls((0, 0, 90, 10), (132, 0, 240, 10)), [W])
    (title, story), = told(out)
    assert "draws solid" in title and "across an opening about 3 ft 6 in wide that the structural plan" in story


def test_a_core_he_leaves_open_and_closes_elsewhere_is_told_in_both_directions():
    out = compare(walls(*CORE), [(0, 0, 90, 10), (132, 0, 280, 10), *CORE[1:]])
    said = " ".join(s for _t, s in told(out))
    assert "The structural plan draws concrete walls over about 3 ft 6 in where the architect draws none" in said
    assert "The architect draws this concrete wall about 3 ft 4 in longer" in said
    assert ML.SAME not in [e["state"] for e in out["ledger"] if e.get("tag") == "W" and e["reason"]] and state(out).count(ML.SIZE) == 1


def test_the_front_of_a_core_is_one_place_and_no_columns():
    out = compare(walls(*CORE), [*CORE, (10, 110, 99, 122), (141, 110, 230, 122)])
    (title, story), = told(out)
    assert "2 pieces of concrete wall" in story and "column here" not in story


def test_a_return_only_the_architect_draws_is_told():
    (title, story), = told(compare(walls(W), [W, (0, 10, 10, 50)]))
    assert "The architect draws a concrete wall here, about 10 in thick and 3 ft 4 in long" in story


def test_a_thick_pier_in_a_wall_is_told_as_thicker_over_a_part():
    (title, story), = told(compare(walls((0, 0, 240, 12)), [(0, 0, 240, 12), (90, 12, 150, 24)]))
    assert "over part of its length" in title and "12 inches thicker over about 5 ft 0 in" in story


@pytest.mark.parametrize("column", [(100, 10, 120, 30), (100, 11, 120, 31), (240, -7, 264, 17), (100, 60, 120, 80)])
def test_a_column_only_the_architect_draws_is_told_wherever_it_stands(column):
    out = compare(walls(W), [W, column])
    (title, story), = told(out)
    assert title == "Column the structural plan does not draw" and ("20x20 in column" in story or "24x24 in column" in story)


@pytest.mark.parametrize("column,size", [((-290, 200, -270, 220), "20x20"), ((-308, 200, -282, 220), "20x26"), ((-290, -290, -266, -266), "24x24")])
def test_a_column_cast_with_a_wall_only_the_architect_draws_is_told_by_itself(column, size):
    ring = [(-300, -300, 700, -290), (-300, -300, -290, 500), (690, -300, 700, 500), (-300, 490, 700, 500)]
    out = compare(walls(W), [W, *ring, column])
    assert any(f"a {size} in column" in s for _t, s in told(out)) and sum("column here" in s for _t, s in told(out)) == 1
    assert not any("column here" in s for _t, s in told(compare(walls(W), [W, *ring])))


def test_no_hair_of_a_wall_beside_a_column_is_told_as_a_piece_of_wall():
    """The structural column stands an inch beside the one the architect casts with a wall of his own: the inch of wall between them is no wall."""
    out = compare(walls(W) + [("column", (100, 200, 112, 230))], [W, (-300, 220, 500, 228), (113, 198, 129, 232)])
    thin = [e["arch_in"] for e in out["ledger"] if e["state"] == ML.ONLY_ARCH and min(e["arch_in"]) < 3]
    assert [e for e in out["ledger"] if e["state"] == ML.ONLY_ARCH] and not thin
    assert not any("about 1 to" in s for _t, s in told(out))


def test_a_ring_of_wall_round_a_floor_does_not_fill_the_floor():
    """A wall that closes on itself is one path with a room in it: the wall inside the room is still compared."""
    ring = [(-300, -300, 700, -290), (-300, -300, -290, 500), (690, -300, 700, 500), (-300, 490, 700, 500)]
    assert state(compare(walls(W), [W, *ring])) == [ML.SAME]
    assert state(compare(walls(W), [(0, 6, 240, 16), *ring])) == [ML.OFF]


@pytest.mark.parametrize("his,size", [((0, -2, 240, 12), 14), ((0, -4, 240, 14), 18), ((0, 0, 240, 20), 20), ((0, -8, 240, 18), 26)])
def test_a_wall_thicker_on_both_faces_is_a_thickness_and_not_a_hidden_wall(his, size):
    out = compare(walls(W), [his])
    assert state(out) == [ML.SIZE] and named(out) == []
    assert any(f"is drawn 10 in thick on the structural plan and about {size} in on the architect's" in s for _t, s in told(out))


def test_the_wall_beside_it_is_no_thickness():
    """Two structural walls side by side, one outline on the architect's plan: neither is thicker there."""
    out = compare(walls(W, (0, 10, 240, 18)), [W, (0, 10, 240, 18)])
    assert told(out) == [] and ML.SIZE not in state(out)


def test_where_the_structural_drawing_shows_something_unread_the_piece_is_named_and_not_told():
    k = T.PPI
    at = [900 + 240 * k - 379, 900 + 147, 900 + 300 * k - 379, 900 + 10 * k + 147]
    look = {"levels": ["FLOOR_1"], "a_sheet": {"page_id": "A14"}, "s_sheet": {"page_id": "S4"}, "unread_areas": [{"poly": [[at[0], at[1]], [at[2], at[1]], [at[2], at[3]], [at[0], at[3]]]}]}
    out = compare(walls(W), [(0, 0, 300, 10)], summary=look)
    assert told(out) == []
    line, = named(out)
    assert "1 piece not compared, because the structural plan draws something there that the app could not read" in line
    look["unread_areas"] = [{"poly": [[0, 0], [3000, 0], [3000, 3000], [0, 3000]]}]        # the edge of the floor is no wall
    assert len(told(compare(walls(W), [(0, 0, 300, 10)], summary=look))) == 1


def test_a_fill_that_also_means_block_is_named_and_not_called_concrete():
    d, words = T.legend()
    words = [("BLOCK", *w[1:]) if w[0] == "CONCRETE" and w[2] > 130 else w for w in words]
    d2 = [*d, T.shape(55, 300, 110, 324, T.CONC)]
    words = [*T.legend()[1], ("CMU", 155.0, 304.0, 208.0, 314.0, "ltr"), ("CONCRETE", 215.0, 304.0, 270.0, 314.0, "ltr")]
    out = compare(walls(W), [W], apart=[(300, 100, 310, 300)], legend=(d2, words))
    assert told(out) == [] and "one fill for concrete and for block walls" in named(out)[0]
    out = compare(walls(W), [W], apart=[(300, 100, 310, 300)])
    assert "about 10 in thick and 16 ft 8 in long" in told(out)[0][1]


def test_what_is_wider_than_a_wall_or_lies_outside_the_structure_is_counted():
    out = compare(walls(W), [W], apart=[(300, 100, 500, 300), (1200, 100, 1210, 300)])
    assert told(out) == [] and len(named(out)) == 2 and all("1 piece not compared" in g for g in named(out))


def test_the_picture_and_the_ledger_say_what_is_there():
    out = compare(walls(W), [(0, 0, 300, 10)])
    v, = [v for v in X.plan_difference_views(out, "filed") if v["status"] == "plan_difference"]
    assert "draws the concrete tinted orange" in v["note"] and "draws only the red outline" in v["note"] and "draws none here" not in v["note"]
    assert not any("none here" in p for p in v["crop"]["plans"]) and v["sheets"] == ["A-101"]
    assert "or a piece of wall shorter or narrower than about" in X.plan_ledger(out, "filed")[-1]["line"]
    out = compare(walls((0, 0, 90, 10), (132, 0, 240, 10)), [W])
    assert ML.words(out["ledger"]).endswith("1 piece of wall more only on the architect's plans")
