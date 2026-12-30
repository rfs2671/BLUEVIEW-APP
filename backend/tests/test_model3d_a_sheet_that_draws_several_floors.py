"""TWO FLOORS ON ONE SHEET, IN THE 3D. An office draws the 1st floor's plan over the 2nd floor's on one sheet. Both plans stand on one page,
so the 3D gave them one place, and the 2nd floor stood beside the 1st as far as the two plans are apart on the paper. Each plan of a sheet has a
place of its own (lib.plan_model3d_views), proven by the line-up every other plan is proven by; one that nothing proves stands clear of the
building and says so. Made-up drawings only."""
import random

import fitz
import pytest

from lib import plan_model3d as M
from lib import plan_model3d_views as V
from lib.plan_page import PlanPage

PPF = 18.0                                       # 1/4" = 1'-0"
AT = {"1": (300.0, 200.0), "2": (420.0, 1000.0), "3": (300.0, 200.0), "4": (330.0, 1010.0)}          # where each plan's corner stands on its sheet
WORDS = {"1": "FIRST", "2": "SECOND", "3": "THIRD", "4": "FOURTH"}
W, H = 900.0, 540.0                              # 50 x 30 ft
LEVELS = {"record_type": "levels", "sheet_number": "A-900", "file_name": "set.pdf", "payload": {"why": None, "levels": [
    {"name": "FIRST FLOOR", "token": "FLOOR_1", "elevation_ft": 100.0}, {"name": "SECOND FLOOR", "token": "FLOOR_2", "elevation_ft": 110.0},
    {"name": "THIRD FLOOR", "token": "FLOOR_3", "elevation_ft": 120.0}, {"name": "FOURTH FLOOR", "token": "FLOOR_4", "elevation_ft": 130.0},
    {"name": "ROOF", "token": "ROOF", "elevation_ft": 140.0}]}}


def walls_of(floor, other_building=False):
    """The walls of one floor from its own corner: the outside and the core as on every floor, its own rooms as on none."""
    r = random.Random(int(floor) + 7)
    t = 9.0
    if other_building:                           # nothing of it stands where the other floors have it
        r = random.Random(99)
        out = [(0, 0, 640, 5), (0, 400, 640, 405), (0, 0, 5, 405), (635, 0, 640, 405)]
        for _ in range(26):
            x, y, n = r.uniform(0, 400), r.uniform(0, 280), r.uniform(40, 200)
            out.append((x, y, x + n, y + 5) if r.random() < 0.5 else (x, y, x + 5, y + n * 0.6))
        return out
    out = [(0, 0, W, t), (0, H - t, W, H), (0, t, t, H - t), (W - t, t, W, H - t)]
    core = random.Random(3)
    for _ in range(9):
        x, y, n = core.uniform(330, 520), core.uniform(140, 330), core.uniform(40, 110)
        out += [(x, y, x + n, y + 6), (x, y, x + 6, y + n * 0.8)]
    for _ in range(5):
        x, y, n = r.uniform(30, 780), r.uniform(30, 420), r.uniform(50, 100)
        out.append((x, y, x + n, y + 5))
    return out


def sheet(path, floors, odd=()):
    doc = fitz.open()
    page = doc.new_page(width=1728, height=2160)
    page.draw_rect(fitz.Rect(40, 40, 1688, 2120), color=(0, 0, 0), width=2)
    for f in floors:
        ox, oy = AT[f]
        for x0, y0, x1, y1 in walls_of(f, f in odd):
            page.draw_rect(fitz.Rect(ox + x0, oy + y0, ox + x1, oy + y1), color=(0, 0, 0), width=1.2)
        page.draw_line((ox, oy - 30), (ox + W, oy - 30), color=(0, 0, 0), width=0.4)               # its outside dimension proves its scale
        for x in (ox, ox + W):
            page.draw_line((x, oy - 38), (x, oy - 4), color=(0, 0, 0), width=0.4)
            page.draw_line((x - 4, oy - 26), (x + 4, oy - 34), color=(0, 0, 0), width=1.0)
        page.insert_text((ox + W / 2 - 14, oy - 33), "50'-0\"", fontsize=9)
        page.draw_line((ox, oy + H + 62), (ox + 330, oy + H + 62), color=(0, 0, 0), width=1.0)
        page.insert_text((ox + 6, oy + H + 56), f"{WORDS[f]} FLOOR PLAN", fontsize=16)
        page.insert_text((ox + 6, oy + H + 76), "SCALE: 1/4\" = 1'-0\"", fontsize=9)
    doc.save(path)
    doc.close()


