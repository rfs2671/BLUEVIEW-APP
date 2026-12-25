"""One member in one place is one line: over floors, over the pieces of one pipe, and over the checks. The worst result leads, and a floor whose
overlap is under the line-up error is named "check on site" and never sent to the engineer with the others."""
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lib import plan_clash as C                      # noqa: E402
from lib import plan_clash_concrete as X             # noqa: E402
from lib import plan_clash_more as M                 # noqa: E402

COL = [(94.0, 94.0), (106.0, 94.0), (106.0, 106.0), (94.0, 106.0)]


def one(floor, source, over, err=2.0, at=(100.0, 100.0), element="column", member=(100.0, 100.0), more=()):
    """An item of the concrete check: `over` in into the member, `err` in the line-up error of the floor."""
    flag = over > err
    what = "riser" if source == "riser" else "pipe run"
    return {"id": f"{source}{floor}{over}{at}", "floor": floor, "status": "flag" if flag else "within_tolerance", "track": "filed", "a_sheet_no": f"A-10{floor}.00",
            "evidence": {}, "overlap_in": over, "residual_in": err,
            "_geo": {"source": source, "element": element, "whats": ["sanitary"] if source == "riser" else ["run"], "c": at, "member_c": member, "n": 1,
                     "kinds": ["sanitary"], "riser_pts": [at] if source == "riser" else [], "run_pts": [at] if source == "run" else [], "sides": None,
                     "measures": [{"what": what, "overlap_in": over, "system": "sanitary"}]}}


def merged(*items):
    return X.merge_places(list(items), C.floors_words)


@pytest.mark.parametrize("riser, run", [(5.0, 1.0), (1.0, 5.0), (5.0, 6.0), (1.0, 0.5)])
@pytest.mark.parametrize("away", [0.0, 5.0, 20.0])
def test_a_pipe_that_goes_up_and_a_ceiling_pipe_at_one_column_are_one_line_and_the_worst_leads(riser, run, away):
    out = merged(one("3", "riser", riser), one("3", "run", run, at=(100.0 + away, 100.0)))
    assert len(out) == 1
    assert out[0]["status"] == ("flag" if max(riser, run) > 2.0 else "within_tolerance")


def test_the_two_ends_of_a_long_wall_stay_two_places():
    out = merged(one("3", "riser", 5.0, at=(100.0, 100.0), element="shear_wall", member=(300.0, 100.0)),
                 one("3", "run", 5.0, at=(500.0, 100.0), element="shear_wall", member=(300.0, 100.0)))
    assert len(out) == 2


@pytest.mark.parametrize("n", [2, 3, 6])
def test_the_number_of_lines_does_not_grow_with_equal_floors(n):
    assert len(merged(*[one(str(f), s, 5.0) for f in range(1, n + 1) for s in ("riser", "run")])) == 1


def test_only_the_floors_whose_own_overlap_is_more_than_their_error_go_to_the_engineer():
    out, = merged(one("3", "riser", 7.7, 2.0), one("9", "riser", 0.1, 1.9), one("10", "riser", 0.1, 1.9))
    first = out["story"][0]
    assert out["status"] == "flag" and out["less_certain_floors"] == ["9", "10"]
    assert re.search(r"7\.7 in .*floor 3", first) and "2.0 in" in first               # the overlap and the line-up error side by side
    assert re.search(r"floors 9 and 10 .*0\.1 in.*1\.9 in.*check on site", first)


# ---- the same over every other check

def solids(page, dx, ppi=1.0):
    at = [(0, 0, 20, 20), (200, 0, 16, 30), (430, 10, 24, 12), (90, 300, 14, 40), (333, 280, 30, 18), (500, 410, 12, 12)]
    return [{"track": "filed", "element": "column", "a_sheet": {"page_id": page, "sheet_number": page.upper()}, "scale_pt_per_in": ppi, "level": f"FLOOR_{page[1:]}",
             "polygon_a": [[(x + dx) * ppi, y * ppi], [(x + w + dx) * ppi, y * ppi], [(x + w + dx) * ppi, (y + h) * ppi], [(x + dx) * ppi, (y + h) * ppi]]} for x, y, w, h in at]


def through_the_other_checks(monkeypatch, items, structure, scales):
    monkeypatch.setattr(M, "gather", lambda ctx: [dict(i) for i in items])
    pages = [{"page_id": p, "sheet_title": f"FLOOR {p[1:]} PLAN", "sheet_number": p.upper(), "track": "filed"} for p in scales]
    rows = C.more_checks({}, structure=structure, pages=pages, page_tracks={p: "filed" for p in scales}, scales=scales, by_track=[("filed", pages)])
    return [r for r in rows if r.get("record_type") == "clash_more_item"]


