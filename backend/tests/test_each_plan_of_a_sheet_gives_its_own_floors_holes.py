"""A SHEET THAT DRAWS THE PLANS OF TWO FLOORS, EACH UNDER ITS OWN PRINTED TITLE, IS TWO PLANS. The title printed at each drawing is the proof of its floor; the
line-up with the architect's plan can only refuse it. One drawing titled for two floors is one plan for both. A sheet whose titles do not tell its plans apart stays
whole and gives nothing. A floor whose holes have no grid dimensions says beside the draft notice that it is a sketch. Made-up drawings only."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_sheet_with_two_floors_is_laid_on_neither as N  # noqa: E402
from lib import plan_sleeve_dxf as DXF  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

ONE, TWO, E = N.ONE, N.TWO, N.E
WORD = {f: f + {"1": "ST", "2": "ND", "3": "RD"}.get(f, "TH") for f in "12345678"}


def split(pages, refs):
    from lib import plan_sheet_split as SP
    return SP.split(refs, lambda r: pages[str(r["page_id"])])


@pytest.mark.parametrize("seed", range(18))
def test_a_sheet_of_one_two_or_three_plans_is_read_as_the_plans_it_draws(seed):
    r = random.Random(seed)
    n, trade = 1 + seed % 3, r.choice([("P-3", "PLUMBING", "PL"), ("M-3", "HVAC", "ME"), ("SP-3", "SPRINKLER", "SP")])
    floors = r.sample("12345678", n)
    p = N.plan(*((f, (120.0, 60.0 + 410.0 * i), f"{WORD[f]} FLOOR {trade[1]} PLAN") for i, f in enumerate(floors)), height=500.0 + 410.0 * (n - 1))
    ref = E.ref(trade[0] + "00", " & ".join(f"{WORD[f]} FLOOR" for f in floors) + f" {trade[1]} PLAN", trade[2])
    got = split({ref["page_id"]: p}, [ref])
    if n == 1:
        assert got == {}
        return
    mine = sorted(got[ref["page_id"]], key=lambda q: q["piece"]["box"][1])
    assert [q["piece"]["floors"] for q in mine] == [[f] for f in floors] and [q["sheet_title"] for q in mine] == [f"{WORD[f]} FLOOR {trade[1]} PLAN" for f in floors]
    assert len({q["page_id"] for q in mine}) == n and all(q["sheet_number"] == ref["sheet_number"] for q in mine)
    from lib import plan_sheet_split as SP
    for i, q in enumerate(mine):                                      # each keeps what it draws, and its place on the paper
        assert abs(q["piece"]["box"][1] - (60.0 + 410.0 * i)) < 15 and SP.real(q["page_id"]) == ref["page_id"]
        assert SP.nearest(q["piece"], 300, 200.0 + 410.0 * i) and not any(SP.nearest(o["piece"], 300, 200.0 + 410.0 * i) for o in mine if o is not q)


@pytest.mark.parametrize("titles, whole", [
    (("PLUMBING PLAN", None), N.BOTH),                                                     # no floor at either
    (("3RD FLOOR PLUMBING PLAN", None), N.BOTH),                                           # one of them has no title
    (("3RD FLOOR PLUMBING PLAN", "3RD FLOOR PLUMBING PLAN"), N.BOTH),                      # both say the same floor
    (("4TH FLOOR PLUMBING PLAN", "2ND FLOOR PLUMBING PLAN"), N.BOTH)])                     # another floor than the sheet itself is titled for
def test_titles_that_do_not_prove_the_plans_leave_the_sheet_whole_and_refused(titles, whole):
    pages, refs, rows = N.two_plans(titles)
    assert split(pages, refs) == {}
    d = N.docs(pages, refs, rows)
    assert not d["2"]["sleeves"] and not d["3"]["sleeves"] and "P-202" in d["2"]["reason"]


def test_one_drawing_for_two_floors_is_one_plan():
    t = "2ND THRU 3RD FLOOR PLUMBING PLAN"
    assert split({"P-202": N.plan(("2", ONE, t))}, [E.ref("P-202", t, "PL")]) == {}
    both = E.ref("P-202", "1ST THRU 3RD FLOOR PLUMBING PLANS", "PL")
    got = split({"P-202": N.plan(("2", ONE, "2ND THRU 3RD FLOOR PLUMBING PLAN"), ("1", TWO, "1ST FLOOR PLUMBING PLAN"))}, [both])["P-202"]
    assert sorted(q["piece"]["floors"] for q in got) == [["1"], ["2", "3"]]


def named(block, listed):
    return dict(E.ref("P-202", "", "PL"), sheet_title=None, title_read={"status": "conflict", "sources": {"title_block": block, "drawing_list": listed}})


def test_two_titles_of_a_sheet_are_as_good_as_one_when_they_name_the_same_floors():
    pages = {"P-202": N.plan(("3", ONE, "3RD FLOOR PLUMBING PLAN"), ("2", TWO, "2ND FLOOR PLUMBING PLAN"))}
    got = split(pages, [named(N.BOTH, "PLUMBING 2ND & 3RD FLR PLAN")])["P-202"]
    assert all("two titles" in q["piece"]["note"] and "Both name the same floors" in q["piece"]["note"] for q in got)
    assert split(pages, [named(N.BOTH, "PLUMBING 3RD & 4TH FLOOR PLAN")]) == {}


def floors_of(pages, refs, rows):
    """The floors' documents, with every sheet that draws several plans read as the plans it draws."""
    from lib import plan_sheet_split as SP
    got = split(pages, refs)
    every = SP.with_pieces([("filed", refs)], got)[0][1]
    opened = SP.opener(lambda r: pages[str(r["page_id"])], every)

    class Pages(dict):
        def __missing__(self, k):
            return opened(next(q for q in every if q["page_id"] == k))
    return N.docs(Pages(), every, rows), {k: {q["piece"]["floors"][0]: q for q in v} for k, v in got.items()}