def number(page, f, split=True):
    return f"A-10{page}" + (f" [level {f}]" if split else "")


def rows_of(page, floors, odd=(), split=True):
    out = []
    for f in floors:
        ox, oy = AT[f]
        for i, (x0, y0, x1, y1) in enumerate(walls_of(f, f in odd)):
            box = [ox + x0, oy + y0, ox + x1, oy + y1]
            out.append({"_id": f"w{f}-{i}", "record_type": "wall", "status": "untyped", "sheet_number": number(page, f, split), "sheet_title": f"{WORDS[f]} FLOOR PLAN",
                        "page_id": f"page{page}", "file_id": f"file{page}", "file_name": "set.pdf", "page_number": 1,
                        "payload": {"kind": "wall", "track": "filed", "floor": f"FLOOR_{f}", "scale_text": "1/4\" = 1'-0\"", "rect": box, "pieces": [box]}})
        out.append({"_id": f"a{f}", "record_type": "area", "status": "agrees", "unit": f"{f}A", "sheet_number": number(page, f, split), "sheet_title": f"{WORDS[f]} FLOOR PLAN",
                    "page_id": f"page{page}", "file_id": f"file{page}", "file_name": "set.pdf", "page_number": 1,
                    "payload": {"track": "filed", "scope": "apartment", "printed_box": [ox + 100, oy + 60, ox + 150, oy + 75]}})
    return out


def lined_up(tmp_path, sheets, odd=()):
    files, rows = {}, []
    for n, floors in enumerate(sheets, 1):
        files[f"file{n}"] = str(tmp_path / f"s{n}.pdf")
        sheet(files[f"file{n}"], floors, odd)
        rows += rows_of(n, floors, odd)
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    return rows, M.registration_rows(rows, lambda pg: PlanPage(files[pg["file_id"]], int(pg["page_number"]), cache_dir=str(cache)), project_id="p", company_id="c")


def built(rows, regs, **more):
    return M.build_track("filed", wall_rows=[r for r in rows if r["record_type"] == "wall"], structure_rows=[], stack_rows=more.pop("stacks", []),
                         area_rows=[r for r in rows if r["record_type"] == "area"], level_record=LEVELS, registrations=regs, **more)


def spans(model):
    """{floor: (x0, z0, x1, z1)} of its walls in the file, in feet."""
    out = {}
    for n, _m, lo, hi in _nodes(model):
        a = out.setdefault(n, [1e9, 1e9, -1e9, -1e9])
        a[0], a[1], a[2], a[3] = min(a[0], lo[0]), min(a[1], lo[2]), max(a[2], hi[0]), max(a[3], hi[2])
    return {k: tuple(round(v, 1) for v in q) for k, q in out.items()}


def _nodes(model):
    for e in model["solids"]:
        for x0, z0, x1, z1 in model["solids"][e]:
            yield e, None, (x0, 0, z0), (x1, 0, z1)


def test_the_floors_of_one_sheet_stand_over_one_another(tmp_path):
    rows, regs = lined_up(tmp_path, [("1", "2"), ("3", "4")])
    assert {r["sheet_number"]: (r["usable"], round(r["dx"]), round(r["dy"])) for r in regs} == {
        number(1, "1"): (True, 0, 0), number(1, "2"): (True, 120, 800), number(2, "3"): (True, 0, 0), number(2, "4"): (True, 30, 810)}
    m = built(rows, regs)
    assert m["status"] == "ready" and m["alone"] == []
    at = spans(m)
    assert set(at) == {"FLOOR_1", "FLOOR_2", "FLOOR_3", "FLOOR_4"}
    for floor, box in at.items():
        assert all(abs(a - b) <= 0.2 for a, b in zip(box, (0.0, -30.0, 50.0, 0.0))), (floor, box)


