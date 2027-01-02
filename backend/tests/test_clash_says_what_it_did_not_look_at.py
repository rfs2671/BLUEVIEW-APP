"""The clash list says what it did not look at: the underground plumbing plan, the places a pipe goes through something the app
cannot name, and the drawing styles it does not look for. A pipe a hair outside concrete is listed as a sleeve is."""
from __future__ import annotations

import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import plan_cells as PC  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_clash_concrete as C_X  # noqa: E402
from tests.test_clash_concrete_rules import A3, PAGES, REG, SCALES, box, sleeve, stack, struct  # noqa: E402

SKIP = {"track": "t", "s_sheet": {"page_id": "s3", "sheet_number": "S-202.00"}, "a_sheet": dict(A3), "levels": ["FLOOR_3"],
        "registration": dict(REG, dx=0.0, dy=0.0)}


def ink(x, y, w=40, h=20, kind="fill"):
    return {"ink": kind, "box": [x, y, x + w, y + h], "size_in": [round(w / 1.125), round(h / 1.125)], "polys": [box(x, y, w, h)]}


def result(areas=(), plumbing=(), rows=None, sleeves=()):
    rows = rows if rows is not None else [struct("column", box(1000, 1000, 20, 20))]
    return C.check_gated(rows, list(plumbing), PAGES, sleeves=list(sleeves), scales=SCALES, skips=[dict(SKIP, areas=list(areas))])


def payload(res):
    return C.route_payload(C.pass_rows(res, project_id="p", company_id="c", now=datetime(2026, 1, 2, tzinfo=timezone.utc)))


def front_page(out):
    from openpyxl import load_workbook
    ws = load_workbook(io.BytesIO(C.xlsx_bytes(out))).worksheets[0]
    return [" ".join(str(c.value) for c in row if c.value) for row in ws.iter_rows()]


@pytest.mark.parametrize("placed", [True, False])
def test_the_underground_plumbing_plan_is_named_as_not_compared(placed):
    under = dict(stack(500, 500, p=("p0", "P-900.00")), level=C.BELOW_SLAB_LEVEL)
    if not placed:
        under = {k: v for k, v in under.items() if k != "footprint_arch"}
    for with_flag in (False, True):
        out = payload(result(plumbing=[under, stack(1010 if with_flag else 300, 1010 if with_flag else 300)]))
        said = [n for n in out["not_checked"] if "P-900" in json.dumps(n)]
        assert len(said) == 1, out["not_checked"]
        assert "nderground plumbing" in said[0]["what"] and "foundation walls" in said[0]["why"]
        assert any("P-900" in line and "not compared" in line for line in front_page(out))


def test_no_underground_plan_no_word_of_it():
    assert "nderground" not in json.dumps(payload(result(plumbing=[stack(300, 300)])))


def test_the_headline_and_the_excel_count_the_places_the_card_counts():
    one = payload(result([ink(400, 400)], [stack(410, 410, 2.0)]))
    assert one["items"] == [] and one["summary"]["headline"] == "Nothing found yet, 1 place to check on site"
    assert any("1 place where a pipe or sleeve goes through something the app could not name" in v for v in front_page(one)[:12])
    two = payload(result([ink(400, 400), ink(600, 400)], [stack(410, 410, 2.0), stack(610, 410, 2.0), stack(1010, 1010)]))
    assert two["summary"]["headline"] == "1 place needs an engineer, 2 areas the app could not name to check on site"
    assert payload(result([ink(400, 400)], [stack(300, 300, 2.0), stack(1010, 1010)]))["summary"]["headline"] == "1 place needs an engineer"


def test_every_pipe_in_a_place_is_marked_on_its_picture():
    pipes = [stack(404 + 5.6 * k, 410, 1.6, tag=f"R-{k}") for k in range(30)]
    crop = [n["crop"] for n in payload(result([ink(400, 400, 180)], pipes))["not_checked"] if n.get("crop")]
    assert len(crop) == 1 and len(crop[0]["marks"]) == 30
    x0, y0, x1, y1 = crop[0]["box"]
    assert all(x0 < m[0] < x1 and y0 < m[1] < y1 for m in crop[0]["marks"])


