"""THE FLOORS A PLUMBING PLAN IS TITLED FOR ARE ONE ANSWER for the sleeve drawing, the clash check and the takeoff: "2ND FL. PLUMBING PLAN", "PLUMBING PLAN -
FLOORS 2-3", "TYPICAL FLOOR PLUMBING PLAN (3RD-6TH)" and a floor known by a name only. Each pipe is on each of its floors once. Made-up titles and pipes.
Run alone: python -m pytest tests/test_a_plumbing_title_is_one_answer_for_sleeves_clash_and_takeoff.py"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_clash as C  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_sheet_roles as R  # noqa: E402
from lib import plan_sleeve_titles as N  # noqa: E402
from lib import plan_stacks as S  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402

ORD = {1: "1ST", 2: "2ND", 3: "3RD", 4: "4TH", 5: "5TH", 6: "6TH"}


def sheet(number, title):
    return {"page_id": number, "sheet_number": number, "sheet_title": title, "file_id": "f", "file_name": "made-up.pdf", "page_number": 1, "discipline": number[0]}


ARCH = [sheet("A-100", "CELLAR FLOOR PLAN")] + [sheet(f"A-10{i}", f"{o} FLOOR PLAN") for i, o in ORD.items()]
TITLES = [("2ND FL. PLUMBING PLAN", "2"), ("PLUMBING PLAN - FLOORS 2-3", "23"), ("TYPICAL FLOOR PLUMBING PLAN (3RD-6TH)", "3456"), ("2ND FLOOR PLUMBING PLAN", "2"),
          ("CELLAR PLUMBING PLAN", None)]


def pairs(plumbing, arch=ARCH):
    """[(the plumbing sheet, the architect's, what a row of the pair says of floors)] as the reading of pipes makes them, and the refusals."""
    got = S.pair_by_title_level(plumbing, arch)
    typ = {(id(p), id(a)): t for p, a, t in got["typical"]}
    return [(p, a, S.floor_marks(got["floors"].get((id(p), id(a))), a, typ.get((id(p), id(a))))) for p, a, _o in got["pairs"]], got


def rows(p, a, marks, xy=(100, 100)):
    """One pipe of the sheet, as it is stored for this pair."""
    r = M.riser("2", "S-1", "sanitary", *xy, '4" UP&DN')
    return dict(r, a_sheet=a, arch_sheet=a["sheet_number"], sheet_title=p["sheet_title"], plumbing_sheet=p["sheet_number"], plumbing_page_id=p["page_id"], tag_letter="S", tag_number="1",
                registration=dict(r["registration"], margin=9.0), pipe_drawn="solid", aim_off_pt=0.0, tag_read="letter: S x9 of 9 renderings; number 1: 1 x9 of 9 renderings", **marks)


@pytest.mark.parametrize("title,floors", TITLES)
def test_every_reader_reads_the_same_floors(title, floors):
    want = list(floors) if floors else ["cellar"]
    read = {"sleeves": N.floor_keys(title), "clash": K.floor_keys(title), "takeoff": R.title_levels(title)}
    assert {k: [str(f).lower() for f in v] for k, v in read.items()} == dict.fromkeys(read, want), read


@pytest.mark.parametrize("title,floors", [t for t in TITLES if t[1]])
def test_the_pipe_is_on_each_floor_of_the_title_once(title, floors):
    p = sheet("P-103" if len(floors) > 1 else "P-102", title)
    got, whole = pairs([p])
    assert [a["sheet_number"] for _p, a, _m in got] == [f"A-10{f}" for f in floors], whole["refused"]
    stored = [rows(*g) for g in got]
    # the clash check compares the pipes of one architect's plan with the frames laid on it: a row for each floor, on that floor's plan
    for r, f in zip(stored, floors):
        assert r["a_sheet"]["sheet_number"] == f"A-10{f}" and C.on_floor(r, f"FLOOR_{f}")
    # the sleeve drawing: one hole on each floor, and none on another
    docs = {d["floor"]["key"]: d for d in M.P.build_floors(plumbing=stored, structure=[dict(m, a_sheet=ARCH[int(f)]) for f in floors for m in M.columns(f)],
                                                          scales={f"A-10{f}": M.PPI for f in floors}, grids={f"S{f}": M.GRID for f in floors})}
    assert {k: M.tags(d) for k, d in docs.items() if M.tags(d)} == {f: ["S-1"] for f in floors}
    # the takeoff: a location a floor
    lines = T.stack_lines(stored, {})
    assert sum(int(ln.qty or 0) * (len(ln.typical) or 1) for ln in lines.lines) == len(floors), (lines.lines, lines.refused)


def test_a_typical_sheet_on_one_typical_plan_is_one_drawing_for_its_floors():
    p, a = sheet("P-103", "TYPICAL FLOOR PLUMBING PLAN (3RD-6TH)"), sheet("A-103", "3RD-6TH FLOOR PLAN")
    got, whole = pairs([p], [ARCH[1], a])
    assert [x["sheet_number"] for _p, x, _m in got] == ["A-103"], whole["refused"]
    r = rows(*got[0])
    assert M.P._floors_of_sheet(r, {}) == list("3456") and all(C.on_floor(r, f"FLOOR_{f}") for f in "3456") and not C.on_floor(r, "FLOOR_2")
    line, = T.stack_lines([r], {}).lines
    assert int(line.qty) * len(line.typical) == 4


GROUND = [sheet("A-100", "GROUND FLOOR PLAN"), sheet("A-101", "2ND FLOOR PLAN"), sheet("A-102", "3RD FLOOR PLAN")]


def test_a_floor_known_by_a_name_only_goes_with_the_one_plan_of_that_name():
    got, _ = pairs([sheet("P-100", "GROUND FLOOR PLUMBING PLAN"), sheet("P-101", "2ND FLOOR PLUMBING PLAN"), sheet("P-102", "3RD FLOOR PLUMBING PLAN")], GROUND)
    assert sorted((p["sheet_number"], a["sheet_number"]) for p, a, _m in got) == [("P-100", "A-100"), ("P-101", "A-101"), ("P-102", "A-102")]


@pytest.mark.parametrize("numbers,why", [(("P-100", "P-101"), "very same title"), (("P-103",), "cross")])
def test_a_name_that_stands_twice_or_out_of_its_place_is_not_paired(numbers, why):
    got, whole = pairs([sheet(n, "GROUND FLOOR PLUMBING PLAN") for n in numbers] + ([sheet("P-101", "2ND FLOOR PLUMBING PLAN")] if len(numbers) == 1 else []) + [sheet("P-102", "3RD FLOOR PLUMBING PLAN")], GROUND)
    assert "A-100" not in [a["sheet_number"] for _p, a, _m in got]
    assert all(any(p["sheet_number"] == n and why in w for p, w in whole["refused"]) for n in numbers), whole["refused"]


def test_a_name_no_plan_of_the_architect_has_is_refused_and_said():
    got, whole = pairs([sheet("P-100", "GROUND FLOOR PLUMBING PLAN")])
    assert not got and whole["refused"]


@pytest.mark.parametrize("titled", [True, False])
def test_a_floor_of_the_title_with_no_plan_is_said_on_that_floors_drawing(titled):
    p = sheet("P-102", "PLUMBING PLAN - FLOORS 2-3")
    got, whole = pairs([p], [ARCH[1], ARCH[2], ARCH[4]])               # the architect's file has no 3rd floor plan
    (q, level, reason), = whole["floors_refused"]
    assert [a["sheet_number"] for _p, a, _m in got] == ["A-102"] and q is p and level == "FLOOR_3"
    lost = dict(S.sheet_row("filed", p, "floor_not_placed", reason), floors=[level])
    docs = {d["floor"]["key"]: d for d in M.P.build_floors(plumbing=[rows(*got[0]), lost], structure=[dict(m, a_sheet=ARCH[int(f)]) for f in "23" for m in M.columns(f)],
                                                          scales={"A-102": M.PPI, "A-103": M.PPI}, grids={f"S{f}": M.GRID for f in "23"}, titles={"P-102": p["sheet_title"]} if titled else {})}
    assert M.tags(docs["2"]) == ["S-1"] and not M.tags(docs["3"])
    used, = [x for x in docs["3"]["sheets_used"] if x["sheet_number"] == "P-102"]
    assert "titled for floor 3" in str(used["lineup"]["why_not"]), used
