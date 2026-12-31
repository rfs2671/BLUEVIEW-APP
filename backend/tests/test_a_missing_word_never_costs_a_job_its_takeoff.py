"""A STORED ROW THAT LACKS A WORD STILL SAYS THE TRUTH, AND NO LIST FALLS OVER IT. A riser tag for which no pipe was found stands on a sheet that draws several
floors like every other one, and has no refusal text of its own: the takeoff list of the whole job stopped at it. Every field such a row, or such a sheet, may
lack is taken away here in turn, and every list that reads it is made. And where that sheet is the only one with riser numbers, each of them keeps its line, with
the reason. Made-up drawings only."""
from __future__ import annotations

import io
import itertools
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_counts_when_plan_and_diagram_agree as R  # noqa: E402
import test_a_sheet_with_two_floors_is_laid_on_neither as N  # noqa: E402
import test_no_step_lays_a_two_floor_sheet_whole as W2  # noqa: E402
from lib import plan_clash_floors as CF, plan_clash_rooms as CR, plan_clash_symbols as Z, plan_sheet_pieces as PC, plan_sleeve_ducts as DU, plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_store as SV, plan_stacks as PS, plan_takeoff_export as X, plan_takeoff_pipes as T, plan_takeoff_plain as W, plan_takeoff_trades as TT  # noqa: E402

TRUE = ("draws the plans of two floors", "may draw the plans of more than one floor")
FIELDS = ("placement_refused", "drawn_apart.why", "drawn_apart.sheet", "drawn_apart.floors", "plumbing_sheet", "tag_id", "tag_at", "stack_at", "reason", "status", "registration", "a_sheet")


def true(text):
    return any(w in str(text) for w in TRUE)


def without(row, gone):
    row = dict(row, **({"drawn_apart": dict(row["drawn_apart"])} if row.get("drawn_apart") else {}))
    for f in gone:
        a, _, b = f.partition(".")
        (row[a].pop(b, None) if b else row.pop(a, None)) if a in row else None
    return row


def no_pipe(rows):
    """The same tags where the leader ends at no pipe: as the stack step writes them, without a word on where the sheet lies."""
    return [dict({k: v for k, v in r.items() if k not in ("placement_refused", "at_arch", "footprint_arch")}, status="no_stack", stack_at=None, tag_id="S-8", tag_at=[900.0, 50.0], reason="no pipe circle there") for r in rows]


def a_job(gone=(), floors=(1, 2)):
    rows = W2.on_two_floors("S-1", '4" S UP&DN', floors=floors) + W2.on_two_floors("P-2", '2" CW DN', xs=(300.0,), floors=floors)
    rows += no_pipe(W2.on_two_floors("S-8", '4" S UP&DN', floors=floors))
    return [without(r, gone) for r in rows]


def takeoff(rows, diagrams=(), risers=True):
    h = R.held(rows, list(diagrams))
    return X.build([], {}, stack_rows=rows, risers={"by_track": {"filed": T.read(h, rows)}, "heights": T.heights(None)} if risers else None)


def every_product(t):
    page = W.plain(t)
    from openpyxl import load_workbook
    return page, load_workbook(io.BytesIO(X.write(t, project_name="Made up", generated="a day")))


# ── the pipe tag without a pipe ─────────────────────────────────────────────

def test_the_stack_step_gives_a_tag_without_a_pipe_no_refusal_of_its_own_and_the_list_says_the_sheets(monkeypatch):
    pages = {**N.ARCH, "P-202": N.plan(("3", N.ONE, "3RD FLOOR PLUMBING PLAN"), ("2", N.TWO, "2ND FLOOR PLUMBING PLAN"))}
    row = {"tags": [{"x": 320, "y": 150, "r": 11.0, "letter": "S", "number": "1", "id": "S-1", "text_id": {"letter": "S", "number": "1", "id": "S-1"}, "note": "", "leaders": [{"tip": (300, 150), "stack": None, "why": "no circle"}]}],
           "pipe_segments": [], "pipe_curves": []}
    monkeypatch.setattr(PS, "locate", lambda pg, tags_only=False: row)
    monkeypatch.setattr("lib.plan_sheet.load_sheet", lambda pg: {"words": []})
    rows = PS.run_stacks([("filed", [W2.page_of(k, t) for k, t in {**W2.ARCH, "P-202": N.BOTH}.items()])], lambda p: pages[p["page_id"]], reader=lambda png: [])["rows"]
    mine = [r for r in rows if r["record_type"] == "stack"]
    assert mine and all(r["status"] == "no_stack" and r["drawn_apart"] and "placement_refused" not in r for r in mine)       # the row as it is stored
    got = TT.stack_lines(rows, {}).refused
    assert got and all(true(x.reason) and "P-202" in x.reason for x in got)