def place(floor, dx, status=M.FLAG, title="A wall closes a door opening", x=150.0, ppi=1.0):
    box = [((x + dx) * ppi, 150 * ppi), ((x + 20 + dx) * ppi, 150 * ppi), ((x + 20 + dx) * ppi, 170 * ppi), ((x + dx) * ppi, 170 * ppi)]
    return M.item(kind="clear_width", key=(floor, x), track="filed", floors=[floor], sheets=[f"A{floor}"], title=title, place="In a door of the corridor",
                  story=["The structural plan draws a wall in this door opening.", "Check on site." if status == M.SITE else "Ask the engineer."], status=status,
                  rank=M.EXIT, crop=M.picture(f"a{floor}", f"A{floor}", (x + dx) * ppi, 150 * ppi, member=box))


@pytest.mark.parametrize("n", [2, 5])
@pytest.mark.parametrize("dx", [0.0, 700.0])
@pytest.mark.parametrize("ppi", [1.0, 0.75])
def test_a_place_drawn_on_n_floors_is_one_line_wherever_each_sheet_puts_the_plan(monkeypatch, n, dx, ppi):
    fl = range(1, n + 1)
    out = through_the_other_checks(monkeypatch, [place(str(f), dx * f, ppi=ppi) for f in fl], [s for f in fl for s in solids(f"a{f}", dx * f, ppi)], {f"a{f}": ppi for f in fl})
    assert len(out) == 1 and out[0]["floors"] == [str(f) for f in fl]
    assert out[0]["place"].count("loor") == 1 and out[0]["floors_text"].lower() in out[0]["place"].lower()


def test_a_floor_the_drawings_do_not_settle_is_named_in_the_line_of_the_engineer(monkeypatch):
    out, = through_the_other_checks(monkeypatch, [place("1", 0), place("2", 0, M.SITE)], solids("a1", 0) + solids("a2", 0), {"a1": 1.0, "a2": 1.0})
    assert out["status"] == M.FLAG and out["less_certain_floors"] == ["2"]
    assert "floor 1" in out["story"][-1] and "floor 2" in out["story"][-1] and "check on site" in out["story"][-1]


def test_two_spots_of_one_floor_and_plans_nothing_lays_over_each_other_stay_apart(monkeypatch):
    sc = {"a1": 1.0, "a2": 1.0}
    assert len(through_the_other_checks(monkeypatch, [place("1", 0), place("1", 0, x=300.0)], solids("a1", 0) + solids("a2", 0), sc)) == 2
    assert len(through_the_other_checks(monkeypatch, [place("1", 0), place("2", 0, x=300.0)], solids("a1", 0) + solids("a2", 0), sc)) == 2
    assert len(through_the_other_checks(monkeypatch, [place("1", 0), place("2", 0)], solids("a1", 0), sc)) == 2


def test_other_numbers_on_another_floor_are_said_in_the_line(monkeypatch):
    out, = through_the_other_checks(monkeypatch, [place("1", 0, title="A wall narrows the corridor to about 4 ft 2 in"), place("2", 0, title="A wall narrows the corridor to about 5 ft 6 in")],
                                    solids("a1", 0) + solids("a2", 0), {"a1": 1.0, "a2": 1.0})
    assert any("5 ft 6 in" in d["value"] for d in out["detail"]) or "5 ft 6 in" in out["title"]


# ---- buildings of two or three columns and walls: too few for a measured line-up, enough to know one place again

def _s(x, y, w=12.0, h=600.0, el="shear_wall"):
    return el, (x, y), (w, h)


@pytest.mark.parametrize("dx, dy", [(0.0, 0.0), (-38.0, 8.0), (400.0, -250.0)])
@pytest.mark.parametrize("walls", [[_s(0, 0), _s(291, 0)], [_s(0, 0), _s(291, 0), _s(150, 100, 24, 24, "column")], [_s(0, 0), _s(200, 310, 400, 12)]])
def test_two_plans_of_a_few_walls_are_one_building_when_every_wall_agrees(walls, dx, dy):
    from lib import plan_clash_one_line as L
    other = [(e, (x + dx, y + dy), s) for e, (x, y), s in walls] + [("slab_opening", (77.0, 5.0), (30.0, 30.0))]
    got = L._few(walls, other)
    assert abs(got["dx"] - dx) < 1 and abs(got["dy"] - dy) < 1
    back = L._few(other, walls)
    assert abs(back["dx"] + dx) < 1 and abs(back["dy"] + dy) < 1


@pytest.mark.parametrize("a, b", [
    ([_s(0, 0)], [_s(50, 0)]),                                                      # one wall agrees with anything
    ([_s(0, 0), _s(291, 0)], [_s(0, 0), _s(350, 0)]),                               # the second wall stands elsewhere
    ([_s(0, 0), _s(291, 0)], [_s(0, 0, 12, 300), _s(291, 0, 12, 300)]),             # walls of another length
    ([_s(0, 0), _s(200, 0), _s(400, 0)], [_s(0, 0), _s(200, 0)]),                   # evenly spaced: one bay over fits as well
])
def test_a_few_walls_that_do_not_settle_it_join_nothing(a, b):
    from lib import plan_clash_one_line as L
    assert L._few(a, b) is None and L._few(b, a) is None


