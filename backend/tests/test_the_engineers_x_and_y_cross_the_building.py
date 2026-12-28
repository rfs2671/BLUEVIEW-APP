"""A framing plan with an X and Y zero point and no lettered grid: its X and Y stand on the sleeve drawing as grid lines right across the building."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import plan_sleeve_dxf as X  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from test_sleeve_shop_drawing_places import PPI, build, riser  # noqa: E402


def floor(y_up=True):
    zero = [10 * PPI, (300 if y_up else 5) * PPI]
    g = {"S2": {"status": "none_printed", "why": "no bubbles", "lines": [], "datum": {"at_pt": zero, "columns": 9, "of": 10, "names": "centre", "y_up": y_up, "ppi": PPI}}}
    return build([riser("2", "S-1", "sanitary", 230, 251, '4" UP&DN'), riser("2", "S-2", "sanitary", 560, 40, '4" UP&DN')], grids=g)["2"]


@pytest.mark.parametrize("y_up", [True, False])
def test_a_line_every_ten_feet_from_the_zero_point_to_the_far_side(y_up):
    d = floor(y_up)
    plan, _notes = H.plan_alone(d)
    z = d["grids"]["datum"]
    ox, oy = plan.at(z["at_pt"])
    lines = plan.datum_lines(z)
    xs = [(a[0], n) for (a, b), n in lines if n.startswith("X")]
    ys = [(a[1], n) for (a, b), n in lines if n.startswith("Y")]
    assert xs[0] == (pytest.approx(ox), "X 0'-0\"") and ys[0] == (pytest.approx(oy), "Y 0'-0\"")
    step = 120 * plan.ppi
    for got, way in ((xs, 1), (ys, -1 if y_up else 1)):
        zero = got[0][0]
        for k, (v, n) in enumerate(got):
            assert v == pytest.approx(zero + way * k * step) and n.endswith(f" {10 * k}'-0\"")
    x0, y0, x1, y1 = plan.on
    assert xs[-1][0] + step > x1 + 6 and (ys[-1][0] - step < y0 - 6 if y_up else ys[-1][0] + step > y1 + 6)       # to the far side, and no line short of it
    for (a, b), n in lines:
        if n.startswith("X"):
            assert a[0] == b[0] and min(a[1], b[1]) <= y0 and max(a[1], b[1]) >= y1
        else:
            assert a[1] == b[1] and min(a[0], b[0]) <= x0 and max(a[0], b[0]) >= x1


def test_a_sleeve_stands_as_far_from_a_line_as_its_dimension_says():
    d = floor()
    plan, _notes = H.plan_alone(d)
    s = next(s for s in d["sleeves"] if s["tag"] == "S-1")
    assert (s["dims"]["x"]["text"], s["dims"]["y"]["text"]) == ("X 18'-4\"", "Y 4'-1\"")
    at = {n: a for (a, _b), n in plan.datum_lines(d["grids"]["datum"])}
    x, y = plan.at(s["at_pt"])
    assert (x - at["X 10'-0\""][0]) / plan.ppi == pytest.approx(100, abs=0.5)
    assert (at["Y 0'-0\""][1] - y) / plan.ppi == pytest.approx(49, abs=0.5)


def test_the_cad_file_has_the_same_lines_by_name():
    d = floor()
    plan, _notes = H.plan_alone(d)
    cad = X.dxf(d).decode("ascii")
    names = [n for _l, n in plan.datum_lines(d["grids"]["datum"])]
    assert len(names) > 6 and all(n in cad for n in names)
