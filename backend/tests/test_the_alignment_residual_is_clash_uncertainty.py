"""An S sheet laid over its plan by evidence carries a residual up to about 1.5 inches. An overlap smaller than that is not
a clash the drawings can show: it goes to the list as "check on site", never as a flag."""
import pytest

from lib import plan_align as AL
from lib import plan_clash as C
from tests import test_clash_is_a_list_for_an_engineer as T
from tests import test_clash_pairs_runs_sensitivity as G

#: what plan_align's registration keeps on a row
EVIDENCE = {"usable": True, "proven_by": "evidence", "ratio": 4 / 3, "ratio_from": "both sheets' proven scales", "rotation": 0,
            "holdout_in": 0.0, "scale_check": 0.0002, "evidence": {"kinds": ["columns", "walls"]}, "rms_in": 0.5,
            "max_in": 1.49, "wall_share_best": 0.8, "wall_share_second": 0.3, "wall_check": True}


def run(x_pt):
    """A pipe running along the 9 pt (6 in) shear wall, `x_pt` pt inside its right face."""
    x = 1635.78 - x_pt
    rows = G.srows(reg=EVIDENCE)
    pipe = G.prows([T.pipes([(x, 750.0, x, 790.0, "sanitary")], p_max=0.0, p_rms=0.0)],
                   reg=dict(G.GOOD, rms_in=0.0, max_in=0.0))
    return C.check_gated(rows, pipe, G.pages())


@pytest.mark.parametrize("overlap_in", [0.3, 1.0, 1.4])
def test_an_overlap_smaller_than_the_residual_says_check_on_site(overlap_in):
    res = run(overlap_in * T.PT_IN)
    assert res["summary"]["pairs_refused"] == 0, res["not_checked"]
    assert not res["flags"], res["flags"]
    item = T.one(res["within_tolerance"])
    assert item["residual_in"] == pytest.approx(1.49)
    assert item["overlap_in"] == pytest.approx(overlap_in, abs=0.05)
    words = C.plain_items({"items": [dict(item, status=C.STATUS_WITHIN)]})
    assert words[0][4] == "Probably fine, check on site"


@pytest.mark.parametrize("overlap_in", [1.6, 2.5])
def test_an_overlap_deeper_than_the_residual_is_still_a_flag(overlap_in):
    res = run(overlap_in * T.PT_IN)
    assert res["flags"] and not res["within_tolerance"], res


def test_a_column_residual_is_its_distance_not_one_of_its_axes():
    """1.2 in across and 0.9 in down is 1.5 in out."""
    import numpy as np
    best = {"column_res": np.array([[1.2, 0.9]]), "lines": {a: {"res": np.zeros(0)} for a in ("x", "y")}, "grid_res": []}
    assert AL.worst_in(best) == pytest.approx(1.5)
    best = {"column_res": np.zeros((0, 2)), "lines": {"x": {"res": np.array([1.2])}, "y": {"res": np.array([-0.9])}},
            "grid_res": []}
    assert AL.worst_in(best) == pytest.approx(1.5)
