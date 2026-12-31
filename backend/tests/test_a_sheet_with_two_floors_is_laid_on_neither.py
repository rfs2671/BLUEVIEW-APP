"""A SHEET THAT DRAWS THE PLANS OF TWO FLOORS IS LAID WHOLE ON NEITHER. An office draws the 2nd floor's plumbing under the 3rd floor's on one sheet, and the architect
draws the 1st floor over the 2nd: laid whole, the pipes of one floor got holes in the slab of another. Such a plumbing sheet gives no hole, and neither does anything
laid on such an architect's sheet; a mechanical or sprinkler sheet gives those that the title printed at a drawing AND the line-up both give the floor. Everything
else says which sheet it is and why. A plan with a detail, a riser diagram or a key plan beside it is one plan. Made-up drawings only."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_each_plan_of_a_sheet_lies_on_its_own_floor as E  # noqa: E402
from test_grid_lines_and_stroke_lettering import write  # noqa: E402
from lib import plan_sheet_pieces as PC  # noqa: E402
from lib import plan_sleeve_ducts as DU  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

ONE, TWO, PPI = E.ONE, E.TWO, E.PPI
TELL = "draws the plans of two floors, and the app can't yet tell their holes apart"


def plan(*drawn, title="FLOOR", **size):
    """A sheet: (floor, place, title) for each plan on it."""
    p = E.Page(**size)
    for f, at, t in drawn:
        p.walls(f, *at)
        if t:
            p.titled(t, at[0], at[1] + E.UNDER)
    return p


def pipe(sheet, title, f, a, at, tag, dy=0.0, note='4" UP&DN'):
    """A riser of a plumbing sheet that was laid whole on an architect's sheet, `dy` lower on its own paper."""
    a_sheet = {"page_id": a, "sheet_number": a, "sheet_title": f"FLOOR {f}", "file_id": a, "file_name": "made-up.pdf", "page_number": 1}
    reg = {"usable": True, "refused": None, "dx": 0.0, "dy": dy, "scale": 1.0, "rms_in": 0.002, "max_in": 0.01, "margin": 4.0, "anchor_fraction": 0.5, "anchors": 200}
    return {"record_type": "stack", "track": "filed", "plumbing_sheet": sheet, "plumbing_page_id": sheet, "sheet_title": title, "plumbing_file": "made-up.pdf", "plumbing_page": 1, "a_sheet": a_sheet,
            "arch_page_id": a, "floors": [f"FLOOR_{f}"], "status": "located", "stack_at": list(at), "tag_at": [at[0] + 20, at[1]], "at_arch": [at[0], at[1] - dy], "tag_id": tag, "tag_read": True,
            "tag_system": "sanitary", "pipe_systems": ["sanitary"], "row_index": None, "note_lines": [note], "note": note, "registration": reg, "placement_refused": None}


def docs(pages, refs, rows):
    """The floors' documents of the real reading of these sheets."""
    def open_page(r):
        return pages[str(r["page_id"])]
    held = P.read_sheets(plumbing=rows, structure=[], scales={r["page_id"]: PPI for r in refs if r["discipline"] == "AR"}, pages=refs, open_page=open_page)
    held["shifts"] = [[a, b, v] for (a, b), v in held["shifts"].items()]
    held = {"plumbing": rows, "structure": [], **held}
    held["trades"] = DU.read_sheets(held, refs, open_page)
    return {d["floor"]["key"]: d for d in S.floors(S.unpack(S.pack(held)))}


def said(d):
    return " ".join([str(d["reason"]), *d["not_read"], *(n["reason"] for n in d["not_placed"] + (d.get("duct_info") or {}).get("not_placed", []))])


A1, A2, A3 = (E.ref(f"A-10{n}", f"{w} FLOOR PLAN", "AR") for n, w in ((1, "FIRST"), (2, "SECOND"), (3, "THIRD")))
ARCH = {"A-101": plan(("1", ONE, "FIRST FLOOR PLAN")), "A-102": plan(("2", ONE, "SECOND FLOOR PLAN")), "A-103": plan(("3", ONE, "THIRD FLOOR PLAN"))}
BOTH = "2ND FLOOR & 3RD FLOOR PLUMBING PLAN"
SINGLE = [pipe("P-201", "1ST FLOOR PLUMBING PLAN", "1", "A-101", (300, 150), "S-1", note='4" UP')]
P1 = {"P-201": plan(("1", ONE, "1ST FLOOR PLUMBING PLAN"))}
RP1 = E.ref("P-201", "1ST FLOOR PLUMBING PLAN", "PL")