@pytest.mark.parametrize("gone", [(), *((f,) for f in FIELDS), *itertools.combinations(FIELDS[:4], 2), FIELDS[:4], FIELDS])
@pytest.mark.parametrize("risers", [True, False])
def test_no_missing_word_stops_the_takeoff(gone, risers):
    rows = a_job(gone)
    if risers and gone == FIELDS:
        gone = gone[:4]
        rows = a_job(gone)
    t = takeoff(rows, risers=risers)
    every_product(t)
    assert t.trades.refused and (true(" ".join(x.reason for x in t.trades.refused))) and "None" not in " ".join(f"{x.reason} {x.level} {x.evidence}" for x in t.trades.refused)


@pytest.mark.parametrize("gone", [FIELDS[:1], FIELDS[1:2], FIELDS[2:3], FIELDS[3:4], FIELDS[:4]])
def test_the_clash_lists_say_the_same_reason_without_the_word(monkeypatch, gone):
    sheet = {"page_id": "p23", "file_id": "P", "file_name": "made-up.pdf", "page_number": 1, "sheet_number": "P-200.00", "sheet_title": N.BOTH}
    row = without(dict(a_job()[0], arch_page_id="a2", a_sheet=W2.page_of("A-102", "SECOND FLOOR PLAN")), gone)
    monkeypatch.setattr("lib.plan_structural_concrete.sheet_pt_per_in", lambda pg: None)
    monkeypatch.setattr(CR, "scale_from_doors", lambda d: None)
    page = N.plan(("3", N.ONE, None), ("2", N.TWO, None))
    ctx = NS(pages=[sheet], open_page=lambda p: page, scales={}, page_scale={}, facts={}, gated={}, plumbing=[])
    assert true(CR.read_sheet(sheet, [row], ctx)["why"])
    floors = CF.floor_statuses(structure=[], plumbing=[row], sleeves=[], sleeve_sheets=[], pages=[W2.page_of("A-102", "SECOND FLOOR PLAN"), sheet], coverage=[], not_checked=[], reads=[], pair_refusals=[])
    assert true(next(f for f in floors if f["floor"] == "2")["reasons"])
    marks = without({"record_type": "pipe_symbols", "track": "filed", "status": "read", "plumbing_page_id": "p23", "plumbing_sheet": "P-200.00", "arch_page_id": "a2", "a_sheet": row["a_sheet"], "placement_refused": f"sheet P-200.00 {W2.WHY}",
                     "drawn_apart": {"sheet": "P-200.00", "why": W2.WHY, "floors": ["2", "3"]}, "symbols": [{"kind": "roof_drain", "through": True, "at": [300.0, 150.0]}], "unread": [], "counts": {}}, gone)
    got = Z.clash_more(NS(plumbing=[marks], gated={"plumbing": []}, pages=[], sleeves=[], structure=[]))
    assert any(true(x["why"]) for x in got["lines"])


# ── a sheet as the sleeve reading holds it ──────────────────────────────────

SEVERAL = {"why": W2.WHY, "text": f"sheet P-200.00 {W2.WHY}", "floors": ["2", "3"], "pieces": [{"title": "2ND", "floors": ["2"], "box": [0, 0, 100, 50]}, {"title": "3RD", "floors": ["3"], "box": [0, 60, 100, 110]}]}