@pytest.mark.parametrize("gap,listed", [(-0.3, True), (0.04, True), (0.2, True), (0.53, True), (0.85, True), (1.6, None), (6.0, False)])
def test_a_riser_a_hair_outside_a_member_is_listed_as_a_sleeve_is(gap, listed):
    """The gap in inches; one drawn line is 0.89 in at this scale. None: listed for the pipe alone, whose size nobody could read and which is held
    against the concrete as far as the largest usual pipe reaches; a hole is as large as it is drawn."""
    for element in ("column", "shear_wall", "beam"):
        r = 2.25
        x = 120 + gap * 1.125 + r
        for what in ({"plumbing": [stack(x, 110, r)]}, {"sleeves": [sleeve(x, 110, 4)]}):
            res = result(rows=[struct(element, box(100, 80, 20, 60))], **what)
            assert res["flags"] == [] or gap < 0
            assert bool(res["within_tolerance"] or res["flags"]) == ("plumbing" in what if listed is None else listed), (element, gap, list(what))
    if listed and gap > 0:
        note = payload(result(rows=[struct("column", box(100, 80, 20, 60))], plumbing=[stack(x, 110, r)]))["items"][0]
        assert "reaches" not in note["title"]


def page_lines(rule=True, grid=True, cross=0):
    """A 1000 x 700 sheet: a border, a title block with its rows, a grid line as long as its rule."""
    s = [(20, 20, 980, 20), (20, 680, 980, 680), (20, 20, 20, 680), (980, 20, 980, 680)]
    if rule:
        s += [(860, 20, 860, 680)] + [(860, y, 980, y) for y in (120, 260, 400, 560)]
    if grid:
        s += [(650, 40, 650, 660)]
    return s + [(300, 100 + 40 * k, 800, 100 + 40 * k) for k in range(cross)]


def test_a_long_grid_line_is_no_title_block():
    for cross in (0, 1, 5):
        assert PC.title_block_edge(page_lines(cross=cross), 1000, 700) == 860
    assert PC.title_block_edge(page_lines(grid=False), 1000, 700) == 860
    assert PC.title_block_edge(page_lines(rule=False, cross=5), 1000, 700) == 1000         # the border alone is no title block: nothing is cut
    assert PC.title_block_edge([], 1000, 700) == 1000


def test_a_fill_beyond_a_long_grid_line_is_found(tmp_path):
    from lib import plan_structural_concrete as SC
    from tests.test_a_solid_shape_in_a_style_the_app_does_not_know import H, W, line, rect, sheet, text
    body = rect(8, 8, W - 16, H - 16) + "".join(text(60, 40 + 12 * k, "GENERAL NOTE %d" % k) for k in range(8)) + text(200, 340, "SCALE: 3/16\" = 1'-0\"")
    for grid in ("", line((270, 20), (270, H - 20), w=0.4, dash="12 3 2 3")):
        got = SC.read_concrete(sheet(tmp_path, body + grid + rect(310, 150, 34, 34, col="0.6 g", op="f")))
        assert got["ink_areas"] is not None, got["evidence"]
        assert any(a["box"][0] <= 327 <= a["box"][2] and a["box"][1] <= 167 <= a["box"][3]
                   for k in ("ink_areas", "fill_areas", "unread_areas") for a in got[k]), bool(grid)


def notes(looked, areas=(), plumbing=()):
    """The lines about drawing styles, and what is served: one compared sheet per entry of `looked`."""
    skips = [dict(SKIP, areas=list(areas) if not k else [], ink_looked=v, s_sheet={"page_id": f"s{3 + k}", "sheet_number": f"S-20{2 + k}.00"})
             for k, v in enumerate(looked)]
    out = payload(C.check_gated([struct("column", box(1000, 1000, 20, 20))], list(plumbing), PAGES, scales=SCALES, skips=skips))
    return [n for n in out["not_checked"] if n.get("style_note")], out


def test_nothing_found_never_stands_without_the_styles_that_are_looked_for():
    said, out = notes([True, True], plumbing=[stack(300, 300, 2.0)])
    assert out["items"] == [] and len(said) == 1 and said[0]["style_note"] == "kinds" and said[0]["track"] == "t"
    assert "S-202 and S-203" in said[0]["why"] and "any other style, or one the app cannot tell for sure, is not listed" in said[0]["why"]
    front = front_page(out)
    assert any("S-202 and S-203" in v and "any other style, or one the app cannot tell for sure, is not listed" in v for v in front)
    assert "may be concrete" not in json.dumps(out)