def two_plans(titles=("3RD FLOOR PLUMBING PLAN", "2ND FLOOR PLUMBING PLAN")):
    """The 3rd floor over the 2nd on one plumbing sheet, laid whole on the 2nd floor's plan: the pipes of the 3rd fall outside or on the wrong rooms."""
    pages = {**ARCH, **P1, "P-202": plan(("3", ONE, titles[0]), ("2", TWO, titles[1]))}
    rows = SINGLE + [pipe("P-202", BOTH, f, a, at, t, dy) for f, a, dy in (("2", "A-102", TWO[1] - ONE[1]), ("3", "A-103", 0.0)) for at, t in (((300, 150), "S-1"), ((600, 150 + TWO[1] - ONE[1]), "S-2"))]
    return pages, [A1, A2, A3, RP1, E.ref("P-202", BOTH, "PL")], rows


def test_a_plumbing_sheet_with_two_floors_gives_no_hole_to_either_and_says_why():
    d = docs(*two_plans())
    for f in "23":
        assert not d[f]["sleeves"] and d[f]["status"] == "refused"
        assert f"P-202 was not used: it {TELL}" in d[f]["reason"].replace("P-202.00", "P-202")
        left = [n for n in d[f]["not_placed"] if n["sheet"] == "P-202"]
        assert {n["tag"] for n in left} == {"S-1", "S-2"} and all(f"sheet P-202 {TELL}" in n["reason"] or "P-202" in n["reason"] for n in left)
        assert all("lined up" not in n["reason"] for n in left)
        sheet = H.sheets(H.in_plain_words(d[f]), {}, {"project": "Made-up building"})
        assert sheet["pages"] and TELL in " ".join(str(d[f]["sheets_used"]).split())
    assert not any("P-202" in str(r["source"]) for x in d.values() for r in x["sleeves"])


@pytest.mark.parametrize("titles", [("3RD FLOOR PLUMBING PLAN",) * 2, ("2ND FLOOR PLUMBING PLAN",) * 2, ("3RD FLOOR PLUMBING PLAN", None), ("4TH FLOOR PLUMBING PLAN", "2ND FLOOR PLUMBING PLAN")])
def test_titles_that_disagree_with_the_sheets_own_are_no_reason_to_use_it(titles):
    d = docs(*two_plans(titles))
    assert not d["2"]["sleeves"] and not d["3"]["sleeves"] and "P-202" in d["2"]["reason"]


def test_titles_that_do_not_tell_the_two_plans_apart_are_no_reason_to_use_the_sheet():
    d = docs(*two_plans(("PLUMBING PLAN", None)))
    assert not d["2"]["sleeves"] and not d["3"]["sleeves"] and "may draw the plans of more than one floor" in d["2"]["reason"]


def test_one_plan_for_two_floors_is_laid_on_both():
    t = "2ND THRU 3RD FLOOR PLUMBING PLAN"
    pages = {**ARCH, **P1, "P-202": plan(("2", ONE, t))}
    rows = SINGLE + [pipe("P-202", t, f, f"A-10{f}", (300, 150), "S-1") for f in "23"]
    d = docs(pages, [A1, A2, A3, RP1, E.ref("P-202", t, "PL")], rows)
    assert [s["tag"] for s in d["2"]["sleeves"]] == ["S-1"] and [s["tag"] for s in d["3"]["sleeves"]] == ["S-1"]


def test_nothing_is_laid_on_an_architects_sheet_with_two_floors():
    both = E.ref("A-100", "PROPOSED FIRST AND SECOND FLOOR PLANS", "AR")
    pages = {**ARCH, **P1, "A-100": plan(("1", ONE, "FIRST FLOOR PLAN"), ("2", TWO, "SECOND FLOOR PLAN")), "P-202": plan(("2", ONE, "2ND FLOOR PLUMBING PLAN")),
             "SP-202": sprinkler(("2", ONE, "2ND FLOOR PLAN", True))}
    rows = [dict(r, a_sheet=dict(r["a_sheet"], page_id="A-100", sheet_number="A-100", sheet_title=both["sheet_title"]), arch_page_id="A-100")
            for r in SINGLE + [pipe("P-202", "2ND FLOOR PLUMBING PLAN", "2", "A-100", (300, 150), "S-1")]]
    d = docs(pages, [both, RP1, E.ref("P-202", "2ND FLOOR PLUMBING PLAN", "PL"), E.ref("SP-202", "2ND FLOOR SPRINKLER PLAN", "SP")], rows)["2"]
    assert not d["sleeves"] and not d["ducts"] and "sheet A-100 draws the plans of two floors" in d["reason"].replace("Sheet", "sheet")
    assert any(n["sheet"] == "SP-202" and "A-100 draws the plans of two floors" in n["reason"] for n in d["duct_info"]["not_placed"])