def test_a_floor_that_nothing_lines_up_stands_clear_of_the_building_and_says_so(tmp_path):
    rows, regs = lined_up(tmp_path, [("1", "2")], odd=("2",))
    assert {r["sheet_number"]: r["usable"] for r in regs} == {number(1, "1"): True, number(1, "2"): False}
    m = built(rows, regs)
    at = spans(m)
    assert at["FLOOR_1"][2] <= 50.2 and at["FLOOR_2"][0] >= 50.0 + V.CLEAR_FT - 0.2
    assert m["outline_ft"]["x1"] <= 50.2 and m["plan_ft"]["x1"] <= 50.2                     # the building is no wider for it
    (said,) = m["alone"]
    assert said["level"] == "FLOOR_2" and "A-101" in said["why"] and "beside the building" in said["why"] and "Do not measure" in said["why"]
    js, _ = M.read_glb(m["glb"])
    marked = {n["extras"]["level"] for n in js["nodes"] if (n.get("extras") or {}).get("alone")}
    assert marked == {"FLOOR_2"}
    assert M.summary({"filed": m}, "p")["tracks"][0]["alone"] == [dict(r, plain=True) for r in m["alone"]]
    assert "FLOOR_2" not in {p["level"] for p in M.floor_plans(m, "p")}                       # its drawing is not laid under the building


def test_rows_stored_before_each_plan_had_its_place_are_not_shifted_over_the_others():
    rows = rows_of(1, ("1", "2"))
    old = [{"record_type": M.RECORD_REGISTRATION, "track": "filed", "page_id": "page1", "sheet_number": number(1, "1"), "level": "FLOOR_1", "is_base": True, "usable": True,
            "dx": 0.0, "dy": 0.0, "model_version": M.MODEL_VERSION}]
    m = built(rows, old)
    at = spans(m)
    assert set(at) == {"FLOOR_1", "FLOOR_2"} and at["FLOOR_2"][0] >= 50.0 + V.CLEAR_FT - 0.2
    assert "read the plans again" in m["alone"][0]["why"]


def _two(dx=120.0, dy=800.0):
    of = lambda f, **k: {"record_type": M.RECORD_REGISTRATION, "track": "filed", "page_id": "page1", "sheet_number": number(1, f), "level": f"FLOOR_{f}", "usable": True,   # noqa: E731
                         "model_version": M.MODEL_VERSION, **k}
    return [of("1", is_base=True, dx=0.0, dy=0.0), of("2", is_base=False, dx=dx, dy=dy)]


REG = {"dx": 0.0, "dy": 0.0, "usable": True, "anchors": 120, "best_peak_anchors": 100, "second_peak_anchors": 40, "margin": 2.5, "corners_arch": 500, "corners_other": 600,
       "independently_confirmed": True}


