"""One sheet or one stage of the equipment count that cannot be read costs that sheet or that stage, never the plan check: the clash list needs none of it."""
import re
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from lib import plan_derive as D, plan_glyph_pass as G, plan_takeoff as T


class Page:
    rotation = 90
    width, height = 1000.0, 800.0
    drawings = []

    def __init__(self, words=(), directed=()):
        self.words, self.directed_words = list(words), list(directed)


SCHED = [{"name": "EXHAUST FAN SCHEDULE", "tier": "ocr_grid_cell", "sheet_number": "M-200.00",
          "columns": [{"header": "TAG", "role": "identifier"}], "rows": [["EF-1"]]}]


def page(num, title, disc, i):
    return {"project_id": "p", "page_id": f"x{i}", "file_id": "f", "file_name": "f.pdf", "page_number": i, "sheet_number": num, "sheet_title": title,
            "discipline": disc, "drawing_track": "filed"}


def run(sweep=None, build=None, units=None, pages=None, **more):
    pages = pages or [page("A-101.00", "SECOND FLOOR PLAN", "AR", 1), page("M-101.00", "SECOND FLOOR HVAC PLAN", "ME", 2),
                      page("A-102.00", "THIRD FLOOR PLAN", "AR", 3), page("M-102.00", "THIRD FLOOR HVAC PLAN", "ME", 4)]
    sheet = {"segs": [], "words": [], "corners": np.zeros((1, 2))}
    ps = [patch("lib.plan_takeoff.sweep", side_effect=sweep or (lambda *a, **k: [])),
          patch("lib.plan_sheet.load_sheet", return_value=sheet),
          patch("lib.plan_space.build_space", side_effect=build or (lambda *a, **k: {"units": {}, "lo": (0, 0), "cell_pt": 1.0, "refused": [], "tags": {}})),
          patch.object(D, "unit_tags", return_value=units or {"tags": None, "why": "names no apartments"}),
          patch("lib.plan_takeoff.run_takeoff", return_value={"rows": [], "total": 0, "labels_by_tag": {}})]
    ps += [patch.object(G, k, side_effect=v) for k, v in more.items()]
    for p in ps:
        p.start()
    try:
        return G.run_pass(pages, lambda p: Page(), SCHED, [])
    finally:
        for p in ps:
            p.stop()


def refusals(out):
    return {r["sheet_number"]: r["payload"]["refusal"] for r in out["rows"] if r["payload"].get("refusal")}


@pytest.mark.parametrize("bad", [{1}, {2}, {1, 2}])
@pytest.mark.parametrize("err", [ValueError("sweep: page rotation 90 - the reads do not land"), RuntimeError("x"), MemoryError()])
def test_a_mechanical_sheet_that_cannot_be_read_is_refused_and_the_others_are_counted(bad, err):
    calls = []

    def sweep(*a, **k):
        calls.append(1)
        if len(calls) in bad:
            raise err
        return []
    out = run(sweep)
    got = refusals(out)
    names = {1: "M-101.00", 2: "M-102.00"}
    assert {names[b] for b in bad} <= set(got)
    for b in bad:
        why = got[names[b]]
        assert why and not re.search(r"Error|sweep|rotation|None", why)
        assert [names[b], why, D.ROLE_MECHANICAL] in out["summary"]["refused_sheets"]
    rows = [r for r in out["rows"] if r["sheet_number"] in {names[b] for b in bad}]
    assert all(r["payload"]["role"] == D.ROLE_MECHANICAL for r in rows)        # a building total waits for it


def test_a_plan_with_no_room_map_is_refused_alone():
    def build(*a, **k):
        raise ValueError("no wall types found in the sheet legend")
    out = run(build=build, units={"tags": {"2A": (1, 1)}, "why": None})
    assert [f["mech"] for f in out["summary"]["floors"]] == ["M-101.00", "M-102.00"]
    assert all("wall" in f["why"] and "Error" not in f["why"] for f in out["summary"]["floors"])


@pytest.mark.parametrize("stage", ["seed_from_stairs", "floor_area_rows", "floor_wall_rows", "assign_voids"])
def test_a_stage_that_fails_costs_that_stage(stage):
    def boom(*a, **k):
        raise RuntimeError("x")
    out = run(**{stage: boom})
    assert len(out["summary"]["failed_steps"]) == 1 and len(out["summary"]["floors"]) == 2


@pytest.mark.parametrize("title", ["PARTITION TYPES", "GENERAL NOTES", "WALL TYPES & DETAILS"])
def test_the_wall_legend_is_looked_for_in_the_whole_set(title):
    legend = [(t, i * 10.0, 5.0) for i, t in enumerate(['8"', "CMU", "WALL", '12"', "CONCRETE", "WALL"])]
    pages = [page("A-101.00", "SECOND FLOOR PLAN", "AR", 1), page("A-010.00", title, "AR", 2), page("S-010.00", "NOTES", "ST", 3)]
    words = {"x2": legend, "x3": [('30"', 0, 0), ("CONCRETE", 10, 0)]}
    assert G.set_wall_legend(pages, lambda p: Page(words.get(p["page_id"], []))) == 12.0
    assert G.set_wall_legend(pages[:1], lambda p: Page()) is None


def test_a_plan_without_a_legend_is_read_with_the_sets():
    seen = []

    def build(pg, tags, widest, sheet, *a):
        seen.append(sheet.get("legend_wall_in"))
        if not sheet.get("legend_wall_in"):
            raise ValueError("no wall types found in the sheet legend")
        return {"units": {}, "lo": (0, 0), "cell_pt": 1.0, "refused": [], "tags": {}}
    with patch.object(G, "set_wall_legend", return_value=12.0, create=True):
        out = run(build=build, units={"tags": {"2A": (1, 1)}, "why": None})
    assert 12.0 in seen and all("why" not in f for f in out["summary"]["floors"])


def reads(words, off=0):
    return [(w, x + off, y, (x + off - 5, y - 5, x + off + 5, y + 5)) for w, x, y, _d in words]


@pytest.mark.parametrize("n, off, plain", [(1, 0, "too few words"), (12, 300, "do not land")])
def test_too_few_words_and_words_in_the_wrong_place_are_two_reasons(n, off, plain):
    words = [(f"BEDROOM{chr(65 + i)}", 50.0 + 60 * i, 100.0, "ltr") for i in range(n)]
    pg = Page(directed=words)
    ok, why = T.frame_check(pg, reads(words, off))
    assert not ok

    class Img:
        def getextrema(self):
            return [(255, 255)]
    pg.render = lambda *a, **k: Img()
    with patch.object(T, "frame_check", return_value=(ok, why)):
        with pytest.raises(ValueError) as e:
            T.sweep(pg, np.zeros((1, 4)))
    assert plain in e.value.plain


def test_the_plan_check_survives_a_count_that_stops():
    src = Path(__file__).resolve().parents[1].joinpath("server.py").read_text(encoding="utf-8")
    at = src.index("await asyncio.to_thread(run_pass, pages, open_page, schedules")
    # all that is done about a count that stopped, up to where the reading goes on with its rows
    before, after = src[at - 400:at], src[at:src.index('rows += out["rows"]', at)]
    assert re.search(r"try:\s+out = $", before) and "except Exception" in after and "sheet_refusal(" in after