@pytest.mark.parametrize("gone", [c for n in range(5) for c in itertools.combinations(SEVERAL, n)])
def test_a_sheet_held_without_a_word_is_still_laid_on_no_floor(gone):
    held = {k: v for k, v in SEVERAL.items() if k not in gone}
    rows = [without(r, FIELDS[:4]) for r in R.every_floor("S-1", '4" S UP&DN')]
    S = P._Set(rows, [], {f"a{n}": 9.0 for n in range(1, 6)}, {}, several={"p2": held})
    assert true(S.several["p2"]) and "None" not in S.several["p2"]
    assert true(DU._one_floors({"sheet": "M-200.00", "several": held}, {}, "2")[0])
    assert DU._one_floors({"sheet": "M-200.00", "several": held}, {"area": [0, 0, 100, 50]}, "2")[0] is None or gone      # a whole one is used where its title and its place agree
    broken = dict(held, pieces=[{k: v for k, v in q.items() if k != "box"} for q in held.get("pieces") or ()])
    assert true(DU._one_floors({"sheet": "M-200.00", "several": broken}, {"area": [0, 0, 100, 50]}, "2")[0])


@pytest.mark.parametrize("u", [{"sheet": "P-9", "title": "ROOF"}, {"sheet": "P-9"}, {"title": "PLUMBING PLAN"}, {}, {"sheet": None, "title": None, "why": None}])
def test_a_sheet_that_was_not_used_is_listed_whatever_is_known_of_it(u):
    got = SV.list_payload([], None, sets=[], track="filed", made_at=None, date="", unnamed=[u])
    assert all("None" not in x and x.strip(", :") for k in ("sheets_not_used", "sheets_without_a_floor") for x in got[k])
    assert PC.after_its_name("P-9", None) == "it could not be used"


# ── the numbers that only such a sheet shows ────────────────────────────────

BARE = [R.diagram("P-501.00", ["sanitary", "cold water"], [], why="its risers carry no tags, so a size on it cannot be tied to a pipe of a plan")]


@pytest.mark.parametrize("diagrams, why", [(BARE, "prints no riser numbers"), ([], "the set has no riser diagram of this service")])
def test_each_number_of_the_one_sheet_keeps_its_line_and_its_reason(diagrams, why):
    t = takeoff(a_job(), diagrams)
    mine = [x for x in t.trades.refused if x.basis == T.COUNT_BASIS]
    assert {(x.item, x.detail) for x in mine} == {("Riser S-1", "sanitary"), ("Riser P-2", "cold water")} and len(mine) == 2
    assert all(why in x.reason and true(x.reason) and "P-200" in x.sheet and x.level == "The 1st floor or the 2nd floor" for x in mine)
    assert not t.trades.lines and not t.trades.totals and len(t.pipes) == 1
    page, book = every_product(t)
    left = " | ".join(n.what for n in page.not_checked)
    assert all(f"{w}, on P-200, which draws the plans of two floors" in left for w in ("cold water P-2", "sanitary S-1")) and left.count(why) >= 2
    assert "tied to the number: S-8" in left and T.NO_FLAT_PIPE in left          # what else was not read is named as on every other job
    cells = " | ".join(str(c) for ws in book for row in ws.iter_rows(values_only=True) for c in row if c)
    assert "Riser S-1" in cells and why in cells


def test_a_number_whose_pipe_is_known_at_one_place_is_not_listed_as_unread_at_another():
    rows = a_job() + no_pipe([dict(r, tag_id="S-1") for r in W2.on_two_floors("S-1", '4" S UP&DN', xs=(700.0,), floors=(1, 2))])
    for r in rows[-2:]:
        r.update(tag_id="S-1", tag_at=[800.0, 50.0])
    left = " | ".join(n.what for n in W.plain(takeoff(rows)).not_checked)
    assert "tied to the number: S-8" in left and "S-1 and S-8" not in left


