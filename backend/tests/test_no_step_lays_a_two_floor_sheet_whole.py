"""THE PIPES OF A SHEET THAT DRAWS THE PLANS OF TWO FLOORS STAND ON NO FLOOR, FOR ANY STEP. The sleeves, the clash check, the takeoff and the 3D's upright pipes
read the same rows (lib.plan_stacks.run_stacks). Laid whole, such a sheet put the pipes of both floors on each of them. Its rows now say the sheet and the reason,
and the takeoff's riser list counts a number of it only where the diagram has it on every floor the sheet draws. Made-up drawings only."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_counts_when_plan_and_diagram_agree as R  # noqa: E402
import test_a_sheet_with_two_floors_is_laid_on_neither as N  # noqa: E402
from lib import plan_clash as C, plan_stacks as PS, plan_takeoff_pipes as T, plan_takeoff_trades as TT  # noqa: E402

ONE, TWO, E = N.ONE, N.TWO, N.E
WHY = "draws the plans of two floors, and the app can't yet tell their pipes apart"
REG = {"dx": 0.0, "dy": 0.0, "usable": True, "independently_confirmed": True, "anchors": 900, "best_peak_anchors": 900, "second_peak_anchors": 100, "margin": 9.0}


def page_of(sheet, title):
    return {"page_id": sheet, "file_id": sheet[0], "file_name": "made-up.pdf", "page_number": 1, "sheet_number": sheet + ".00", "sheet_title": title}


def run(monkeypatch, pages, titles, usable=True):
    """The stack step of made-up sheets: two tagged pipes on each plumbing sheet, and a line-up that fits."""
    def tag(x, y, n):
        return {"x": x, "y": y, "r": 11.0, "letter": "S", "number": str(n), "id": f"S-{n}", "text_id": {"letter": "S", "number": str(n), "id": f"S-{n}"}, "note": "",
                "leaders": [{"tip": (x - 20, y), "stack": {"x": x - 20, "y": y, "r": 2.0, "layers": ["P-SAN"], "systems": ["sanitary"], "drawn": "circle"}}]}
    monkeypatch.setattr(PS, "locate", lambda pg, tags_only=False: {"tags": [tag(320, 150, 1), tag(320, 560, 2)], "pipe_segments": [((200, 150), (300, 150), "P-SAN")], "pipe_curves": []})
    monkeypatch.setattr(PS, "register_pair", lambda a, o: (dict(REG, usable=usable), usable, [] if usable else ["no"]))
    monkeypatch.setattr(PS, "_membership", lambda *a: lambda x, y: (None, "x"))
    monkeypatch.setattr("lib.plan_sheet.load_sheet", lambda pg: {"words": []})
    return PS.run_stacks([("filed", [page_of(k, t) for k, t in titles.items()])], lambda p: pages[p["page_id"]], reader=lambda png: [])["rows"]


ARCH = {"A-101": "FIRST FLOOR PLAN", "A-102": "SECOND FLOOR PLAN", "A-103": "THIRD FLOOR PLAN"}


@pytest.mark.parametrize("usable", [True, False])
def test_every_row_of_the_sheet_is_on_no_floor_and_says_why(monkeypatch, usable):
    pages = {**N.ARCH, **N.P1, "P-202": N.plan(("3", ONE, "3RD FLOOR PLUMBING PLAN"), ("2", TWO, "2ND FLOOR PLUMBING PLAN"))}
    rows = run(monkeypatch, pages, {**ARCH, "P-201": "1ST FLOOR PLUMBING PLAN", "P-202": N.BOTH}, usable)
    two = [r for r in rows if r["plumbing_sheet"] == "P-202.00"]
    assert {r["arch_sheet"] for r in two} == {"A-102.00", "A-103.00"}
    assert all(r["placement_refused"] == f"sheet P-202.00 {WHY}" and not r.get("at_arch") and not r.get("footprint_arch") and not r.get("segments") for r in two)
    assert all(r["drawn_apart"]["floors"] == ["2", "3"] for r in two)
    if usable:                                                   # the sheet of one floor stands as it did
        one = [r for r in rows if r["plumbing_sheet"] == "P-201.00" and r["record_type"] == "stack"]
        assert len(one) == 2 and all(r["footprint_arch"] and "drawn_apart" not in r for r in one)
    # each step says it in its own place, with the sheet's name
    not_counted = [x for x in TT.stack_lines(rows, {}).refused if x.sheet == "P-202.00"]
    assert not_counted and all(x.reason == f"sheet P-202.00 {WHY}" for x in not_counted)
    listed = [x for x in C.check(structure=[], plumbing=[dict(r, track="filed") for r in two])["not_checked"] if "P-202.00" in str(x)]
    assert listed and all(WHY in str(x) for x in listed)


@pytest.mark.parametrize("title, drawn", [("2ND THRU 3RD FLOOR PLUMBING PLAN", [("2", ONE, "2ND THRU 3RD FLOOR PLUMBING PLAN")]), ("2ND FLOOR PLUMBING PLAN", [("2", ONE, "2ND FLOOR PLUMBING PLAN")])])
def test_one_plan_is_laid_as_before(monkeypatch, title, drawn):
    rows = run(monkeypatch, {**N.ARCH, "P-202": N.plan(*drawn)}, {**ARCH, "P-202": title})
    mine = [r for r in rows if r["record_type"] == "stack"]
    assert mine and all(r["footprint_arch"] and "drawn_apart" not in r for r in mine)


def test_a_sheet_titled_for_one_floor_that_draws_two_is_not_laid_either(monkeypatch):
    rows = run(monkeypatch, {**N.ARCH, "P-202": N.plan(("3", ONE, "3RD FLOOR PLUMBING PLAN"), ("2", TWO, "2ND FLOOR PLUMBING PLAN"))}, {**ARCH, "P-202": "2ND FLOOR PLUMBING PLAN"})
    assert rows and not any(r.get("footprint_arch") or r.get("segments") for r in rows) and any(WHY in str(r.get("placement_refused")) for r in rows)


def test_the_clash_list_says_the_true_reason_at_the_sheet_the_floor_and_the_open_rooms(monkeypatch):
    from types import SimpleNamespace as NS
    from lib import plan_clash_floors as CF, plan_clash_pages as CP, plan_clash_rooms as CR
    said = f"sheet P-202 {WHY}"
    assert CP.plain_reason(f"sheet P-202.00 {WHY}") == CP.plain_reason(f"the stack has no footprint on an architectural plan: sheet P-202.00 {WHY}") == said
    pages = {**N.ARCH, "P-202": N.plan(("3", ONE, None), ("2", TWO, None))}
    row = {"record_type": "stack", "track": "filed", "plumbing_page_id": "P-202", "plumbing_sheet": "P-202.00", "stack_at": [300.0, 150.0], "placement_refused": f"sheet P-202.00 {WHY}",
           "drawn_apart": {"sheet": "P-202.00", "why": WHY, "floors": ["2", "3"]}, "a_sheet": page_of("A-102", "SECOND FLOOR PLAN")}
    # its scale is that of the architect's plan it is laid on, and it is laid on none: "the scale could not be read" is not the reason
    ctx = NS(pages=[page_of("P-202", N.BOTH)], open_page=lambda p: pages[p["page_id"]], scales={}, page_scale={}, facts={}, gated={}, plumbing=[])
    monkeypatch.setattr("lib.plan_structural_concrete.sheet_pt_per_in", lambda pg: None)
    monkeypatch.setattr(CR, "scale_from_doors", lambda d: None)
    assert CR.read_sheet(page_of("P-202", N.BOTH), [row], ctx)["why"] == said
    assert CR.read_sheet(page_of("P-202", N.BOTH), [{k: v for k, v in row.items() if k not in ("drawn_apart", "placement_refused")}], ctx)["why"] == CR.NO_SCALE
    floors = CF.floor_statuses(structure=[], plumbing=[row], sleeves=[], sleeve_sheets=[], pages=[page_of("A-102", "SECOND FLOOR PLAN"), page_of("P-202", N.BOTH)], coverage=[], not_checked=[], reads=[], pair_refusals=[])
    two = next(f for f in floors if f["floor"] == "2")
    assert said in two["reasons"] and not any("lined up" in w for w in two["reasons"])


@pytest.mark.parametrize("refused, why", [(f"sheet P-202.00 {WHY}", f"sheet P-202 {WHY}"), ("registration not usable: anchor fraction 0.026", "this plan could not be lined up with a floor plan")])
def test_the_pipes_without_a_tag_say_why_their_plan_was_not_compared(refused, why):
    from types import SimpleNamespace as NS
    from lib import plan_clash_symbols as Z
    row = {"record_type": "pipe_symbols", "track": "filed", "status": "read", "plumbing_page_id": "P-202", "plumbing_sheet": "P-202.00", "arch_page_id": "A-102", "a_sheet": page_of("A-102", "SECOND FLOOR PLAN"),
           "placement_refused": refused, "symbols": [{"kind": "roof_drain", "through": True, "at": [300.0, 150.0]}], "unread": [], "counts": {}}
    got = Z.clash_more(NS(plumbing=[row], gated={"plumbing": []}, pages=[], sleeves=[], structure=[]))
    assert [x["why"] for x in got["lines"] if "the pipes on this plan" in x["what"]] == [why] and not got["items"]


# ── the takeoff's riser list ────────────────────────────────────────────────

def on_two_floors(tag, note, xs=(100.0,), floors=(2, 3)):
    """The rows of one sheet that draws the plans of these floors: every tag under each of them, as the stack step hands them on."""
    why = WHY
    return [dict(R.pipe(f, tag, note, x), plumbing_page_id="p23", plumbing_sheet="P-200.00", at_arch=None, footprint_arch=None, floors=[f"FLOOR_{f}"], placement_refused=f"sheet P-200.00 {why}",
                 drawn_apart={"sheet": "P-200.00", "why": why, "floors": [str(g) for g in floors]}) for f in floors for x in xs]


def riser_list(rows, diagrams, built=None):
    h = R.held(rows, diagrams)
    h["titles"]["p23"] = "2ND FLOOR & 3RD FLOOR PLUMBING PLAN"
    got = T.read(h, rows)
    return got, T.figures(got, T.heights(built))


def test_a_number_the_diagram_has_on_every_floor_of_the_sheet_is_counted_at_least():
    rows = on_two_floors("S-1", '4" S UP&DN', xs=(100.0, 300.0))                   # once on each of its two plans
    got, fig = riser_list(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["5", "4", "3", "2"], [("2", "3", 4.0)])])], R.tens())
    (c,) = fig["counts"]
    assert (c["n"], c["least"]) == (1, True) and "P-200 draws the plans of two floors" in c["why"] and "their risers apart" in c["why"]
    assert not fig["feet"] and "two pipes" not in str(fig)
    assert not any(r.twice or r.plan for r in got["risers"])
    out, no, _t = T.lines(got, T.heights(R.tens()), "the city-filed set")
    assert [x.item for x in out] == ["Riser S-1"] and "P-200" in out[0].sheet and "P-200" in out[0].evidence and not no


def test_a_number_the_diagram_has_on_one_of_the_floors_is_not_counted_and_says_why():
    _got, fig = riser_list(on_two_floors("S-1", '4" S UP&DN'), [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["2"])])])
    assert not fig["counts"] and any("P-200, which draws the plans of two floors" in w and n == 1 for n, w, _of in fig["left"])


def test_a_number_on_no_diagram_is_named_once():
    _got, fig = riser_list(on_two_floors("L-1", '4" ST UP&DN', xs=(100.0, 300.0)) + R.every_floor("S-9", '4" S UP&DN', floors=(1, 4, 5)),
                           [R.diagram("P-300", ["sanitary"], [R.drawn("S-9", "sanitary", ["5", "4", "3", "2"])])])
    mine = [(n, w) for n, w, _of in fig["left"] if "P-200" in w]
    assert len(mine) == 1 and mine[0][0] == 1 and "storm L-1" in mine[0][1] and "two pipes" not in str(fig)


def test_a_reading_without_such_a_sheet_says_what_it_said():
    rows = R.every_floor("S-1", '4" S UP&DN')
    got, fig = riser_list(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["5", "4", "3", "2"], [("2", "3", 4.0)])])], R.tens())
    assert got["apart"] == {} and [(c["n"], c["least"]) for c in fig["counts"]] == [(1, False)] and fig["feet"]


# ── which titles are a reason to look ───────────────────────────────────────

@pytest.mark.parametrize("title, floors", [("4TH FLOOR & ROOF PLUMBING PLAN", ("4", "roof")), ("PROPOSED FIRST AND SECOND FLOOR PLANS", ("1", "2")), ("CELLAR AND 1ST FLOOR PLUMBING", ("1", "cellar")),
                                           ("2ND THRU 4TH FLOOR PLUMBING PLAN", ("2", "3", "4")), ("SECOND FLOOR WATER & GAS PLANS", ("2",)), ("RISER DIAGRAM", ())])
def test_every_floor_a_title_may_name_is_a_reason_to_look(title, floors):
    from lib import plan_sheet_pieces as PC
    assert PC.named(title) == floors


def test_sub_titles_in_an_offices_own_lettering_are_found_under_a_title_that_is_only_half_read():
    from lib import plan_duct_marks as D, plan_sheet_pieces as PC
    p = N.plan(("roof", ONE, None), ("4", TWO, None))
    for t, at in (("ROOF PLAN", ONE), ("4TH FLOOR PLAN", TWO)):
        for i, line in enumerate((t, "SCALE 1/8 1-0")):
            for poly in N.write(line, at[0], at[1] + E.UNDER + 16 * i, 9.0):
                p.line(*poly, layer="P-TEXT")
    got = PC.of_several_floors(p, "4TH FLOOR & ROOF PLUMBING PLAN", D._Page(p))
    assert got and got["floors"] == ["4", "roof"] and "the plans of two floors" in got["why"]
