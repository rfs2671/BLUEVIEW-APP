"""WHAT IS SAID ABOUT A MISSING HOLE IS TRUE OF THE DRAWING, and what is missing is said once, where it is seen.

A hole size left out of the count may never support "no hole within 30 in"; a hole that stands near is always named; one cause (a kind the set
never draws, a part of a floor with no holes) is one place; a floor whose tag could not be read belongs to its place; the engineer's places are
never under "more". And a page is "compared" only when the check finished its floor. Generated rows only, with a known truth."""
from __future__ import annotations

import math
import random
import re
import time

import pytest

from tests import test_every_drawing_is_compared_or_named as E
from tests import test_pipes_and_holes_are_matched_one_to_one as T
from lib import plan_clash as C
from lib.plan_clash_list import every_place
from lib import plan_clash_match as M
from lib import plan_clash_pages as P

FOUR = T.FOUR


def places(pay):
    return [i for i in every_place(pay["items"]) if i.get("kind") in ("pipes_without_hole", "no_holes_in_area", "hole_kind_never_drawn") or "hole" in str(i.get("title")).lower()]


def said(item):
    """Every word a person can read of one place."""
    return " ".join([str(item.get("title")), str(item.get("where") or item.get("place")), " ".join(map(str, item.get("story") or [])),
                     " ".join(f"{d['label']} {d['value']}" for d in item.get("detail") or [])])


def own_holes(x, y, kinds=FOUR, fl="3", dy=1.0, skip=(), d=4):
    return [T.hole(x + 6 * k, y + dy, kind, d=d, fl=fl) for k, kind in enumerate(kinds) if kind not in skip]


# ── 1. a size left out of the count ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("off", [3.5, 5, 6.5, 8])
def test_stack_holes_drawn_beside_the_stack_are_holes(off):
    """Branch pipes stand on their 4 in holes; the stack holes are of 6 in and drawn `off` in beside the stacks, so no pipe stands on a hole of
    6 in. That is where this office draws them: no pipe lacks one."""
    pipes, holes = [], []
    for k in range(9):
        pipes.append(T.pipe(200 + 150 * k, 900, ("sanitary",), f"P-{k + 20}"))
        holes.append(T.hole(200.5 + 150 * k, 900, "sanitary", d=4))
    for k in range(6):
        x, y = 200 + 170 * k, 200 + 60 * (k % 3)
        pipes += T.group(x, y, ("sanitary",), tag=f"P-{k + 1}")
        holes.append(T.hole(x + off, y, "sanitary", d=6))
    pay = T.payload(T.check(pipes, holes))
    assert not [i for i in places(pay) if "o hole" in i["title"]], [said(i)[:200] for i in places(pay)]