def on_two_sheets(tag, note):
    """A number on two sheets, each with the plans of two floors."""
    one = [dict(r, plumbing_page_id="p01", plumbing_sheet="P-199.00", tag_at=[60.0, 60.0], drawn_apart={"sheet": "P-199.00", "why": W2.WHY, "floors": ["1", "4"]}, placement_refused=f"sheet P-199.00 {W2.WHY}")
           for r in W2.on_two_floors(tag, note, floors=(1, 4))]
    return one + W2.on_two_floors(tag, note)


def test_a_number_on_the_diagram_and_on_two_such_sheets_is_there_and_not_said_to_be_on_the_plans_only():
    rows = on_two_sheets("S-1", '4" S UP&DN') + on_two_sheets("S-7", '4" S UP&DN')
    for r in rows:
        for k in ("tag_at", "stack_at") if r["tag_id"] == "S-7" else ():
            r[k] = [r[k][0] + 300.0, 50.0]
    t = takeoff(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["2"]), R.drawn("S-7", "sanitary", [], why="no pipe")])])       # the diagram shows it at floors 1 and 2 only
    (total,) = [x for x in t.trades.totals if x.basis == T.COUNT_BASIS]
    assert total.qty == 1 and "plans only" not in total.item
    (line,) = [x for x in t.trades.lines if x.basis == T.COUNT_BASIS]
    assert line.item == "Riser S-1" and "P-199" in line.sheet and "P-200" in line.sheet and "P-300" in line.sheet and "not known" in line.method
    assert [x.item for x in t.trades.refused if x.basis == T.COUNT_BASIS] == ["Riser S-7"]
    row = next(i for i in W.plain(t).rows if i.what.startswith("Sanitary riser numbers"))
    assert row.minimum and "S-7" in row.minimum_why


@pytest.mark.parametrize("n, said", [(2, "two"), (3, "three"), (4, "four")])
def test_a_number_on_several_such_sheets_is_said_with_the_number_of_them(n, said):
    rows = W2.on_two_floors("S-1", '4" S UP&DN')
    for k in range(1, n):
        sheet = f"P-19{k}.00"
        rows = [dict(r, plumbing_page_id=f"p0{k}", plumbing_sheet=sheet, tag_at=[60.0, 60.0], drawn_apart={"sheet": sheet, "why": W2.WHY, "floors": ["1", "4"]},
                     placement_refused=f"sheet {sheet} {W2.WHY}") for r in W2.on_two_floors("S-1", '4" S UP&DN', floors=(1, 4))] + rows
    t = takeoff(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["2"])])])
    (line,) = [x for x in t.trades.lines if x.basis == T.COUNT_BASIS]
    assert line.sheet.count("P-19") == n - 1 and f"the plans of {said} sheets" in line.method


def test_a_plan_of_a_known_floor_that_the_diagram_contradicts_is_no_riser_of_both():
    rows = on_two_sheets("S-1", '4" S UP&DN') + [R.pipe(5, "S-1", '4" S DN')]
    t = takeoff(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["2"])])])
    assert not [x for x in t.trades.lines if x.basis == T.COUNT_BASIS] and any(x.item == "Riser S-1" for x in t.trades.refused)


def test_a_number_that_is_a_riser_already_has_no_second_line():
    rows = W2.on_two_floors("S-1", '4" S UP&DN')
    t = takeoff(rows, [R.diagram("P-300", ["sanitary"], [R.drawn("S-1", "sanitary", ["5", "4", "3", "2"])])])
    assert [x.item for x in t.trades.lines + t.trades.refused if x.basis == T.COUNT_BASIS] == ["Riser S-1"]


def test_a_plan_that_lies_on_an_architects_sheet_of_two_floors_is_not_said_to_draw_two_itself():
    rows = [dict(r, drawn_apart=dict(r["drawn_apart"], sheet="A-100.00"), placement_refused=f"sheet A-100.00 {W2.WHY}") for r in W2.on_two_floors("S-1", '4" S UP&DN')]
    said = " ".join(x.reason for x in takeoff(rows).trades.refused)
    assert "P-200, which lies on sheet A-100.00, which draws the plans of two floors" in said and "P-200, which draws" not in said