def test_each_plan_gives_its_holes_to_its_own_floor():
    pages, refs, _ = N.two_plans()
    pages["SP-202"] = N.sprinkler(("3", ONE, "3RD FLOOR PLAN", True), ("2", TWO, "2ND FLOOR PLAN", False))
    refs = refs + [E.ref("SP-202", "2ND & 3RD FLOOR SPRINKLER PLAN", "SP")]
    t = {"2": "2ND FLOOR PLUMBING PLAN", "3": "3RD FLOOR PLUMBING PLAN"}
    rows = N.SINGLE + [N.pipe(f"P-202~{f}", t[f], f, f"A-10{f}", (300, 150 + dy), tag, dy) for f, tag, dy in (("2", "S-7", TWO[1] - ONE[1]), ("3", "S-8", 0.0))]
    d, got = floors_of(pages, refs, rows)
    assert {f: q["page_id"] for f, q in got["P-202"].items()} == {"2": "P-202~2", "3": "P-202~3"}
    assert [s["tag"] for s in d["2"]["sleeves"]] == ["S-7"] and [s["tag"] for s in d["3"]["sleeves"]] == ["S-8"]
    # the riser is drawn on the 3rd floor's plan of the sprinkler sheet alone
    assert len(d["3"]["ducts"]) == 1 and not d["2"]["ducts"]
    assert "app can't yet tell" not in N.said(d["2"]) + N.said(d["3"])


# ── the numbers of the sheets, and which plan is drawn over which ───────────