@pytest.mark.parametrize("seed", range(40))
def test_random_no_hole_near_is_true_and_every_bare_group_is_said(seed):
    """BOTH DIRECTIONS over random offices: whatever sizes they use for stacks and fixtures and however they draw a hole beside its pipe.
    Never false: a kind said to have no hole near has none within 30 in of any size, or its text names the ones that are. Nothing missed: a
    group with no hole of any of its kinds within 30 in is in a place."""
    rng = random.Random(seed)
    stack_d, fix_d = rng.choice([3, 4, 5, 6]), rng.choice([6, 8, 10])
    pipes, holes, groups = [], [], []
    for k in range(rng.randint(4, 14)):
        x, y = 300 + 240 * (k % 5), 300 + 240 * (k // 5)
        kinds = tuple(rng.sample(FOUR, rng.randint(1, 4)))
        tag = f"P-{k + 1}"
        g = T.group(x, y, kinds, tag=tag)
        pipes += g
        groups.append((tag, kinds, [(x + 6 * n, y) for n in range(len(kinds))]))
        way = rng.random()
        if way < 0.65:                     # its own holes, up to 8 in beside the pipes
            a, r = rng.random() * 6.28, rng.choice([0.5, 4, 8])
            holes += [T.hole(x + 6 * n + r * math.cos(a), y + r * math.sin(a), kd, d=stack_d) for n, kd in enumerate(kinds) if rng.random() < 0.85]
        if rng.random() < 0.6:             # a tub or a toilet near
            holes.append(T.hole(x + rng.uniform(-28, 28), y + rng.choice([-1, 1]) * rng.uniform(9, 28), "sanitary", d=fix_d))
    if not holes:
        holes.append(T.hole(3000, 3000, "sanitary", d=stack_d))
    res = T.check(pipes, holes)
    pay = T.payload(res)
    inch = lambda h: (h["footprint_arch"]["x"] / T.PPI, h["footprint_arch"]["y"] / T.PPI)
    near = lambda kd, pts: [h for h in holes if h["system"] == T.HOLE[kd] and min(math.dist(inch(h), p) for p in pts) <= 30]
    text = {tag: " ".join(said(i) for i in places(pay) if re.search(rf"\b{tag}\b", said(i))) for tag, _k, _p in groups}
    for tag, kinds, pts in groups:
        for kd in kinds:
            word = M.kind_word(kd)
            hit = near(kd, pts)
            for i in places(pay):
                if i["title"].startswith("No hole drawn near the pipes for") and re.search(rf"\b{tag}\b", str(i.get("where") or i.get("place"))) \
                        and re.search(rf"\b{word}\b", i["title"].split(" for ", 1)[1].replace("hot water", "hot water ")):
                    assert not hit, (tag, kd, i["title"])
            if hit and "ipes with no hole near" in text[tag]:
                pytest.fail(f"{tag}: said to have no hole near, and {len(hit)} {word} holes are")
        if not any(near(kd, pts) for kd in kinds):
            assert text[tag], (tag, kinds)
    for i in pay["items"]:
        if i["status"] == "flag":
            assert not i.get("more")


def _tubs(proven=True):
    """A floor of stacks with their holes, and one stack between two tubs that has none: only the tubs' 10 in holes are near."""
    pipes, holes = [], []
    for k in range(8):
        x, y = 200 + 170 * k + 7 * (k % 3), 200
        pipes += T.group(x, y, tag=f"P-{k + 1}")
        holes += own_holes(x, y)
        holes += [T.hole(x + 9, y + 60, "sanitary", d=10)]
    pipes += T.group(600, 700, tag="P-40")
    holes += [T.hole(609, 690, "sanitary", d=10), T.hole(609, 710, "sanitary", d=10)]
    return pipes, holes


def test_the_holes_that_look_like_a_fixtures_are_named_with_size_number_and_distance():
    pay = T.payload(T.check(*_tubs()))
    (i,) = [i for i in places(pay) if "P-40" in said(i)]
    t = said(i)
    assert "The only drain holes near are two 10 in holes about 10 in away, which look like they are for a tub, a toilet or another fixture" in t
    assert "drain" not in i["title"]                         # it is not said that no drain hole is near
    assert i["status"] == "within_tolerance"                 # somebody has to look which it is


def test_a_pipe_whose_only_near_hole_looks_like_a_fixtures_gets_a_place_of_its_own():
    pipes, holes = _tubs()
    pipes = [p for p in pipes if p["tag_id"] != "P-40"] + T.group(600, 700, ("sanitary",), tag="P-40")
    (i,) = [i for i in places(T.payload(T.check(pipes, holes))) if "P-40" in said(i)]
    assert "may be for a fixture" in i["title"] and "No hole" not in i["title"] and i["status"] == "within_tolerance"


# ── 6. a tag that does not say its kinds ────────────────────────────────────────────────────────────────────────────

def test_the_floor_whose_tag_could_not_be_read_belongs_to_the_place():
    pipes = T.group(240, 240, fl="4") + [dict(p, group_systems=[], system=None, tag_id=None) for p in T.group(241, 240, fl="3")]
    holes = own_holes(240, 240, fl="4", skip=("cold water", "hot water")) + own_holes(240, 240, fl="3")
    holes += [T.hole(900, 900, k, fl="4") for k in ("cold water", "hot water")]
    pay = T.payload(T.check(pipes, holes))
    (i,) = places(pay)
    assert set(i["floors"]) == {"3", "4"}
    assert "On floor 3 the same pipes are drawn but their tag could not be read: look there too" in said(i) and "Less certain" in said(i)


def test_more_pipes_than_holes_is_true_whatever_the_kinds():
    pipes = [dict(p, group_systems=[], system=None) for p in T.group(240, 240, ("vent",) * 5, tag="P-7")]
    pay = T.payload(T.check(pipes, own_holes(240, 240)[:3]))
    (i,) = places(pay)
    assert "Fewer holes than pipes" in i["title"] and "only 3 pipe holes" in said(i) and i["status"] == "within_tolerance"
    pay = T.payload(T.check(pipes, own_holes(240, 240) + [T.hole(250, 250, "vent")]))
    assert not places(pay)                                   # five holes for five pipes: nothing is known to be missing


# ── 7. what a person sees first ─────────────────────────────────────────────────────────────────────────────────────

def test_an_engineer_place_is_never_under_more():
    items = [{"status": "within_tolerance", "rank": 1, "floors": ["1"], "id": str(k)} for k in range(40)]
    items += [{"status": "flag", "rank": 3, "floors": ["7"], "id": f"f{k}"} for k in range(3)]
    got = C._order_items(items)
    assert not [i for i in got if i["status"] == "flag" and i.get("more")]
    assert sum(1 for i in got if not i.get("more")) == C.SHOWN_FIRST
    many = [{"status": "flag", "rank": 3, "floors": ["2"], "id": str(k)} for k in range(C.SHOWN_FIRST + 5)]
    assert not [i for i in C._order_items(many) if i.get("more")]


def test_a_missing_hole_comes_before_touches_below_the_line_up_error():
    pipes, holes, walls = [], [], []
    for k in range(30):
        x, y = 200 + 130 * (k % 10), 200 + 200 * (k // 10)
        pipes += T.group(x, y, tag=f"P-{k + 1}")
        holes += own_holes(x, y, dy=0.3)
        walls.append(T.member("shear_wall", x - 2, y + 1.8, 24, 8))      # each hole reaches a hair into its wall
    pipes += T.group(500, 1100, tag="P-99")
    pay = T.payload(T.check(pipes, holes, walls))
    (i,) = [i for i in places(pay) if "P-99" in said(i)]
    touches = [t for t in every_place(pay["items"]) if t is not i]
    assert len(touches) > C.SHOWN_FIRST and all(t["status"] == "within_tolerance" for t in touches)      # the list is long
    assert len(pay["items"]) == 2                            # and reads as two lines
    assert i["status"] == "flag" and not i.get("more")
    # a hole missing for one kind only is for the site, and still comes before them
    holes += own_holes(500, 1100, skip=("vent",))
    (i,) = [i for i in places(T.payload(T.check(pipes, holes, walls))) if "P-99" in said(i)]
    assert i["status"] == "within_tolerance" and not i.get("more")


# ── 9. one cause, one place ─────────────────────────────────────────────────────────────────────────────────────────

def _floor(n, pitch=170):
    return [(200 + pitch * (k % 4), 200 + pitch * (k // 4), f"P-{k + 1}") for k in range(n)]


def test_a_kind_the_set_never_draws_is_one_place():
    pipes, holes = [], []
    for x, y, tag in _floor(12):
        pipes += T.group(x, y, tag=tag)
        holes += own_holes(x, y, skip=("vent",))
    (i,) = places(T.payload(T.check(pipes, holes)))
    assert i["title"] == "No vent holes on any sleeve drawing of this set" and "12 pipe groups" in said(i) and "P-12" in said(i) and i["status"] == "within_tolerance"


def test_half_a_floor_with_no_holes_is_one_place():
    pipes, holes = [], []
    for x, y, tag in _floor(16):
        pipes += T.group(x, y, tag=tag)
        if y < 500:
            holes += own_holes(x, y)
    (i,) = places(T.payload(T.check(pipes, holes)))
    assert i["title"] == "No holes drawn in this part of the floor, where 8 pipe groups stand" and i["status"] == "flag"
    assert all(re.search(rf"P-{k}\b", said(i)) for k in range(9, 17))


def test_groups_with_holes_between_them_stay_places_of_their_own():
    """Three bare groups far apart in a floor full of holes are three missing holes, not one empty part."""
    pipes, holes = [], []
    for n, (x, y, tag) in enumerate(_floor(24, pitch=120)):
        pipes += T.group(x, y, tag=tag)
        if n not in (5, 12, 19):
            holes += own_holes(x, y)
    got = places(T.payload(T.check(pipes, holes)))
    assert len(got) == 3 and all(i["title"] == "Pipes with no hole near on the sleeve drawing" for i in got)


# ── 10. a very large floor ──────────────────────────────────────────────────────────────────────────────────────────

def test_a_very_large_floor_is_matched_quickly():
    rng = random.Random(2)
    groups = {n: [T.pipe(x + 6 * k, y, tag=f"P-{n}") for k in range(4)] for n in range(600) for x, y in [(rng.random() * 6000, rng.random() * 3000)]}
    holes = [T.hole(rng.random() * 6000, rng.random() * 3000, rng.choice(FOUR), d=rng.choice([4, 6, 8])) for _ in range(4000)]
    t = time.perf_counter()
    M.match(groups, holes, T.PPI)
    M.line_up(groups, holes, T.PPI)
    assert time.perf_counter() - t < 12                        # it took a minute when every pipe was held against every hole


@pytest.mark.parametrize("seed", range(20))
def test_the_grid_finds_what_looking_at_every_hole_finds(seed):
    rng = random.Random(seed)
    pts = [(rng.uniform(-900, 900), rng.uniform(-900, 900), n) for n in range(rng.randint(1, 80))]
    grid = M._Grid(pts, rng.choice([5, 30, 200]))
    for _ in range(30):
        x, y, r = rng.uniform(-1500, 1500), rng.uniform(-1500, 1500), rng.uniform(1, 400)
        ds = sorted((math.hypot(a - x, b - y), n) for a, b, n in pts)
        assert sorted(j for _d, j in grid.within(x, y, r)) == sorted(n for d, n in ds if d <= r)
        assert abs(grid.nearest(x, y) - ds[0][0]) < 1e-6


# ── 3, 4, 5, 8. which pages are called compared, and how the rest are named ─────────────────────────────────────────

def test_a_floor_whose_scale_could_not_be_read_compared_none_of_its_pages():
    _res, pay = E.run(T.PAGES, [T.member("column", 240, 240, 20, 20)] + T.FAR, T.group(240, 240) + T.group(240, 240, fl="4"),
                      [T.hole(240, 244, "vent"), T.hole(240, 244, "vent", fl="4")], scales={"a4": T.PPI})
    state = {r["sheet"]: r["state"] for r in pay["sheets_compared"] if r["sheet"]}
    assert [state[s] for s in ("A-103", "S-202", "P-103")] == ["not_compared"] * 3
    assert [state[s] for s in ("A-104", "S-203", "P-104")] == ["compared"] * 3
    text = " | ".join(E.words(pay))
    for sheet in ("A-103", "S-202", "P-103"):
        assert sheet in text
    assert "scale" in text


def test_a_refused_pipe_does_not_name_the_sheet_that_shares_its_tag():
    pages = T.PAGES + [{"page_id": "p9", "sheet_number": "P-3", "sheet_title": "CELLAR PLUMBING PLAN"}]
    lost = dict(T.pipe(900, 900, tag="P-3"), footprint_arch=None, placement_refused="the arrow points at no pipe circle")
    _res, pay = E.run(pages, T.FAR, T.group(240, 240) + [lost], [T.hole(240, 244, "vent")])
    assert any("P-3 " in w and "Plumbing plan" in w and "not compared" in w for w in E.words(pay)), E.words(pay)
    (row,) = [r for r in pay["sheets_compared"] if r["sheet"] == "P-3"]
    assert row["state"] == "not_compared" and "arrow" not in row["why"]


PLANS = ["FIRST FLOOR WASTE & VENT", "ROOF DRAINAGE", "SANITARY PIPING - CELLAR", "PILE LOCATIONS", "LEVELS 2-5", "1ST FL. SLAB PLAN NOTES", "DUPLEX LAYOUTS",
         "ROOF AND BULKHEAD PLAN", "PENTHOUSE", "FOUNDATION PLAN AND DETAILS"]
OTHERS = {"PLUMBING DETAILS": "details", "PLUMBING RISER DIAGRAM": "diagram", "BUILDING SECTIONS": "sections", "DOOR SCHEDULE": "schedules", "NORTH ELEVATION": "elevations",
          "GENERAL NOTES": "notes and legends"}


@pytest.mark.parametrize("letter,trade", [("P", "plumbing"), ("S", "structural"), ("A", "architect")])
def test_a_page_that_may_be_a_plan_is_named_by_number_and_title(letter, trade):
    pages = T.PAGES + [{"page_id": f"x{n}", "sheet_number": f"{letter}-9{n:02d}", "sheet_title": t} for n, t in enumerate(PLANS + list(OTHERS))]
    _res, pay = E.run(pages, T.FAR, T.group(240, 240), [T.hole(240, 244, "vent")])
    text = " | ".join(E.words(pay))
    for n, t in enumerate(PLANS):
        assert f"{letter}-9{n:02d}" in text, t
    for n, (t, kind) in enumerate(OTHERS.items(), len(PLANS)):
        assert f"{letter}-9{n:02d}" not in text and f"{trade} {kind}" in text, t


PROGRAM = re.compile(r"vocabulary|parser|title parser|\btrack\b|registration|anchor|\bpeak|(?-i:\bNone\b)|FLOOR_\d|[\[\]{}]|token|does not model|\dpt\b", re.I)
RAW = ["the words cannot be read into floors (['the word T is not in the vocabulary'])", "names a level the title parser does not model (PENTHOUSE)",
       "no architectural plan in this track is titled BULKHEAD (S-109 'BULKHEAD PLAN')", "0 architectural plans titled at level BULKHEAD",
       "P-207.00: 0 architectural plans titled at level FLOOR_7", "S-103: series S-1xx has no majority offset ({1: 2, 0: 2}); not paired",
       "registration not usable: the offset (41.2, 340.1) holds 30 anchors; margin 1.06 under 1.30 over the second peak",
       "the arrow points at no pipe circle; nearest pipe circle's rim 8.5pt from the tip",
       "something new {'dx': None} the residual of polygon 7", "S-103: not an NCS sheet number"]


def test_no_word_of_the_program_reaches_the_reader():
    for raw in RAW:
        got = P.plain_reason(raw)
        assert got and not PROGRAM.search(got), (raw, got)
    assert P.plain_reason("no pipe could be read on it") == "no pipe could be read on it"
    assert P.plain_reason("none of its pipes could be read") == "none of its pipes could be read"


@pytest.mark.parametrize("seed", range(12))
def test_random_titles_and_refusals_give_plain_sentences(seed):
    rng = random.Random(seed)
    words = ["FLOOR", "PLAN", "FIRST", "T", "PENTHOUSE", "BULKHEAD", "2-5", "ROOF", "WASTE", "&", "(CONT'D)", "LVL", "ZX9", "LAYOUT", "[A]", "FRAMING", "3RD"]
    pages = list(T.PAGES)
    for n in range(12):
        pages.append({"page_id": f"x{n}", "sheet_number": f"{rng.choice('PSA')}-9{n:02d}", "sheet_title": " ".join(rng.sample(words, rng.randint(1, 4)))})
    refs = [{"track": "t", "sheet": p["sheet_number"], "reason": rng.choice(RAW)} for p in pages if p["sheet_number"] and p["sheet_number"].startswith("S-9") and rng.random() < .5]
    _res, pay = E.run(pages, T.FAR, T.group(240, 240), [T.hole(240, 244, "vent")], refusals=refs)
    text = E.words(pay)
    for n in pay["sheets_compared"]:
        bare = str(n.get("why") or "")
        assert not PROGRAM.search(bare), bare
        if n["state"] == "not_compared" and n["sheet"]:
            assert any(n["sheet"] in w for w in text), n
    for w in text:
        plain = re.sub(r"\u201c.*?\u201d", "", w)                       # a title is quoted as printed
        assert not re.search(r"were not compared: (?:it|its) |was not compared: (?:they|their) |on it was compared", plain), w


def test_several_sheets_are_spoken_of_as_several():
    rows = [{"track": "t", "role": "structural", "sheet": s, "title": "2ND FLOOR FRAMING PLAN", "state": "not_compared",
             "why": "no other drawing was lined up on the same floor plan, or nothing on it could be read"} for s in ("S-102", "S-103")]
    (line,) = [r["line"] for r in P.lines(rows)]
    assert line == ("Structural plans S-102 and S-103 were not compared: no other drawing was lined up on the same floor plan, or nothing on them could be read.")


def test_a_stored_refusal_reaches_the_reader_and_the_workbook_in_plain_words():
    """The stored reason keeps its numbers; the list and the workbook say it for a superintendent. On a concrete set and on a steel one."""
    import io
    openpyxl = pytest.importorskip("openpyxl")
    lost = dict(T.pipe(900, 900, tag="P-8"), footprint_arch=None,
                placement_refused="registration not usable: the offset (30.4, -58.4) holds 29 anchors; anchor fraction 0.045 under 0.100")
    refs = [{"track": "t", "sheet": "S-209", "reason": "no architectural plan in this track is titled BULKHEAD (S-209 'BULKHEAD FRAMING PLAN')"}]
    steel = T.member("shear_wall", 700, 700, 60, 6)
    steel["attrs"], steel["tag"] = {"drawn_as": "at_level"}, "SW 1"
    for structure in (T.FAR, [steel]):
        res, pay = E.run(T.PAGES, structure, T.group(240, 240) + [lost], [], refusals=refs)
        assert any("anchor fraction" in str(n.get("reason")) for n in res["not_checked"])
        text = E.words(pay)
        assert any("P-8" in w and "could not be lined up" in w for w in text) and any("S-209" in w and "bulkhead" in w for w in text), text
        assert not [w for w in text if PROGRAM.search(w)]
        wb = openpyxl.load_workbook(io.BytesIO(C.xlsx_bytes(pay)))
        cells = [str(r[1].value) for r in wb["Details - Not checked"].iter_rows()]
        assert not [c for c in cells if PROGRAM.search(c)] and any("bulkhead" in c for c in cells)