def roof_sheet(lots=0, small=True):
    """An architect's roof plan that fills the sheet, and (when `small`) a bulkhead in the corner beside it; a section line runs through both."""
    p = E.Page()
    x0, y0, x1, y1 = 480.0, 40.0, 1150.0, 640.0
    for i in range(24):
        p.line((x0 + i * (x1 - x0) / 23, y0), (x0 + i * (x1 - x0) / 23, y1), layer="A-WALL")
    for i in range(20):
        p.line((x0, y0 + i * (y1 - y0) / 19), (x1, y0 + i * (y1 - y0) / 19), layer="A-WALL")
    p.titled("ROOF PLAN", x0, y1 + 20)
    if small:
        for i in range(9):
            p.line((60 + 40 * i, 150), (60 + 40 * i, 300), layer="A-WALL")
        for i in range(6):
            p.line((60, 150 + 30 * i), (380, 150 + 30 * i), layer="A-WALL")
        p.line((40, 220), (1170, 220), layer="A-SECT")
        p.titled("BULKHEAD PLAN", 60, 320)
    return p


def test_an_architects_roof_plan_with_its_bulkhead_in_the_corner_is_one_plan_and_two_under_each_other_are_not():
    assert PC.of_several_floors(roof_sheet(), "PROPOSED ROOF PLAN", trade=False) is None
    # a trade's sheet with the same drawings has pipes on both
    assert PC.of_several_floors(roof_sheet(), "ROOF PLUMBING PLAN", trade=True)
    # two plans of a size, whatever the sheet is called, and with lot lines through both
    p = plan(("1", ONE, "FIRST FLOOR PLAN"), ("2", TWO, "SECOND FLOOR PLAN"))
    for x in (150.0, 1050.0):
        p.line((x, 20.0), (x, 880.0), layer="C-LOT")
    for title in ("FIRST FLOOR PLAN", "FIRST AND SECOND FLOOR PLANS"):
        assert PC.of_several_floors(p, title, trade=False), title


# ── mechanical and sprinkler: the title and the line-up ─────────────────────

def sprinkler(*drawn, **size):
    """Plans of sprinkler pipes: (floor, place, title, whether a riser stands on it). The titles are drawn as strokes, as an office's own lettering is."""
    p = plan(*(x[:2] + (None,) for x in drawn), **size)
    for _f, at, t, riser in drawn:
        for i, line in enumerate((t, "SCALE 1/8 1-0") if t else ()):
            for poly in write(line, at[0], at[1] + E.UNDER + 16 * i, 9.0):
                p.line(*poly, layer="FP-TEXT")
        if riser:
            x, y = at[0] + 500, at[1] + 120
            p.ring(x, y, 3.0, slash=True)
            p.note(x + 40, y + 60, ['2" UP/DN'], to=((x, y), 3.0))
    return p


SP = "SECOND & THIRD FLOOR FIRE SPRINKLER PLANS"


def pipes_of_every_floor():
    pages = {**ARCH, **P1, **{f"P-20{f}": plan((f, ONE, f"{f}{'ND' if f == '2' else 'RD'} FLOOR PLUMBING PLAN")) for f in "23"}}
    names = {"2": "2ND FLOOR PLUMBING PLAN", "3": "3RD FLOOR PLUMBING PLAN"}
    return pages, [A1, A2, A3, RP1] + [E.ref(f"P-20{f}", t, "PL") for f, t in names.items()], SINGLE + [pipe(f"P-20{f}", t, f, f"A-10{f}", (300, 150), "S-1") for f, t in names.items()]


def test_a_riser_stays_where_the_title_and_the_line_up_give_one_floor():
    """The shape of a set in use: the 2nd floor's plan under the 3rd floor's on one sprinkler sheet, a riser at one place of both."""
    pages, refs, rows = pipes_of_every_floor()
    pages["SP-202"] = sprinkler(("3", ONE, "3RD FLOOR PLAN", True), ("2", TWO, "2ND FLOOR PLAN", True))
    d = docs(pages, refs + [E.ref("SP-202", SP, "SP")], rows)
    for f, at in (("2", TWO), ("3", ONE)):
        (r,) = d[f]["ducts"]
        assert r["kind"] == "sprinkler" and r["size"]["text"] == '2"' and r["at_pt"] == pytest.approx([620, 180], abs=1.0)
        assert r["source"]["sheet"] == "SP-202" and r["source"]["at_sheet_pt"] == pytest.approx([at[0] + 500, at[1] + 120], abs=1.0)
        assert len(d[f]["sleeves"]) == 1 and TELL not in said(d[f])