def test_a_pipe_and_a_line_name_the_sheet_and_the_floor_and_stand_by_that_floors_plan():
    """What an engineer's sheet draws names the architect's page and its floor, never which plan of the page."""
    pipe = lambda f: {"_id": f"k{f}", "record_type": "stack", "track": "filed", "status": "located", "tag_id": "S-1", "level": f"FLOOR_{f}", "arch_sheet": "A-101", "arch_page_id": "page1",      # noqa: E731
                      "plumbing_sheet": f"P-{f}", "plumbing_page_id": f"pl{f}", "registration": dict(REG), "a_sheet": {"page_id": "page1", "sheet_number": "A-101", "sheet_title": "FIRST AND SECOND FLOOR PLANS"},
                      "footprint_arch": {"type": "circle", "x": AT[f][0] + 400.0, "y": AT[f][1] + 200.0, "r": 3.0}}
    line = lambda f: {"_id": f"l{f}", "record_type": M.RECORD_LINES, "track": "filed", "trade": "mechanical", "sheet": f"M-{f}", "page_id": f"m{f}", "arch_page_id": "page1", "arch_sheet": "A-101",      # noqa: E731
                      "level": f"FLOOR_{f}", "levels": [f"FLOOR_{f}"], "registration": dict(REG), "frame": "arch_page_pt",
                      "lines": [{"id": f"d{f}", "kind": "duct", "pts": [[AT[f][0] + 200.0, AT[f][1] + 100.0], [AT[f][0] + 420.0, AT[f][1] + 100.0]], "width_pt": 18.0, "system": "supply", "size": "12x8"}]}
    m = built(rows_of(1, ("1", "2")), _two(), stacks=[pipe("1"), pipe("2")], line_rows=[line("1"), line("2")])
    js, _ = M.read_glb(m["glb"])
    seen = {}
    for n in M.element_nodes(js):
        x = n["extras"]
        if x["kind"] in ("duct run", "plumbing stack"):
            lo, hi = M.node_bounds(js, n)
            seen[(x["kind"], x["level"])] = (round((lo[0] + hi[0]) / 2, 1), round((lo[2] + hi[2]) / 2, 1))
    kinds = {k for k, _l in seen}
    assert len(kinds) == 2, seen
    for k in kinds:
        assert seen[(k, "FLOOR_1")] == pytest.approx(seen[(k, "FLOOR_2")], abs=0.15), (k, seen)


def test_each_floor_of_the_sheet_counts_its_own_doors(tmp_path):
    marks = [{"record_type": "glyph", "page_id": "page1", "sheet_number": number(1, f), "label": "A", "payload": {"kind": "opening", "track": "filed", "family": "DOOR", "symbol_at": [AT[f][0] + 50 * i, AT[f][1]]}}
             for f, n in (("1", 3), ("2", 2)) for i in range(n)]
    m = built(rows_of(1, ("1", "2")), _two(), opening_rows=marks)
    assert {d["level"]: d["marked"] for d in m["door_marks"]} == {"FLOOR_1": 3, "FLOOR_2": 2}


def test_the_doors_of_each_plan_are_read_by_themselves(tmp_path):
    path = str(tmp_path / "s.pdf")
    sheet(path, ("1", "2"))
    rows = rows_of(1, ("1", "2"))
    got = M.door_rows(rows, lambda pg: PlanPage(path, 1, cache_dir=str(tmp_path)), project_id="p", company_id="c")
    assert [(r["sheet_number"], r["level"], r["refused"]) for r in got] == [(number(1, "1"), "FLOOR_1", None), (number(1, "2"), "FLOOR_2", None)]


def test_an_engineers_part_names_no_plan_of_the_sheet_so_the_sheet_is_told_apart_for_it(tmp_path):
    """No wall and no area was read on the page: the engineers' parts name it, by its title of two floors."""
    path = str(tmp_path / "s.pdf")
    sheet(path, ("1", "2"))
    ref = {"page_id": "page1", "file_id": "f", "page_number": 1, "sheet_number": "A-101", "sheet_title": "FIRST AND SECOND FLOOR PLANS"}
    rows = [{"record_type": "structure", "track": "filed", "level": f"FLOOR_{f}", "element": "column", "a_sheet": ref} for f in "12"]
    got = M.registration_rows(rows, lambda pg: PlanPage(path, 1, cache_dir=str(tmp_path)), project_id="p", company_id="c")
    assert {r["sheet_number"]: (r["level"], round(r["dx"]), round(r["dy"])) for r in got} == {number(1, "1"): ("FLOOR_1", 0, 0), number(1, "2"): ("FLOOR_2", 120, 800)}


def test_a_sheet_with_one_plan_is_named_as_before():
    rows = rows_of(1, ("1",), split=False)
    assert list(M.level_pages(rows)) == [("filed", "page1")]
    assert V.key("page1", "A-101") == "page1" and V.view_of("A-101") is None and V.view_of("A-101 [level roof]") == "roof"


