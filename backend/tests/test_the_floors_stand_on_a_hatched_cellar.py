"""The floors of a building are stood on its lowest plan. A cellar plan is filled with slanted hatching, so most of its line length runs
at 45 degrees and most of its corners are the hatching's: it is not a plan drawn turned, and a floor it holds too little of is laid on the
nearest floor that it does hold, never moved. A floor whose plan was read and whose height was not is named as missing."""
import math
import random

import numpy as np
import pytest

from lib import plan_align as AL
from lib import plan_model3d as M
from lib import plan_sheet as PS


def plan(seed, w=700, h=420, n=60):
    r = random.Random(seed)
    xs, ys = sorted(r.uniform(0, w) for _ in range(n // 2)), sorted(r.uniform(0, h) for _ in range(n // 2))
    segs = []
    for x in xs:
        a, b = sorted(r.sample(ys, 2))
        segs += [(x, a, x, b), (x + 6, a, x + 6, b), (x, a, x + 6, a), (x, b, x + 6, b)]
    for y in ys:
        a, b = sorted(r.sample(xs, 2))
        segs += [(a, y, b, y), (a, y + 6, b, y + 6), (a, y, a, y + 6), (b, y, b, y + 6)]
    return np.array(segs)


def hatch(deg=45.0, n=900, length=60.0, seed=9):
    r = random.Random(seed)
    c, s = math.cos(math.radians(deg)) * length, math.sin(math.radians(deg)) * length
    return np.array([(x, y, x + c, y + s) for x, y in ((r.uniform(0, 700), r.uniform(0, 420)) for _ in range(n))])


def turn(segs, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return ((segs.reshape(-1, 2) - (350.0, 210.0)) @ np.array([[c, -s], [s, c]]).T + (350.0, 210.0)).reshape(-1, 4)


def sheet(walls, fill=None):
    """the corners are the walls': whether a hatched sheet has corners enough is the count's question, not the direction's"""
    s = walls if fill is None else np.vstack([walls, fill])
    return {"corners": walls.reshape(-1, 2), "segs": [tuple(q) for q in s], "att": []}


def test_a_hatched_plan_runs_two_ways():
    got = PS.line_directions(sheet(plan(1), hatch())["segs"])
    assert len(got) == 2 and abs(got[0] - 45.0) < 0.1 and min(got[1], 90.0 - got[1]) < 0.1
    assert len(PS.line_directions(sheet(plan(1))["segs"])) == 1 and PS.line_directions([]) == []


@pytest.mark.parametrize("seed", range(4))
def test_a_plan_filled_with_slanted_hatching_is_not_a_plan_drawn_turned(seed):
    a, b = plan(seed), plan(seed) + 25.0
    for one, two in ((sheet(a, hatch()), sheet(b)), (sheet(a), sheet(b, hatch())), (sheet(a, hatch()), sheet(b, hatch(45, 700)))):
        got = PS.register_offset(one, two)
        assert got["usable"] and not got.get("turned"), got["refused"]
        assert (got["dx"], got["dy"]) == pytest.approx((25.0, 25.0), abs=0.2)


@pytest.mark.parametrize("deg", [0.4, 1.0, 5.0, -3.0, 30.0, 45.0])
def test_a_plan_that_is_turned_is_never_used_however_much_of_it_is_hatched(deg):
    a = plan(1)
    for one, two in ((sheet(a, hatch()), sheet(turn(a, deg))), (sheet(a, hatch()), sheet(turn(a, deg), turn(hatch(), deg)))):
        got = PS.register_offset(one, two)
        assert not got["usable"]
        assert got["turned"] == ("turned by a few degrees" if deg != 45.0 else "turned by 45 degrees")


@pytest.mark.parametrize("hatched", [30.0, 45.0, 60.0])
@pytest.mark.parametrize("deg", [30.0, 45.0, 60.0, 90.0, 135.0, 180.0, 210.0, 270.0])
def test_nor_when_its_hatching_runs_the_way_the_other_plan_does(deg, hatched):
    """a plan turned by 30 degrees and hatched at 30 shares a direction with the plan it is turned against: the count of corners tells"""
    a, h = plan(1), hatch(hatched)
    for one, two in ((sheet(a, h), sheet(turn(a, deg))), (sheet(a), sheet(turn(a, deg), turn(h, deg))), (sheet(a, h), sheet(turn(a, deg), turn(h, deg)))):
        got = PS.register_offset(one, two)
        assert not got["usable"] and got["turned"], (deg, hatched, got["refused"])
        shifted = AL.checked_shift(dict(one, pt_per_in=1.5), dict(two, pt_per_in=1.5), census=PS.register_offset, floors=True, picture=True)
        assert not shifted.get("usable")
        if deg in (90.0, 180.0, 270.0):
            assert got["turned"] == ("turned upside down" if deg == 180.0 else "turned a quarter")


def reg(dx, dy, usable=True, proven=True, **more):
    return {"dx": dx, "dy": dy, "usable": usable, "independently_confirmed": proven, "refused": None if usable else "registration not confident", **more}


WEAK = reg(-0.4, -33.9, usable=False)
SECOND = {"page_id": "p2", "sheet_number": "A-3"}


def through(got, r=WEAK, held=((SECOND, reg(-1.1, -33.8)),), ppi=1.5):
    asked = []
    out = M._through_a_floor(r, {"page_id": "p3"}, list(held), lambda a, b: asked.append((a["page_id"], b["page_id"])) or got, ppi)
    return out, asked


def test_a_floor_the_cellar_holds_too_little_of_is_laid_on_the_nearest_floor_it_does_hold():
    out, asked = through(reg(0.6, -0.1))
    assert asked == [("p2", "p3")] and out["usable"] and out["through"] == "A-3"
    assert (out["dx"], out["dy"]) == pytest.approx((-0.5, -33.9))
    assert AL.not_proven(out) is None


@pytest.mark.parametrize("got, r, held", [
    (reg(0.6, -0.1, usable=False), WEAK, True), (reg(0.6, -0.1, proven=False), WEAK, True),        # its neighbour does not hold it, or holds it unproven
    (reg(9.0, -0.1), WEAK, True),                                                                  # its own count came to another place
    (reg(0.6, -0.1), dict(WEAK, turned="turned half round"), True), (reg(0.6, -0.1), dict(WEAK, dx=None), True),
    (reg(0.6, -0.1), WEAK, False)])
def test_else_it_stays_refused_as_it_was(got, r, held):
    assert through(got, r, ((SECOND, reg(-1.1, -33.8)),) if held else ())[0] is r


def test_the_step_lays_only_the_floors_the_base_refuses_and_only_on_a_proven_one(monkeypatch):
    laid = {("1", "2"): reg(-1.1, -33.8), ("1", "3"): reg(-1.0, -33.8, proven=False), ("1", "4"): WEAK, ("2", "4"): reg(0.6, -0.1)}
    asked = []

    def lay(a, b, **kw):
        asked.append((a["n"], b["n"]))
        return dict(laid[(a["n"], b["n"])])
    monkeypatch.setattr(PS, "load_sheet", lambda op: {"n": op.n})
    monkeypatch.setattr(AL, "describe", lambda s, op, pg: dict(s, pt_per_in=1.5))
    monkeypatch.setattr(AL, "checked_shift", lay)

    class Page:
        def __init__(self, n):
            self.n = n

        def close(self):
            pass
    titles = {"1": "CELLAR FLOOR PLAN", "2": "1ST FLOOR PLAN", "3": "2ND FLOOR PLAN", "4": "3RD FLOOR PLAN"}
    rows = [{"record_type": "wall", "page_id": n, "file_id": "f", "file_name": "s.pdf", "page_number": int(n), "sheet_number": f"A-{n}", "sheet_title": t,
             "payload": {"kind": "wall", "track": "filed", "floor": lv}} for (n, t), lv in zip(titles.items(), ("CELLAR", "FLOOR_1", "FLOOR_2", "FLOOR_3"))]
    by = {r["page_id"]: r for r in M.registration_rows(rows, lambda pg: Page(pg["page_id"]), project_id="p", company_id="c")}
    assert asked == [("1", "2"), ("1", "3"), ("1", "4"), ("2", "4")]
    assert all(by[n]["usable"] for n in titles) and by["4"]["through"] == "A-2" and "through" not in by["2"]
    assert "position_not_proven" in by["3"] and "position_not_proven" not in by["4"]


def test_where_no_floor_is_proven_on_the_base_one_goes_with_the_floor_it_is_proven_on_and_that_is_said_of_both():
    below = reg(10.4, -3.2, proven=False, confirmation="nothing else agrees")
    lay = lambda a, b: got          # noqa: E731
    got = reg(-12.0, 0.5, proven=True, confirmation="the columns and the walls agree", proven_by="evidence")
    out = M._on_a_drawn_floor(WEAK, {"page_id": "p3"}, [(SECOND, below)], lay)
    assert out["usable"] and out["through"] == "A-3" and (out["dx"], out["dy"]) == pytest.approx((-1.6, -2.7))
    assert AL.not_proven(out) == AL.not_proven(below)                          # the proof is of its place on that floor, not on the base plan
    row = M._reg_row("filed", {"page_id": "p3", "sheet_number": "A-4", "level": "FLOOR_3"}, {"page_id": "p1", "sheet_number": "A-1"}, False, usable=True, dx=out["dx"], dy=out["dy"],
                     reg=out, project_id="p", company_id="c")
    said, = M.position_sentences([row])
    assert "A-4 is set over A-3, and that one over A-1 by its own linework only" in said and "do not measure" in said


@pytest.mark.parametrize("got, r", [(reg(-12.0, 0.5, proven=False), WEAK), (reg(-12.0, 0.5, usable=False), WEAK), (reg(-12.0, 0.5, turned="a quarter"), WEAK),
                                    (reg(-12.0, 0.5), dict(WEAK, turned="turned half round"))])
def test_a_floor_that_is_proven_on_no_other_stays_out(got, r):
    assert M._on_a_drawn_floor(r, {"page_id": "p3"}, [(SECOND, reg(10.4, -3.2, proven=False))], lambda a, b: got) is r


LV = {"levels": {"FLOOR_2": {"bottom": 33.21, "top": 43.54}, "FLOOR_3": {"bottom": 43.54, "top": 53.87}}}


def no(level, why="no height was read", **more):
    return {"level": level, "why": why, **more}


def test_a_floor_whose_plan_was_read_and_whose_height_was_not_is_named_in_its_place():
    c = M.level_coverage(LV, [{"level": "FLOOR_2"}, {"level": "FLOOR_3"}], [no("ROOF"), no("FLOOR_1"), no("BULKHEAD"), no("CELLAR"), no("FLOOR_2"), no("BELOW_SLAB")], [])
    assert [m["level"] for m in c["missing"]] == ["CELLAR", "FLOOR_1", "ROOF", "BULKHEAD"]
    assert "Cellar, 1st Floor, Roof and Bulkhead" in c["note"] and all(m["why"] == "no height was read" for m in c["missing"])
    assert M.level_coverage(LV, [{"level": "FLOOR_2"}, {"level": "FLOOR_3"}], [no("ROOF", drawn=True)], [])["missing"] == []


def test_a_missing_floor_gives_the_reason_of_most_of_its_parts():
    refused = [no("FLOOR_3", "drawn broken")] * 2 + [no("FLOOR_3", "a kind that is never drawn")] + [no("FLOOR_3", "the sheet does not register")] * 3
    assert M.level_coverage(LV, [{"level": "FLOOR_2"}], refused, [])["missing"][0]["why"] == "the sheet does not register"
    assert M.level_coverage(LV, [{"level": "FLOOR_2"}], refused + [no("FLOOR_3", "drawn broken", n=9)], [])["missing"][0]["why"] == "drawn broken"


@pytest.mark.parametrize("name, drawn", [("UNIT AREA:", False), ("Area", False), ("NET ROOM AREA :", False), ("LIVING AREA", True), ("BEDROOM #2", True),
                                         ("AREA WAY", True)])
def test_the_heading_of_a_figure_is_not_a_rooms_name(name, drawn):
    from tests.test_plan_model3d import build

    def named(W, S, K, A):
        A[0]["unit"] = None
        A[0]["payload"]["name"] = name
    m = build(mutate=named)
    assert [e["label"] for e in m["elements"] if e["kind"] == "area label"] == ([f"area {name}"] if drawn else [])
    assert not [r for r in m["refused"] if "area" in r["what"]], "nothing is missing"