@pytest.mark.parametrize("titles", [("2ND FLOOR PLAN", "3RD FLOOR PLAN"), ("SUPPLY PLAN", "SUPPLY PLAN"), (None, None)])
def test_a_riser_goes_where_they_do_not_and_the_pipes_of_the_floor_stay(titles):
    """The two titles stand under each other's plan, or name no floor, or there are none."""
    pages, refs, rows = pipes_of_every_floor()
    pages["SP-202"] = sprinkler(("3", ONE, titles[0], True), ("2", TWO, titles[1], True))
    d = docs(pages, refs + [E.ref("SP-202", SP, "SP")], rows)
    for f in "23":
        assert not d[f]["ducts"] and len(d[f]["sleeves"]) == 1
        left = [n for n in d[f]["duct_info"]["not_placed"] if n["sheet"] == "SP-202" and not n["settled"]]
        assert left and all("SP-202 was not used: it " in n["reason"] and ("two floors" in n["reason"] or "more than one floor" in n["reason"]) for n in left)
        assert any("SP-202" in t and "WAS NOT USED" in t for t in d[f]["not_read"])


# ── what is one plan ────────────────────────────────────────────────────────

def beside(p, what, r):
    """Something else on the sheet of a plan."""
    if what == "detail":
        for i in range(6):
            p.box(300 + 30 * i, 560, 24, 60)
        p.titled("ENLARGED 1ST FLOOR BATHROOM PLAN", 280, 640, 'SCALE: 1/4" = 1\'-0"')
    elif what == "riser":
        for i in range(9):
            x = 150 + i * 95 + r.uniform(-10, 10)
            p.line((x, 480), (x, 800))
            for y in range(500, 800, 60):
                p.line((x, y), (x + r.uniform(20, 60), y))
        p.titled("SANITARY RISER DIAGRAM", 150, 850, "SCALE: N.T.S.")
    elif what == "key":
        p.box(1100, 600, 60, 40)
        p.titled("KEY PLAN", 1080, 640, "N.T.S.")


@pytest.mark.parametrize("what", ["nothing", "detail", "riser", "key"])
@pytest.mark.parametrize("trade", [True, False])
def test_a_plan_with_something_beside_it_is_one_plan(what, trade):
    r = random.Random(what)
    p = plan(("1", ONE, "1ST FLOOR PLUMBING PLAN"))
    beside(p, what, r)
    assert PC.of_several_floors(p, "1ST FLOOR PLUMBING PLAN", None, trade) is None
    t = "5TH, 6TH & 7TH FLOOR PLUMBING PLAN"
    q = plan(("5", ONE, t))
    beside(q, "riser" if what == "detail" else what, r)
    assert PC.of_several_floors(q, t, None, trade) is None


@pytest.mark.parametrize("seed", range(16))
def test_sheets_with_one_two_and_three_plans(seed):
    r = random.Random(seed)
    n = 1 + seed % 3
    floors = r.sample("12345678", n)
    word = {f: f + {"1": "ST", "2": "ND", "3": "RD"}.get(f, "TH") for f in floors}
    what = r.choice(["PLUMBING", "HVAC", "SPRINKLER"])
    p = plan(*((f, (120.0, 60.0 + 410.0 * i), f"{word[f]} FLOOR {what} PLAN") for i, f in enumerate(floors)), height=500.0 + 410.0 * (n - 1))
    title = " & ".join(f"{word[f]} FLOOR" for f in floors) + f" {what} PLAN" + "S" * (n > 1)
    for t in (title, f"{what} PLANS"):
        got = PC.of_several_floors(p, t, None)
        if n == 1:
            assert got is None
            continue
        assert got and {2: "two", 3: "three"}[n] + " floors" in got["why"] and [q["floors"] for q in got["pieces"]] == [[f] for f in floors] or len(got["pieces"]) == n
        for i, q in enumerate(sorted(got["pieces"], key=lambda q: q["box"][1])):
            assert q["floors"] == [floors[i]] and abs(q["box"][1] - (60.0 + 410.0 * i)) < 15


def test_what_runs_under_the_slab_beside_the_floor_on_it_is_two_plans():
    t = "UNDERGROUND & 1ST FLOOR PLUMBING PLAN"
    assert PC.of_several_floors(plan(("1", ONE, "UNDERGROUND PLUMBING PLAN"), ("1", TWO, "1ST FLOOR PLUMBING PLAN")), t, None)
    assert PC.of_several_floors(plan(("1", ONE, "1ST FLOOR SANITARY PLAN - UNDERGROUND")), "1ST FLOOR SANITARY PLAN - UNDERGROUND", None) is None
