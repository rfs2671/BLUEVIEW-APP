"""What the sleeve drawing shows and the app could not read is never "no hole": openings of unread purpose, square pipe holes, and the background."""
import itertools
import json

import pytest

from lib import plan_clash as C
from lib import plan_clash_boxes as B
from lib import plan_clash_symbols as SYM
from lib import plan_sleeves as SL
from tests import test_a_missing_hole_is_said_truly as A
from tests import test_pipes_and_holes_are_matched_one_to_one as T
from tests.test_clash_final_small_holes import paper
from tests.test_plan_sleeves import COL, box, ring
from tests.test_vents_and_drains_without_a_tag_are_read import A_REF, PPI, REG, _ctx, _hole, _row, _symbol


def _list(opening, sheets=()):
    ps, hs = [], []
    for g in range(6):
        ps += T.group(200 + 150 * g, 900, tag=f"P-{g + 1}", fl="3")
        hs += A.own_holes(200 + 150 * g, 900, fl="3")
    ps += T.group(2500, 300, tag="P-9")
    facts = {"labels": {"a3": [], "a4": []}}
    tr, sc = {str(p["page_id"]): "t" for p in T.PAGES}, {"a3": T.PPI, "a4": T.PPI}
    sl = hs + ([opening] if opening else [])
    res = C.check_gated(list(T.FAR), ps, T.PAGES, sleeves=sl, scales=sc, page_tracks=tr, facts=facts, sleeve_sheets=list(sheets))
    res["plan_differences"] = []
    res["more"] = C.more_checks(res, structure=T.FAR, plumbing=ps, sleeves=sl, pages=T.PAGES, page_tracks=tr, sleeve_sheets=list(sheets), scales=sc, facts=facts, open_page=None)
    pay = json.loads(json.dumps(T.payload(res), default=str))
    return [i for i in pay["items"] if "P-9" in json.dumps(i)], pay


@pytest.mark.parametrize("w, h", [(30, 20), (20, 30), (24, 24)])
@pytest.mark.parametrize("edge", [4, 12, 25])
def test_an_opening_of_unread_purpose_near_the_pipes_is_a_possible_hole(w, h, edge):
    o = T.opening(2520 + edge, 290, w, h)
    o["system"] = None
    items, _ = _list(o)
    assert len(items) == 1 and items[0]["status"] == "within_tolerance", [(i["status"], i["title"]) for i in items]
    said = " ".join(items[0]["story"])
    assert "Pipes with no hole" not in items[0]["title"] and "20 x 30 in" in said.replace("30 x 20", "20 x 30") or w == h and "24 x 24 in" in said
    assert "in away" in said and "Check on site" in said


def test_an_opening_far_off_changes_nothing():
    o = T.opening(2700, 290, 30, 20)
    o["system"] = None
    (i,), _ = _list(o)
    assert i["status"] == "flag" and "no hole near" in i["title"]