def numbered(code, trade, groups, over):
    """The plan sheets of a trade, one for each group of floors, as the plans they draw. `over`: the higher floor is drawn above the lower one."""
    out = []
    for i, g in enumerate(groups):
        p = {"page_id": f"{code}{i}", "sheet_number": f"{code}-{101 + i}.00", "discipline": code}
        title = lambda f: f"{WORD[str(f)]} FLOOR {trade}PLAN"                                          # noqa: E731
        out += [dict(p, sheet_title=title(g[0]))] if len(g) == 1 else [
            dict(p, page_id=f"{code}{i}~{f}", sheet_title=title(f), piece={"of": p["page_id"], "title": title(f), "floors": [str(f)], "box": [0, 0, 1, 1], "others": [], "note": None}) for f in (g[::-1] if over else g)]
    return out


@pytest.mark.parametrize("seed", range(60))
def test_the_order_of_the_plans_on_one_sheet_is_no_sign_that_titles_changed_places(seed):
    from lib import plan_stacks as ST
    r = random.Random(seed)
    n, over = r.randint(2, 8), seed % 2 == 0

    def groups():
        out, f = [], 1
        while f <= n:
            k = min(r.choice([1, 2, 2, 3]), n - f + 1)
            out.append(list(range(f, f + k)))
            f += k
        return out
    arch = numbered("A", "", groups() if r.random() < 0.4 else [[f] for f in range(1, n + 1)], r.random() < 0.5)
    pipes = numbered("P", "PLUMBING ", groups(), over)
    ducts = numbered("M", "MECHANICAL ", [[f] for f in range(1, n + 1)], False)
    got = ST.pair_by_title_level(pipes + ducts, arch)
    assert [w for _p, w in got["refused"]] == []
    assert {(p["sheet_title"].split()[0], a["sheet_title"].split()[0]) for p, a, _o in got["pairs"]} == {(WORD[str(f)],) * 2 for f in range(1, n + 1)}


def test_separate_sheets_whose_titles_changed_places_are_refused_as_before():
    from lib import plan_stacks as ST
    arch, ducts = (numbered(c, t, [[f] for f in range(1, 6)], False) for c, t in (("A", ""), ("M", "MECHANICAL ")))
    for groups in ([[4, 5], [1, 2, 3]], [[5], [3, 4], [1, 2]]):
        got = ST.pair_by_title_level(numbered("P", "PLUMBING ", groups, True) + ducts, arch)
        assert got["refused"] and not [1 for p, _a, _o in got["pairs"] if p["sheet_number"] in ("P-101.00", f"P-{100 + len(groups)}.00")]


def test_a_floor_a_sheet_of_several_draws_again_on_another_sheet_is_no_ones():
    from lib import plan_stacks as ST
    arch, ducts = (numbered(c, t, [[f] for f in range(1, 6)], False) for c, t in (("A", ""), ("M", "MECHANICAL ")))
    got = ST.pair_by_title_level(numbered("P", "PLUMBING ", [[1], [2, 3], [3], [4], [5]], True) + ducts, arch)
    assert sorted(p["sheet_title"].split()[0] for p, _w in got["refused"]) == ["3RD", "3RD"] and all("one title may be wrong" in w for _p, w in got["refused"])


def test_a_job_keeps_the_sheets_themselves_for_the_3d():
    from lib import plan_sheet_split as SP
    pages, refs, rows = N.two_plans()
    pieces = split(pages, refs)
    job = S.job_of([("filed", refs)], rows, [], None, {"pieces": pieces, "rows": [N.pipe("P-202~2", "2ND FLOOR PLUMBING PLAN", "2", "A-102", (300, 560), "S-7", 410.0)], "again": {"P-202"}})
    assert set(job["whole"]) == {"P-202"}
    ids = {str(p["page_id"]) for p in job["pages"]}
    assert {"P-202~2", "P-202~3"} <= ids and "P-202" not in ids
    assert "whole" not in S.job_of([("filed", refs)], rows, [], None)
    assert SP.whole({"P-202~2": ["P-202~3", {"a": "P-202~2+3"}]}) == {"P-202": ["P-202", {"a": "P-202"}]}