def test_a_wall_of_a_two_wall_building_is_one_line_over_its_floors(monkeypatch):
    walls = lambda p, dx: [dict(solids(p, dx)[0], element="shear_wall", polygon_a=[[x + dx, 0.0], [x + 12 + dx, 0.0], [x + 12 + dx, 600.0], [x + dx, 600.0]]) for x in (144, 500)]    # noqa: E731
    items = [place("1", 0.0, x=150.0), place("2", 60.0, x=150.0), place("1", 0.0, x=506.0), place("2", 60.0, x=506.0)]
    pages = [i["crop"]["page_id"] for i in items]
    out = through_the_other_checks(monkeypatch, items, walls(pages[0], 0.0) + walls(pages[1], 60.0), {p: 1.0 for p in pages})
    assert sorted(tuple(i["floors"]) for i in out) == [("1", "2"), ("1", "2")]


# ---- the concrete checks: sheets that put the same plan in different places on the paper

@pytest.mark.parametrize("dx, dy", [(0.0, 0.0), (58.0, 26.0), (-700.0, 90.0)])
@pytest.mark.parametrize("ppi2", [1.0, 1.5])
def test_a_pipe_in_one_wall_is_one_line_wherever_each_sheet_puts_the_plan(dx, dy, ppi2):
    from lib import plan_clash_one_line as L

    def shown(page, floor, sx, sy, ppi):
        i = {"track": "filed", "concrete": True, "a_sheet": {"page_id": page}, "scale_pt_per_in": ppi}
        o = one(floor, "riser", 5.0, at=((206.0 + sx) * ppi, (15.0 + sy) * ppi), element="shear_wall", member=((208.0 + sx) * ppi, (15.0 + sy) * ppi))
        o["_geo"]["ppi"] = ppi
        return i, o

    def moved(page, sx, sy, ppi):
        return [dict(s, a_sheet={"page_id": page}, scale_pt_per_in=ppi, polygon_a=[[(x + sx) * ppi, (y + sy) * ppi] for x, y in s["polygon_a"]]) for s in solids(page, 0.0)]
    pairs = [shown("a1", "1", 0.0, 0.0, 1.0), shown("a2", "2", dx, dy, ppi2)]
    L.lay_floors([p[0] for p in pairs], L.Frame(moved("a1", 0, 0, 1.0) + moved("a2", dx, dy, ppi2), {"a1": 1.0, "a2": ppi2}))
    for raw, o in pairs:
        assert raw["laid"][2] == pairs[0][0]["laid"][2]
        o["_geo"]["laid"] = raw["laid"]
    assert len(merged(*[o for _raw, o in pairs])) == 1


def test_two_walls_at_one_place_of_the_paper_are_two_lines_when_the_sheets_are_shifted():
    """The second sheet puts the plan 80 in to the right: what stands at the same place of the paper is another wall."""
    from lib import plan_clash_one_line as L
    a, b = one("1", "riser", 5.0, element="shear_wall"), one("2", "riser", 5.0, element="shear_wall")
    raw = [{"track": "filed", "a_sheet": {"page_id": p}, "scale_pt_per_in": 1.0} for p in ("a1", "a2")]
    L.lay_floors(raw, L.Frame(solids("a1", 0.0) + solids("a2", 80.0), {"a1": 1.0, "a2": 1.0}))
    for o, r in zip((a, b), raw):
        o["_geo"].update(ppi=1.0, laid=r["laid"])
    assert len(merged(a, b)) == 2


def test_the_stored_items_carry_where_their_floor_lies(monkeypatch):
    monkeypatch.setattr(M, "gather", lambda ctx: [])
    flags = [{"track": "filed", "concrete": True, "a_sheet": {"page_id": p}, "scale_pt_per_in": 1.0, "floor": p[1:]} for p in ("a1", "a2")]
    C.more_checks({"flags": flags}, structure=solids("a1", 0.0) + solids("a2", 60.0), scales={"a1": 1.0, "a2": 1.0}, page_tracks={"a1": "filed", "a2": "filed"})
    assert abs(flags[0]["laid"][0] - flags[1]["laid"][0]) == 60.0 and flags[0]["laid"][2] == flags[1]["laid"][2]


def test_a_joined_line_names_the_pipes_of_every_floor(monkeypatch):
    a, b = dict(place("1", 0), tag="S-1, S-2"), dict(place("2", 0), tag="S-2, S-9")
    out, = through_the_other_checks(monkeypatch, [a, b], solids("a1", 0) + solids("a2", 0), {"a1": 1.0, "a2": 1.0})
    assert out["tag"] == "S-1, S-2, S-9"