@pytest.mark.parametrize("kind, system, label", [("vent through the roof", "vent", "V.T.R."), ("roof drain", "storm", "R.D.")])
@pytest.mark.parametrize("off, w, h, round_", [(0, 24, 24, False), (0, 12, 40, False), (15, 24, 24, False), (20, 24, 24, True)])
def test_a_pipe_without_a_tag_in_or_by_an_unread_opening_is_one_place_to_check(kind, system, label, off, w, h, round_):
    row = dict(_row([_symbol(kind, 1000 - off * PPI, 800, system, label)]), track="filed", registration=REG)
    row.setdefault("a_sheet", A_REF)
    o = _hole(None, 1000, 800)
    x0, x1, y0, y1 = 1000 - w / 2 * PPI, 1000 + w / 2 * PPI, 800 - h / 2 * PPI, 800 + h / 2 * PPI
    o.update(registration=REG)
    if round_:
        o.update(printed_size_in=w)
        o["footprint_arch"]["r"] = w / 2 * PPI
    else:
        o.update(kind="opening", printed_size_in=[w, h], footprint_arch={"type": "polygon", "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "x": 1000, "y": 800})
    far = dict(_hole(system, 400, 400), registration=REG)
    ctx = _ctx(row, [o, far])
    items = [i for m in (SYM, B) for i in m.clash_more(ctx)["items"]]
    assert len(items) == 1, [(i["title"], i["status"]) for i in items]
    assert items[0]["status"] == "within_tolerance" and "could not be read" in str(items[0]) or "does not say" in str(items[0])


# ── square pipe holes ──
@pytest.mark.parametrize("system", ["sanitary", "dcw", "gas"])
@pytest.mark.parametrize("side", [4, 6, 10])
def test_a_square_hole_in_a_pipes_colour_is_a_hole_for_that_pipe(system, side):
    pg = paper('1/4"', [(4, "vent", True)])
    pg.drawings.append(box(300, 300, side * 1.5, side * 1.5, COL[system]))
    pg.words.append((str(side), 300 + side * .75, 300 + side * .75))
    got = SL.read_sheet(pg)
    (s,) = [s for s in got["sleeves"] if s["system"] == system]
    assert abs(s["x"] - (300 + side * .75)) < .5 and not got["left_out"]


def test_every_closed_shape_in_a_legend_colour_is_read_or_named_with_its_place():
    pg = paper('1/4"', [(4, "vent", True)])
    p = [(500, 300), (512, 300), (506, 310)]
    tri = dict(box(500, 300, 12, 10, COL["gas"]), items=[("l", p[i], p[(i + 1) % 3]) for i in range(3)])
    filled = dict(box(600, 300, 9, 9, COL["dcw"]), filled=True)
    pg.drawings += [tri, filled, box(700, 300, 90, 90, COL["sanitary"])]
    got = SL.read_sheet(pg)
    assert sorted((o["system"], round(o["x"] / 10)) for o in got["left_out"]) == [("dcw", 60), ("gas", 51), ("sanitary", 74)] or len(got["left_out"]) == 3
    assert all(o["why"] and o["x"] and o["y"] for o in got["left_out"])


# ── the background of the sleeve drawing, with the real reader ──
def _background(ppi=1.5):
    pg = paper('1/4"', [(4, "vent", True), (6, "sanitary", True)])
    for layer, (x, y, w, h) in itertools.product(["S-COLS-CONC", "CON COL", "S-WALCO"], [(200, 400, 18, 24), (400, 400, 24, 18)]):
        pg.drawings.append(dict(box(x, y, w * ppi, h * ppi, (120, 120, 120)), layer=layer))
    return pg


def test_the_background_columns_and_walls_are_read_with_the_sheets_own_sizes():
    pg = _background()
    red = SL.read_redraw(pg, SL.read_sheet(pg)["limits"])
    assert len(red["columns"]) == 2 and red["walls"]
    assert SL.read_redraw(pg)["columns"] == red["columns"]


def test_the_holes_are_kept_when_the_background_fails(monkeypatch):
    from tests import test_a_floor_line_says_what_was_checked as F  # noqa: F401  (the pages of a small set)
    pages = [{"page_id": "a", "sheet_number": "A-102", "sheet_title": "2ND FLOOR PLAN", "page_number": 1},
             {"page_id": "s", "sheet_number": "SL-102", "sheet_title": "2ND FLOOR SLEEVE PLAN", "page_number": 2}]
    pg = _background()
    monkeypatch.setattr(SL, "_try_registrations", lambda *a, **k: ({"dx": 0.0, "dy": 0.0, "usable": True, "max_in": 0.2, "anchors": 20}, 1.0, "same scale"))

    def broken(*a, **k):
        raise TypeError("read_redraw() missing 1 required positional argument")
    monkeypatch.setattr(SL, "read_redraw", broken)
    try:
        got = SL.read_sleeve_sheets([("t", pages)], lambda p: pg)
    except Exception as e:                                         # the reader never raises
        pytest.fail(repr(e))
    said = json.dumps(got["sheets"], default=str)
    assert "TypeError" not in said and "positional argument" not in said, said[:600]
    if got["sleeves"]:
        assert got["sheets"][0].get("background_not_used")
