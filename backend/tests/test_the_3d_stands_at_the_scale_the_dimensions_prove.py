"""A plan with no wall and no stair read on it is still measured by its own dimensions: the 3D building takes the scale
they prove for the whole sheet, says that is where it comes from, and stays refused when they prove none or two."""
import copy
import os
import random
import sys
from fractions import Fraction
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import plan_align as AL  # noqa: E402
from lib import plan_model3d as M  # noqa: E402
from lib import plan_scale as SC  # noqa: E402
from lib import plan_sheet as PS  # noqa: E402
import _generated_plan_set as gen  # noqa: E402
import test_plan_model3d as T  # noqa: E402

AREAS = [T.area(1, "FLOOR_1", (500, 500, 560, 520)), T.area(2, "FLOOR_2", (518, 491, 578, 511))]
STAIRS = [T.stair_row("FLOOR_1", T.L_STAIR_F1), T.stair_row("FLOOR_2", T.L_STAIR_F2)]


def regs(**proven):
    out = copy.deepcopy(T.REGS)
    for r in out:
        got = proven.get(r["page_id"])
        if got:
            r["proven_pt_per_in"] = got
    return out


def test_the_dimensions_of_the_plan_give_the_building_its_size():
    m = T.layerless([], AREAS, regs(p1=1.5, p2=1.5))
    assert m["status"] == "ready", m["reason"]
    assert (m["scale"]["pt_per_ft"], m["scale"]["source"], m["scale"]["text"]) == (18.0, "dimensions", '1/4" = 1\'-0"')
    assert m["counts"].get("area label") == 2
    said = M.scale_sentence(m["scale"])
    assert "own dimensions prove" in said and "scale printed on" not in said


def test_a_scale_the_sheet_prints_is_said_to_be_printed():
    r = regs(p1=1.5, p2=1.5)
    for one in r:
        one["proven_scale_from"] = "title block"
    said = M.scale_sentence(T.layerless([], AREAS, r)["scale"])
    assert "scale printed on" in said and "own dimensions agree" in said


def test_every_floor_is_inside_the_ground_its_pictures_cover():
    far = [AREAS[0], T.area(2, "FLOOR_2", (1518, 491, 1578, 511))]          # an upper floor reaching past the lowest one
    g = T.layerless([], far, regs(p1=1.5, p2=1.5))["plan_ft"]
    assert g["x1"] - g["x0"] >= (1560 - 500) / 18.0 - 0.01


def test_nothing_proven_is_still_no_scale():
    m = T.layerless([], AREAS)
    assert m["status"] == "refused" and "own dimensions prove a scale" in m["reason"]


@pytest.mark.parametrize("p2, why", [(None, "prints no single scale"), (0.75, "is not the base plan's")])
def test_a_floor_not_proven_at_the_same_scale_is_not_drawn(p2, why):
    m = T.layerless([], AREAS, regs(p1=1.5, p2=p2))
    assert m["counts"].get("area label") == 1
    assert why in " ".join(r["why"] for r in m["refused_detail"])


def test_a_scale_read_with_the_stairs_or_the_walls_is_never_replaced():
    m = T.layerless(STAIRS, AREAS, regs(p1=1.5, p2=1.5))
    assert (m["scale"]["source"], m["scale"]["pt_per_ft"]) == ("stairs", 13.5)
    W, S, K, A = T.rows()
    a, b = (M.build_track("filed", wall_rows=W, structure_rows=S, stack_rows=K, area_rows=A, level_record=T.LEVELS, registrations=r)
            for r in (T.REGS, regs(p1=0.75, p2=0.75, p3=0.75)))
    assert a["scale"] == b["scale"] and a["counts"] == b["counts"]


def test_two_scales_beside_the_stairs_are_not_settled_by_the_dimensions():
    two = STAIRS + [T.stair_row("FLOOR_1", (700, 300, 740, 340), scale_text='1/4" = 1\'-0"')]
    assert T.layerless(two, AREAS, regs(p1=1.5, p2=1.5))["status"] == "refused"


def _sheet(n, where="none", paper=Fraction(1, 4)):
    return gen.scale_sheet(random.Random(7), paper=paper, plot_error=0.0, where=where, n_dims=n, style="slash", extension=True).page


def test_the_step_keeps_the_scale_each_plan_proves(monkeypatch):
    pages = {"1": _sheet(40), "2": _sheet(12)}
    for pg in pages.values():
        monkeypatch.setattr(pg, "close", lambda: None, raising=False)
    monkeypatch.setattr(PS, "load_sheet", lambda op: {})
    monkeypatch.setattr(AL, "checked_shift", lambda a, b, **kw: {"usable": True, "dx": 0.0, "dy": 0.0})
    rows = [{"record_type": "wall", "page_id": n, "file_id": "f", "file_name": "s.pdf", "page_number": int(n), "sheet_number": f"A-{n}",
             "sheet_title": t, "payload": {"kind": "wall", "track": "filed", "floor": lv}}
            for n, t, lv in (("1", "1ST FLOOR PLAN", "FLOOR_1"), ("2", "2ND FLOOR PLAN", "FLOOR_2"))]
    by = {r["page_id"]: r for r in M.registration_rows(rows, lambda pg: pages[pg["page_id"]], project_id="p", company_id="c")}
    assert by["1"]["proven_pt_per_in"] == 1.5 and "proven_pt_per_in" not in by["2"]


def _views(*of):
    return SimpleNamespace(viewports=[SimpleNamespace(drawing_bbox=(0.0, 0.0, 100.0, h), verified=ok, pt_per_in=ppi, scale_from="title bar")
                                      for h, ok, ppi in of])


@pytest.mark.parametrize("views, got", [
    ([(100, True, 1.5)], 1.5), ([(100, True, 1.5), (30, True, 1.5)], 1.5), ([(100, True, 1.5), (30, False, None)], 1.5),
    ([(100, True, 1.5), (100, True, 1.5)], None), ([(100, True, 1.5), (60, True, 1.5)], None),       # two floors on one sheet
    ([(100, True, 1.5), (60, False, None)], None), ([(100, False, None), (90, True, 1.5)], None),
    ([(100, True, 1.5), (30, True, 0.75)], None), ([(100, False, None)], None), ([], None)])
def test_only_a_sheet_that_draws_one_plan_gives_the_building_its_scale(views, got):
    said = SC.one_plan_scale(_views(*views))
    assert (said and said[0]) == got


def test_a_page_that_cannot_be_read_proves_nothing():
    class Broken:
        @property
        def directed_word_boxes(self):
            raise RuntimeError("damaged")
    assert AL.one_plan_scale(Broken()) is None
