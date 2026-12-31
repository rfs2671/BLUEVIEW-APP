"""A PIPE THAT DROPS TO ITS FIXTURE ENDS THERE and needs no hole; one the drawings show going on keeps its hole and is told to the engineer. Made-up drawings only."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_diagram_gives_the_pipe_its_size as RD  # noqa: E402
import test_sleeve_shop_drawing_places as T  # noqa: E402
from lib import plan_clash_beam_floor as BF  # noqa: E402
from lib import plan_drops as DR  # noqa: E402
from lib import plan_model3d_systems as M  # noqa: E402
from lib import plan_riser_sizes as RS  # noqa: E402
from lib import plan_stacks as ST  # noqa: E402
from lib import plan_takeoff_pipes as TP  # noqa: E402

YS = {"3": 100.0, "2": 200.0, "1": 300.0}


def diagram(*risers, sheet="P-501", services=("cold water", "hot water")):
    """A riser diagram as it is read: (tag, service, the floors it passes, [the floors it stops on, how])."""
    return {"sheet": sheet, "why": None, "diagrams": [{"title": "WATER RISER DIAGRAM", "services": list(services), "floors": ["3", "2", "1"], "risers": [
        {"tag": t, "service": s, "at": [0.0, 0.0], "sizes": [], "doubt": [], "passes": list(p), "joints": [], "lines": YS, "why": None, **({"stops": [{"floor": f, "how": h} for f, h in st]} if st else {})} for t, s, p, st in risers]}]}


def row_of(f, tag, x, lines, **k):
    n = len(lines) if "size" not in k else k["size"]
    row = dict(row_size=n, note_lines=list(lines), pipe_systems=[], tag_system=None, note_strokes=None, group_systems=None, system=None)
    return [dict(T.riser(f, tag, None, x + 5 * i, 100, None, tag_at=(x * T.PPI + 60, 150.0)), **row, row_index=i) for i in range(n)]


# ── one pipe of its own ────────────────────────────────────────────────────

@pytest.mark.parametrize("service, letters", [("cold water", "CW"), ("hot water", "HW"), ("gas", "G")])
def test_a_drop_ends_at_its_fixture_and_gets_no_hole(service, letters):
    d = T.build([T.riser("1", "P-9", "sanitary", 300, 100, '4" S UP'), T.riser("2", "P-1", service, 100, 100, f"{letters} DROP")])["2"]
    assert T.tags(d) == [] and T.why(d, "P-1") == f"{letters} DROP on P-102: ends at the fixture, so no hole"
    assert not [q for q in d["questions"] if q["id"].startswith("pass:")]


def test_the_drop_of_a_drain_goes_down_through_the_slab_as_before():
    assert T.tags(T.build([T.riser("2", "S-1", "sanitary", 100, 100, '4" S DROP')])["2"]) == ["S-1"]


@pytest.mark.parametrize("tag, x", [("P-1", 160), (None, 101)])
def test_a_drop_the_floor_below_sends_up_keeps_its_hole_and_is_told_to_the_engineer(tag, x):
    """By its number, or by its place."""
    d = T.build([T.riser("1", tag, "gas", x, 100, "G UP"), T.riser("2", tag, "gas", 100, 100, "G DROP")])["2"]
    s, = d["sleeves"]
    t = next(t for t in d["trouble"] if t["kind"] == "label")
    assert t["of"] == [s["no"]] and 'P-102 says "G DROP"' in t["text"] and "P-101" in t["text"] and "should say DN" in t["text"]


def test_a_drop_that_a_riser_diagram_takes_through_the_floor_keeps_its_hole():
    rows = [T.riser("1", "P-9", "sanitary", 300, 100, '4" S UP'), T.riser("2", "P-1", "cold water", 100, 100, "CW DROP")]
    d = T.build(rows, riser_sheets=[diagram(("P-1", "cold water", ["3", "2"], []))])["2"]
    assert T.tags(d) == ["P-1"] and any("P-501 draws it through this floor" in t["text"] for t in d["trouble"])
    d = T.build(rows, riser_sheets=[diagram(("P-1", "cold water", ["3"], [("2", "above")]))])["2"]
    assert T.tags(d) == [] and T.why(d, "P-1").endswith("no hole; P-501 ends it on this floor too")


def test_a_diagram_without_numbers_proves_nothing_and_that_is_said():
    bare = {"sheet": "P-506", "why": "its risers carry no tags", "diagrams": [{"title": "GAS RISER DIAGRAM", "services": ["gas"], "floors": ["3", "2", "1"], "risers": []}]}
    d = T.build([T.riser("1", "P-1", "gas", 100, 100, "G UP"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")], riser_sheets=[bare])["2"]
    assert any("P-506 prints no riser numbers, so it could not be matched to this riser" in t["text"] for t in d["trouble"])


# ── a row of pipes ─────────────────────────────────────────────────────────

def test_in_a_row_no_circle_is_drawn_as_certain_and_one_answer_settles_it():
    lines = ["V UP & DN", "S UP & DN", "CW & HW DROP", "ST UP & DN"]
    rows = [T.riser("1", "P-9", "sanitary", 300, 100, '4" S UP')] + row_of("2", "P-4", 100, lines, size=5)
    d = T.build(rows)["2"]
    assert len(d["sleeves"]) == 5 and all(any("2 of these 5 are drops" in c for c in s["doubt"]) for s in d["sleeves"])
    assert any("5 holes to confirm" in n and "3 of these 5 pipes go through" in n for n in d["notes"])
    assert [q["id"] for q in d["questions"] if q["id"] == "row_order" or q["id"].startswith("pass:")] == ["row_order"]
    d = T.build(rows, answers={"row_order": "yes"})["2"]
    assert [s["service"] for s in d["sleeves"]] == ["vent", "sanitary", "storm"]
    assert sorted(n["reason"] for n in d["not_placed"] if n["tag"] == "P-4") == ["CW DROP on P-102: ends at the fixture, so no hole", "HW DROP on P-102: ends at the fixture, so no hole"]


@pytest.mark.parametrize("seed", range(12))
def test_no_pipe_of_a_row_that_goes_down_is_ever_lost(seed):
    r = random.Random(seed)
    lines = [f"{s} {r.choice(['UP & DN', 'DN'])}" for s in r.sample(["V", "S", "ST"], r.randint(1, 3))]
    down = len(lines)
    lines += [f"{s} DROP" for s in r.sample(["CW", "HW", "G"], r.randint(1, 3))]
    r.shuffle(lines)
    d = T.build(row_of("2", "P-1", 100, lines))["2"]
    assert len(d["sleeves"]) == len(lines) and all(s["doubt"] for s in d["sleeves"])
    d = T.build(row_of("2", "P-1", 100, lines), answers={"row_order": "yes"})["2"]
    assert len(d["sleeves"]) == down and sum("ends at the fixture" in n["reason"] for n in d["not_placed"]) == len(lines) - down


# ── the plans against the riser diagram ────────────────────────────────────

def test_a_pipe_two_plans_show_is_kept_where_the_diagram_ends_it_and_the_engineer_gets_one_item():
    rows = [T.riser(f, t, "cold water", x, 100, w) for t, x in (("P-1", 100), ("P-2", 200), ("P-3", 300)) for f, w in (("1", "CW UP"), ("2", "CW UP & DN"))]
    d = T.build(rows, riser_sheets=[diagram(("P-1", "cold water", ["3"], [("2", "above")]), ("P-2", "cold water", ["3"], [("2", "at")]), ("P-3", "cold water", ["3"], []))])["2"]
    assert T.tags(d) == ["P-1", "P-2", "P-3"]
    marked = {s["tag"] for s in d["sleeves"] if any("riser diagram P-501 ends it" in c for c in s["doubt"])}
    t, = [t for t in d["trouble"] if t["kind"] == "diagram"]
    assert marked == {"P-1", "P-2"} and "P-1 and P-2" in t["text"] and "from above" in t["text"] and "P-3" not in t["text"] and not t["certain"]


# ── where a pipe of a diagram ends ─────────────────────────────────────────

def stops(*pipes, more=()):
    """`pipes`: (x, number, the height its line ends at)."""
    drawn, words = list(more), []
    for x, n, foot in pipes:
        d, w = RD.tag(x, 150, "V", n)
        drawn += [d, RD.E.lines((x, 161), (x, 176), width=0.3), RD.pipe(x, 180, foot)]
        words += w + [RD.word('3"', x + 4, 240)]
    got = RS.read(RD.sheet("VENT RISER DIAGRAM", drawn, words), "P-503")
    return {q["tag"]: [(e["floor"], e["how"]) for e in q.get("stops") or ()] for d in got["diagrams"] for q in d["risers"]}


FL = dict(RD.FLOORS)
SECOND = next(y for n, y in RD.FLOORS if n.startswith("SECOND"))
THIRD = next(y for n, y in RD.FLOORS if n.startswith("THIRD"))
STOREY = SECOND - THIRD


def test_a_pipe_ends_on_a_floor_only_when_it_comes_down_to_its_line():
    got = stops((300, "1", SECOND - 0.2 * STOREY), (500, "2", SECOND), (700, "3", SECOND - 0.6 * STOREY), (900, "4", SECOND + 0.5 * STOREY))
    assert got["V-1"] == [("2", "above")] and got["V-2"] == [("2", "at")] and got["V-3"] == [] and ("2", "above") not in got["V-4"]


def test_a_line_that_is_broken_off_and_goes_on_is_no_end():
    x, on = 300, SECOND + 0.1 * STOREY
    assert stops((x, "1", SECOND - 0.15 * STOREY), more=[RD.E.lines((x, on), (x, on + 40), width=RD.PIPE)])["V-1"] == []


# ── what the others make of it ─────────────────────────────────────────────

def stamped(*rows, risers=()):
    got = DR.stamp([dict(r, level=f"FLOOR_{r['plumbing_sheet'][-1]}", footprint_arch={"x": r["at_arch"][0], "y": r["at_arch"][1], "r": 3.0}) for r in rows], lambda: list(risers))
    return {(r["plumbing_sheet"], r["tag_id"]): r.get("drop") for r in got}


def test_only_a_drop_that_is_shown_to_end_is_stamped():
    low, drop = T.riser("1", "P-1", "hot water", 100, 100, "HW DN"), T.riser("2", "P-1", "hot water", 100, 100, "HW DROP")
    assert stamped(low, drop)[("P-102", "P-1")]["service"] == "hot water"
    assert stamped(drop)[("P-102", "P-1")] is None                                            # nothing was looked at: nothing is left out for it
    assert stamped(T.riser("1", "P-1", "hot water", 100, 100, "HW UP"), drop)[("P-102", "P-1")] is None
    assert stamped(low, drop, risers=[diagram(("P-1", "hot water", ["3", "2"], []))])[("P-102", "P-1")] is None
    assert stamped(drop, risers=[diagram(("P-1", "hot water", ["3"], [("2", "above")]))])[("P-102", "P-1")]


def test_the_riser_sheets_are_not_opened_when_no_drop_is_there():
    def never():
        raise AssertionError("opened")
    rows = [T.riser("2", "P-1", "hot water", 100, 100, "HW UP & DN")]
    assert DR.stamp(rows, never) == rows


def test_a_drop_meets_no_beam_and_falls_through_no_floor():
    t = {"row": {"drop": {"line": "HW DROP", "service": "hot water", "why": "x"}, "note_lines": ["HW DROP"]}, "footprint_arch": {"x": 1.0, "y": 1.0, "r": 1.0}, "system": "hot water"}
    f = BF.Floors([("filed", "A2", ["2"], 1.5)], lambda *_: [], lambda *_: [])
    assert f.for_beams("filed", "A2", "2", [t], 1.5) == [] and len(f.for_beams("filed", "A2", "2", [dict(t, row={"note_lines": None})], 1.5)) == 1
    assert M.goes_down(t["row"]) == {"hot water": False}


def test_the_takeoff_counts_no_pipe_through_the_slab_for_a_drop():
    rows = [T.riser("1", "P-1", "hot water", 100, 100, "HW DN"), T.riser("2", "P-1", "hot water", 100, 100, "HW DROP"), T.riser("2", "P-2", "hot water", 200, 100, "HW DN")]
    held = {"risers": [diagram(("P-1", "hot water", ["1"], []), ("P-2", "hot water", ["2"], []), services=("hot water",))], "scales": {"A1": T.PPI, "A2": T.PPI}, "titles": {}}
    by = {r.tag: r for r in TP.read(held, rows)["risers"]}
    assert "2" not in by["P-1"].crossed and by["P-1"].plan["2"].get("drops") and by["P-2"].crossed["2"] == "both"


# ── the reading ────────────────────────────────────────────────────────────

def test_a_two_with_a_foot_is_never_a_seven():
    two = [[(0.2, 2.0), (1.0, 0.0), (4.0, 0.0), (5.0, 2.0), (0.0, 9.0), (5.0, 9.0)]]
    seven = [[(0.0, 0.0), (5.0, 0.0), (1.5, 9.0)]]
    crossed = [[(0.0, 0.0), (5.0, 0.0), (1.5, 9.0)], [(1.0, 4.5), (4.5, 4.5)]]
    one = [[(1.0, 2.0), (2.5, 0.0), (2.5, 9.0)], [(0.0, 9.0), (5.0, 9.0)]]
    assert [ST.is_two(c) for c in (two, seven, crossed, one)] == [True, False, False, False]


def test_a_line_that_names_two_pipes_counts_as_two():
    assert DR.pipes_named(["V UP & DN", "CW & HW DROP", "(2) HW DROP", "ST UP & DN"]) == 6
    assert DR.pipes_named(["S UP & DN", "CW UP & DN"]) == 2


def test_a_line_for_two_pipes_takes_the_circle_that_stands_a_slot_apart():
    """Three circles that touch and a fourth a slot further on: three lines that name four pipes."""
    import test_a_layerless_riser_is_followed_by_ink as L
    of = lambda *notes: len(L.ACircleApartFromTheRow()._go(list(notes))["circles"])                   # noqa: E731
    assert of("V UP", "S UP", "CW & HW DROP") == 4 and of("V UP", "S UP", "CW DROP") == 3


def test_what_the_engineer_is_told_is_printed_in_every_file():
    from lib import plan_sleeve_dxf as DXF, plan_sleeve_sheet as H, plan_sleeve_xlsx as X
    d = T.build([T.riser("1", "P-1", "gas", 100, 100, "G UP"), T.riser("2", "P-1", "gas", 100, 100, "G DROP")])["2"]
    assert any("should say DN" in t["text"] for t in d["trouble"])
    assert H.pdf([d], {})[:4] == b"%PDF" and X.workbook([d]) and DXF.dxf(d)


@pytest.mark.parametrize("breaks", [False, True])
def test_a_riser_sheet_is_closed_after_it_is_read(breaks, monkeypatch):
    from lib import plan_riser_sizes as RS
    shut = []

    class Page:
        def close(self):
            shut.append(1)

    def read(pg, *_a):
        if breaks:
            raise ValueError("not readable")
        return {"sheet": "P-300"}
    monkeypatch.setattr(RS, "read", read)
    got = RS.sheets([{"page_id": "r", "sheet_number": "P-300", "sheet_title": "PLUMBING RISER DIAGRAM", "discipline": "PL"}], lambda _p: Page())
    assert shut == [1] and len(got) == (not breaks)