def _unnamed(typical=False):
    """Three floors; the walls of the 2nd are on the 1st floor's page, 800 points lower (or, typical, on the very same place), and no row names the plan it is from."""
    import copy

    from tests import test_model3d_shows_the_trades_and_the_structure as X
    walls = []
    for r in X.T.rows()[0]:
        if r["payload"]["floor"] == "FLOOR_2":
            r = copy.deepcopy(r)
            p, d = r["payload"], 0 if typical else 800
            p["rect"] = [p["rect"][0], p["rect"][1] + d, p["rect"][2], p["rect"][3] + d]
            p["pieces"] = [[q[0], q[1] + d, q[2], q[3] + d] for q in p["pieces"]]
            r.update(page_id="p1", sheet_number="A-1", sheet_title="FIRST AND SECOND FLOOR PLANS")
        walls.append(r)
    ducts = dict(X.lines("FLOOR_2", "mechanical", [dict(pts=[[300, 300 + (0 if typical else 800)], [600, 300 + (0 if typical else 800)]])], rid="d2"), arch_page_id="p1",
                 **({} if typical else {"arch_box": [100, 900, 1180, 1548]}))
    regs = [dict(r, dx=0.0, dy=0.0) for r in X.T.REGS if r["page_id"] != "p2"]
    return X.T, walls, ducts, regs


def _floors(m):
    js, _blob = M.read_glb(m["glb"])
    out = {}
    for n in M.element_nodes(js):
        lo, hi = M.node_bounds(js, n)
        b = out.setdefault((n["extras"]["kind"], n["extras"]["level"]), [1e9, 1e9, -1e9, -1e9])
        b[:] = [min(b[0], lo[0]), min(b[1], lo[2]), max(b[2], hi[0]), max(b[3], hi[2])]
    return out


def test_a_second_plan_is_told_apart_also_where_no_row_names_it():
    T, walls, ducts, regs = _unnamed()
    m = M.build_track("filed", wall_rows=walls, structure_rows=[], stack_rows=[], area_rows=[], level_record=T.LEVELS, registrations=regs, line_rows=[ducts])
    at = _floors(m)
    one, two, three = (at["wall", f"FLOOR_{n}"] for n in (1, 2, 3))
    assert [round(v) for v in one] == [round(v) for v in three]                       # over each other, as if the 2nd were on a sheet of its own
    assert two[0] >= one[2] + V.CLEAR_FT - 0.1                                        # beside them, not shifted over them
    d = at["duct run", "FLOOR_2"]
    assert two[0] < d[0] < d[2] < two[2] and two[1] < d[1] < d[3] < two[3]            # its duct is in it
    assert [(a["level"], a["sheet"]) for a in m["alone"]] == [("FLOOR_2", "A-1")] and "read the plans again" in m["alone"][0]["why"]


def test_ducts_of_a_floor_the_page_has_no_plan_of_are_refused_by_name():
    T, walls, ducts, regs = _unnamed()
    m = M.build_track("filed", wall_rows=[w for w in walls if w["payload"]["floor"] != "FLOOR_2"], structure_rows=[], stack_rows=[], area_rows=[], level_record=T.LEVELS,
                      registrations=regs, line_rows=[ducts])
    assert ("duct run", "FLOOR_2") not in _floors(m)
    assert any("could not be lined up" in x["why"] and x["levels"] == ["FLOOR_2"] for x in m["not_drawn"] if x["kind"] == "duct run"), m["not_drawn"]


def test_one_plan_for_several_floors_stays_one_plan():
    T, walls, ducts, regs = _unnamed(typical=True)
    m = M.build_track("filed", wall_rows=walls, structure_rows=[], stack_rows=[], area_rows=[], level_record=T.LEVELS, registrations=regs, line_rows=[ducts])
    at = _floors(m)
    assert m["alone"] == [] and at["wall", "FLOOR_2"] == at["wall", "FLOOR_1"] and ("duct run", "FLOOR_2") in at