def test_the_3d_is_given_the_rows_of_the_sheet_itself_whatever_its_plans_lie_on():
    """The rows of two plans of a sheet stand on two architect's plans. Under one id they would name one of those the page of both floors, and the ducts and
    sprinkler pipes of the other floor would be laid on the wrong plan."""
    pages, refs, rows = N.two_plans()
    pieces, sheets = split(pages, refs), {"sheets": []}
    parts = [N.pipe("P-202~2", "2ND FLOOR PLUMBING PLAN", "2", "A-102", (300, 560), "S-7", 410.0), N.pipe("P-202~3", "3RD FLOOR PLUMBING PLAN", "3", "A-103", (300, 150), "S-8", 0.0)]
    job = S.job_of([("filed", refs)], rows, [], None, {"pieces": pieces, "rows": parts, "again": {"P-202"}})
    t = job["tracks"][0]
    assert {r["plumbing_page_id"] for r in t["plumbing"]} >= {"P-202~2", "P-202~3"}
    held = {"plumbing": t["plumbing"], "structure": [], "trades": sheets, "titles": {"P-202~2": "2ND FLOOR PLUMBING PLAN", "P-202~3": "3RD FLOOR PLUMBING PLAN"},
            "scales": {"P-202~2": 9.0, "P-202~3": 6.0, "A-102": 9.0}}
    got = S._for_the_lines(t, held, job["pages"], job["whole"], None)["held"]
    key = lambda r: (str(r["plumbing_page_id"]), str(r.get("tag")), str((r.get("a_sheet") or {}).get("page_id")))                       # noqa: E731
    assert sorted(map(key, got["plumbing"])) == sorted(map(key, rows))
    title = next(p["sheet_title"] for p in refs if p["page_id"] == "P-202")
    assert got["titles"]["P-202"] == title and got["scales"] == {"A-102": 9.0}


# ── no grid lines: a sketch ─────────────────────────────────────────────────

def test_a_floor_without_grid_dimensions_says_beside_the_draft_notice_that_it_is_a_sketch():
    d = N.docs(*N.pipes_of_every_floor())["2"]
    assert d["sleeves"] and d["grids"]["status"] != "proven"
    said = H.sketch_words(d)
    assert said.startswith("SKETCH ONLY: ") and "the holes have no grid dimensions" in said and "not checked against beams and columns" in said
    drawn = []

    class Spy(H.Page):
        def text(self, x, y, t, *a, **k):
            drawn.append((y, str(t)))
            return super().text(x, y, t, *a, **k)
    old, H.Page = H.Page, Spy
    try:
        H.sheets(H.in_plain_words(d), {}, {"project": "Made-up building"})
    finally:
        H.Page = old
    band = " ".join(t for y, t in drawn if y < H.EDGE + H.BAND)
    assert H.DRAFT in band and "SKETCH ONLY" in band and "no grid dimensions" in band
    assert b"SKETCH ONLY" in DXF.dxf(d)
    measured = dict(d, grids=dict(d["grids"], status="proven"))
    assert H.sketch_words(measured) is None and H.sketch_words(dict(d, sleeves=[], ducts=[], added=[])) is None


def test_a_floor_whose_plan_has_no_scale_names_the_plan_and_its_sheet():
    import test_no_sleeve_is_invented_or_dropped_in_silence as I
    from lib import plan_sleeve_ducts as DU
    from lib import plan_sleeve_places as P
    d, = P.build_floors(plumbing=[I._roof(I.riser("1", "V-1", "vent", 100, 100, '4" VTR'))], structure=[], scales={})
    why = f"the scale of the architect's plan of the roof ({d['frame']['a_sheet']}) could not be read"
    assert d["frame"]["a_sheet"] and not d["sleeves"] and d["reason"] == why[0].upper() + why[1:] + "." and [n["reason"] for n in d["not_placed"]] == [why]
    assert DU._plain(P.no_scale("2", None)) == "the scale of the architect's plan of the 2nd floor could not be read"