def test_a_sheet_the_search_did_not_finish_is_named():
    said, _out = notes([True, False], plumbing=[stack(300, 300, 2.0)])
    assert [n["style_note"] for n in said] == ["kinds", "not looked"]
    assert "S-202" in said[0]["why"] and "S-203" not in said[0]["why"] and "S-203" in said[1]["why"] and "S-202" not in said[1]["why"]


def test_a_steel_set_that_was_not_searched_says_nothing_of_it():
    assert notes([None])[0] == []


# ───────────── the pictures of these places stay small, and the compare stays quick ─────────────

def _band(n=3000, x0=100.0, y0=100.0):
    """A wide shape in thousands of small pieces, as a net over a whole floor is cut up."""
    return [[[x0 + 12 * (i % 100), y0 + 12 * (i // 100)], [x0 + 12 * (i % 100) + 12, y0 + 12 * (i // 100)],
             [x0 + 12 * (i % 100) + 12, y0 + 12 * (i // 100) + 12], [x0 + 12 * (i % 100), y0 + 12 * (i // 100) + 12]] for i in range(n)]


def test_the_picture_tints_a_wide_shape_only_round_its_pipes():
    import json
    from shapely.geometry import Point, Polygon
    from lib import plan_clash_concrete as K
    marks = [[400.0, 200.0, 2.0], [900.0, 300.0, 2.0]]
    tint = K._tint_near(_band(), marks, [])
    shown = [Polygon(p) for p in tint]
    assert all(any(g.contains(Point(m[0], m[1])) for g in shown) for m in marks)
    assert not any(g.intersects(Point(650, 250)) for g in shown)
    assert len(json.dumps(tint)) < 2000


def test_a_shape_in_thousands_of_pieces_is_compared_only_where_the_pipe_is(monkeypatch):
    from lib import plan_clash as C, plan_clash_concrete as K
    polys = _band()
    z = {"polys": polys, "shape": [q for p in polys for q in p], "ring": None, "levels": {K.level_name("3")}, "s_view": {}}
    asked, real = [0], C.boundary_dist
    monkeypatch.setattr(C, "boundary_dist", lambda p, q: asked.__setitem__(0, asked[0] + 1) or real(p, q))
    monkeypatch.setattr(K, "vertical_entry", lambda *a: None)
    monkeypatch.setattr(K, "_scaled_residual", lambda *a: {"residual_in": 1.0})
    risers = [{"source": "riser", "footprint_arch": {"type": "circle", "x": x, "y": y, "r": 2.0}} for x, y in ((400, 200), (902, 455.5), (900, 475))]
    got = K.unread_hits([z], "3", risers, [], [], 1.125)
    assert [h["marks"][0][:2] for _z, h in got] == [[400, 200], [902, 455.5]]
    assert asked[0] < 600


def test_an_empty_list_speaks_plainly_and_says_stud_rails_are_not_read():
    """With something found and with nothing found: no name of the program's own, and what is not read round a column is said."""
    for pipes in ([stack(300, 300, 2.0)], [stack(1010, 1010)]):
        out = payload(result(plumbing=pipes))
        names = {n["what"] for n in out["not_checked"]}
        raw = {l["what"] for l in C_X.CONCRETE_LIMITS} | {"wide outlines"}
        assert not names & (raw - {"rebar"}), names & raw
        rails = [n for n in out["not_checked"] if n["what"] == "Stud rails round a column"]
        assert len(rails) == 1 and "is not listed" in rails[0]["line"]


@pytest.mark.parametrize("element, word", [("column", "column"), ("shear_wall", "wall"), ("beam", "beam")])
@pytest.mark.parametrize("x", [110, 120 + 2.3])
def test_a_place_says_the_member_it_is_about(element, word, x):
    out = payload(result(rows=[struct(element, box(100, 80, 20, 60))], plumbing=[stack(x, 110, 2.25)]))
    (it,) = out["items"]
    said = " ".join([it["title"], it["place"], *it["story"]]).lower()
    assert word in said and not [w for w in ("column", "wall", "beam") if w != word and w in said], said


@pytest.mark.parametrize("title, role", [(t, "plumbing") for t in (
    "GROUND FLOOR PLUMBING PLAN", "7TH FLOOR & ROOF PLUMBING PLAN", "TYPICAL FLOOR PLUMBING PLAN", "PENTHOUSE PLUMBING PLAN", "CELLAR & 1ST FLOOR PLUMBING PLAN",
    "4TH FLOOR PLUMBING PLAN - PART 1", None)] + [("SLEEVES", "sleeve")])
def test_a_drawing_whose_floor_is_not_known_is_named_as_not_compared(title, role):
    """The card counts these (planTools.sheetsNotCompared), so "None found" never stands over a drawing nobody compared."""
    from lib import plan_clash_pages as P
    new = {"page_id": "x7", "sheet_number": "P-107.00" if role == "plumbing" else None, "sheet_title": title}
    pages = PAGES + [new]
    sheets = [{"record_type": "sleeve_sheet", "status": "refused", "track": "t", "floor": None, "sheet": dict(new), "a_sheet": None, "reason": "the title names no floor"}]
    rows = P.page_rows(pages=pages, page_tracks={p["page_id"]: "t" for p in pages}, used=set(), sleeve_sheets=sheets if role == "sleeve" else [])
    (mine,) = [r for r in rows if r["page_id"] == "x7"]
    assert (mine["role"], mine["state"]) == (role, "not_compared") and mine["why"]


def test_a_pipe_beyond_a_long_grid_line_is_read(tmp_path):
    """A grid, match or property line as long as the title block's rule cuts nothing off: the plumbing reader keeps what stands beyond it, and still
    leaves out what is drawn in the title block."""
    from lib import plan_stacks as PS
    from tests.test_a_place_the_app_cannot_name_is_an_item import sheet

    def ring(x, y, r=4.0):
        k = 0.5523 * r
        return (f"0 G 0.7 w {x + r} {y} m {x + r} {y + k} {x + k} {y + r} {x} {y + r} c {x - k} {y + r} {x - r} {y + k} {x - r} {y} c "
                f"{x - r} {y - k} {x - k} {y - r} {x} {y - r} c {x + k} {y - r} {x + r} {y - k} {x + r} {y} c h S\n")
    lines = "".join(f"0 G 0.7 w {a} {b} m {c} {d} l S\n" for a, b, c, d in page_lines(cross=3))
    page = sheet(tmp_path, lines + ring(400, 300) + ring(760, 300) + ring(920, 300))
    got = PS.Sheet(page)
    assert got.edge == 860
    assert sorted(round(c["x"]) for c in got.circles) == [400, 760]


@pytest.mark.parametrize("kind, said", [("plumbing pair", "The pipes of plumbing plan P-3 on A-3 were not compared"), ("structure pair", "Structural drawing P-3 on A-3 was not compared")])
@pytest.mark.parametrize("change", [{"wall_check": None, "independently_confirmed": None}, {"usable": False, "refused": "no single place"}, {"margin": 1.0, "anchor_fraction": 0.01},
                                    {"wall_check": False}, None])
def test_a_drawing_of_the_right_floor_that_could_not_be_lined_up_is_not_said_to_be_of_another_floor(kind, said, change):
    from lib import plan_clash_concrete as X
    base = {"usable": True, "wall_check": True, "independently_confirmed": True, "margin": 4.0, "anchors": 5000, "corners_arch": 1000, "corners_other": 1000,
            "anchor_fraction": 0.9, "max_in": 1.0, "rms_in": 0.5, "wall_share_best": 0.5, "wall_share_second": 0.1}
    reg = {**base, **change} if change else None
    why = C._floors_problem(reg) or C._wall_problem(reg)
    assert why
    (row,) = X.plain_not_checked([{"what": f"{kind} P-3.00 on A-3.00", "why": "the pair is not shown to be one floor: " + why, "track": "t"}])
    assert row["line"].startswith(said) and row["line"].endswith("could not be lined up with the architect's plan with enough certainty."), row["line"]
    (row,) = X.plain_not_checked([{"what": f"{kind} P-3.00 on A-3.00", "why": "the pair is not shown to be one floor: P-3 pairs with A-3 at +1 in the series", "track": "t"}])
    assert "could not be matched to an architect's floor plan" in row["line"]
