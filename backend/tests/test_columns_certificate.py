"""A floor's number is exact only when it is proven. Invented sheets, each with one ordinary habit of a drafting office that once made a
wrong number look exact, let a number go over what is drawn, or lost a column without a word. Then sheets of several habits at random,
held to three invariants: never exact and wrong, never higher than drawn, nothing drawn like a column unnamed."""

from __future__ import annotations

import math
import pickle
import random

import pytest

fitz = pytest.importorskip("fitz")

from tests import test_columns_by_mark_any as A  # noqa: E402
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

FLOOR = "2ND FLOOR FRAMING PLAN"


def grid(s, sh, x0, y0, nx, ny, d=150, real=True, **kw):
    """A plan of its own: a slab with a beam line through every column. `real` False: it is drawn and is no column of the floor."""
    pts = [(x0 + d * i, y0 + d * j) for j in range(ny) for i in range(nx)]
    s.slab(sh, pts, 60)
    for k, p in enumerate(pts):
        s.col(sh, *p, s.marks[k % len(s.marks)], real=real, **kw)
    return pts


def one_plan(s, nx=5, ny=4, title=FLOOR, sn="S-102", **kw):
    s.schedule()
    sh = s.plan(sn, title, slab=False, **kw)
    return sh, grid(s, sh, 250, 250, nx, ny)


def beside(sh, x, y, words, size=8):
    sh.text(x + fitz.get_text_length(words, fontsize=size) / 2, y, words, size)


def two_views(s, first, second, h=14, scaled=False, real=True, n=2):
    """Two plans on the sheet, one over the other, each with its title under it."""
    s.schedule()
    sh = s.plan(title=s.title, scale=False if scaled else None, slab=False)
    grid(s, sh, 250, 250, 4, 2)
    grid(s, sh, 250, 950, 4, n, real=real)
    for y, t in ((560, first), (1110 + 75 * n, second)):
        if t:
            sh.text(480, y, t, h)
            if scaled:
                sh.text(480, y + 17, f"SCALE: {A.SC[s.ppi]} = 1'-0\"", 8)
    return sh


CASES = {}


def case(f):
    CASES[f.__name__] = f
    return f


# ── 1. a note beside a column says "indicates" ────────────────────────────

@case
def note_indicates_beside_a_marked_column(s):
    sh, pts = one_plan(s)
    x, y = pts[7]
    beside(sh, x + max(s.size[s.marks[7 % len(s.marks)]]) * s.ppi / 2 + 12, y - 8, "SHADED AREA INDICATES DEPRESSED SLAB")
    return {"floor": 20, "exact": True}


@case
def note_denotes_beside_an_unmarked_column(s):
    sh, _pts = one_plan(s)
    s.col(sh, 325, 325, None, s.size[s.marks[0]], kind="unmarked, with a note beside it", style="dark")
    beside(sh, 365, 328, "HATCH DENOTES SLAB DEPRESSION")


# ── 2. a level of the schedule with no plan ───────────────────────────────

@case
def a_level_with_no_plan(s):
    s.schedule()
    for sn, t in (("S-101", "1ST"), ("S-102", "2ND"), ("S-104", "4TH")):
        grid(s, s.plan(sn, t + " FLOOR FRAMING PLAN", slab=False), 250, 250, 4, 3)
    return {"says": "3rd floor"}


# ── 3. the same floor drawn twice on one sheet ────────────────────────────

@case
def bottom_bars_and_top_bars(s):
    s.title = FLOOR
    two_views(s, "2ND FLOOR PLAN - BOTTOM BARS", "2ND FLOOR PLAN - TOP BARS", real=False)


@case
def bottom_and_top_reinforcing_with_no_floor_in_the_titles(s):
    s.title = FLOOR
    two_views(s, "TOP REINFORCING", "BOTTOM REINFORCING", real=False)


@case
def the_same_floor_twice_each_with_its_scale(s):
    s.title = FLOOR
    two_views(s, "2ND FLOOR PLAN - BOTTOM REINFORCING", "2ND FLOOR PLAN - TOP REINFORCING", scaled=True, real=False)


# ── 4. two floors on one sheet, the sheet's own name printed larger ───────

def _two_floors(s, big, h=12, **kw):
    s.title = "2ND & 3RD FLOOR FRAMING PLANS"
    sh = two_views(s, FLOOR, "3RD FLOOR FRAMING PLAN", h, **kw)
    sh.text(2100, 1640, s.title, big)
    return {"floors": {"2nd floor": 8, "3rd floor": 8}}


@case
def two_floors_and_a_larger_name(s):
    return _two_floors(s, 16)


@case
def two_floors_and_a_name_as_large(s):
    return _two_floors(s, 14, 14)


@case
def two_scaled_floors_and_a_larger_name(s):
    return _two_floors(s, 20, scaled=True)


# ── 5. another plan beside the floor's own ────────────────────────────────

@case
def a_stair_plan(s):
    s.ppi = 0.75
    sh, _pts = one_plan(s, 4, 4)
    grid(s, sh, 1700, 1100, 2, 1, 200, real=False)
    sh.text(1800, 1200, s.rng.choice(["STAIR A PLAN", "PLAN AT ELEVATOR PIT", "TYPICAL BAY PLAN", "STAIR A - ENLARGED"]), 12)


@case
def an_enlarged_stair_plan(s):
    s.ppi = 0.75
    sh, _pts = one_plan(s, 4, 4)
    grid(s, sh, 1700, 1100, 2, 1, 200, real=False, ppi=1.5)
    sh.text(1800, 1200, "STAIR A PLAN", 12)
    sh.text(1800, 1216, "SCALE: 1/4\" = 1'-0\"", 8)


@case
def a_floor_whose_name_is_not_known(s):
    s.title = "3RD FLOOR FRAMING PLAN"
    two_views(s, s.title, s.rng.choice(["TRANSFER SLAB PLAN", "PODIUM FRAMING PLAN", "LOW ROOF FRAMING PLAN", "CANOPY FRAMING PLAN"]), real=False, n=1)


# ── 6. a sample column in a legend ────────────────────────────────────────

def _legend(s, head, h, words):
    sh, _pts = one_plan(s, 4, 4)
    sh.text(1900, 1420, head, h)
    s.col(sh, 1840, 1480, s.marks[0], real=False)
    beside(sh, 1885, 1480, words)


@case
def a_legend_sample(s):
    _legend(s, "LEGEND", s.rng.choice([9, 12]), "CONCRETE COLUMN, SEE SCHEDULE")


@case
def a_key_sample(s):
    _legend(s, "COLUMN KEY", 12, "COLUMN MARK, SEE SCHEDULE")


@case
def a_sample_under_no_legend_head(s):
    _legend(s, "NOTES", 12, "= CONCRETE COLUMN")


# ── 7. a wing with a detail's title under it ──────────────────────────────

@case
def a_wing_over_a_detail_title(s):
    sh, _pts = one_plan(s)
    grid(s, sh, 1500, 300, 2, 3)
    sh.text(1575, 700, s.rng.choice(["DETAIL 4", "STAIR SECTION", "LEGEND"]), 12)


# ── 8. columns right of a line as high as the sheet ───────────────────────

def _past_a_line(s):
    sh, _pts = one_plan(s)
    sh.line((1700, 100), (1700, 1600), 0.3)
    for i, t in enumerate(["PROJECT", "SHEET", "DATE"]):
        sh.text(2450, 1500 + 20 * i, t, 8)
    return sh


@case
def unmarked_columns_past_a_line(s):
    sh = _past_a_line(s)
    s.col(sh, 1900, 500, None, (12, 36), shape="L", kind="L past a line", style="dark")
    s.col(sh, 1900, 800, None, (24, 24), shape="cham", kind="chamfered past a line", style="dark")


@case
def columns_marked_on_leaders_past_a_line(s):
    s.style = "plain"
    sh = _past_a_line(s)
    for k in range(2):
        s.col(sh, 1900, 500 + 300 * k, s.marks[k], where="leader", kind="plain, marked on a leader, past a line")


# ── 9. a hatched column, turned ───────────────────────────────────────────

def hatched(s, sh, x, y, size, ang):
    a, b = size[0] * s.ppi, size[1] * s.ppi
    c, n = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    sh.path([A.poly("rect", x, y, a, b, ang)])
    for k in range(-20, 21):                                                 # lines at 45 degrees to its sides, cut at them
        q = k * 4.0
        p = [(u, u - q) for u in (-a / 2, a / 2) if -b / 2 <= u - q <= b / 2]
        p += [(w + q, w) for w in (-b / 2, b / 2) if -a / 2 < w + q < a / 2]
        if len(p) >= 2:
            sh.line(*[(x + u * c - w * n, y + u * n + w * c) for u, w in p[:2]], w=0.3)
    s.truth[sh.sn].append(dict(at=[(x, y)], m=None, evident=True, marked=False, style="hatched", kind=f"hatched, turned {ang}", size=size,
                               shape="rect", half=20))


@case
def a_hatched_column_turned(s):
    sh, _pts = one_plan(s)
    hatched(s, sh, 325, 325, s.size[s.marks[0]], 30)


# ── 10. small round columns, three alike ──────────────────────────────────

@case
def three_small_round_columns(s):
    s.style = "dark"
    sh, _pts = one_plan(s)
    for x in (325, 475, 625):
        s.col(sh, x, 325, None, (8,), kind="8 in round, three alike", style="dark")


# ── 11. the mark again, in a box beside its filled column ─────────────────

@case
def boxed_tags_beside_marked_columns(s):
    s.ppi, s.style, s.size = 0.75, "dark", {m: (12, 24) for m in s.marks}
    s.schedule()
    sh = s.plan(slab=False)
    for x, y in grid(s, sh, 250, 250, 4, 3, where="in", tsize=5):
        m = s.marks[(int(x - 250) // 150 + 4 * (int(y - 250) // 150)) % len(s.marks)]
        sh.text(x + 40, y + 30, m, 6)
        sh.path([[(x + 31, y + 25.5), (x + 49, y + 25.5), (x + 49, y + 34.5), (x + 31, y + 34.5)]], w=0.4)


# ── a small bay between the last column and the slab's edges is as large as an outline may be ──

@case
def a_column_at_the_corner_of_a_small_bay(s):
    """the squares at the crossings of the beams are too small for a bay and of no scheduled size: each of their sides runs on past them"""
    s.ppi, s.style, s.size = 1.125, "plain", {m: (12, 30) for m in s.marks}
    s.schedule()
    grid(s, s.plan(slab=False), 250, 250, 5, 2, where="beside")
    return {"floor": 10, "exact": True}


# ══════════════════════════════════════════════════════════════════════════

_READ = {}                                                                     # (what a sheet draws, all it is read with): its reading


def read_set(s, path):
    """The whole set read. A schedule sheet drawn as in an earlier case, to the byte, and read with the same things is read once."""
    drawn = [(s.doc[i].read_contents(), tuple(s.doc[i].rect), s.doc[i].rotation, repr(sorted(f[3] for f in s.doc[i].get_fonts()))) for i in range(len(s.doc))]
    s.doc.save(path)
    s.doc.close()
    whole = CM.read_plan

    def opened(p):
        page = open_page(path, p["page_number"])
        page.drawn_as = drawn[p["page_number"] - 1]
        return page

    def read_plan(page, schedule, **kw):
        if "SCHEDULE" not in str(kw.get("title")):
            return whole(page, schedule, **kw)
        key = (page.drawn_as, repr(schedule), repr([(k, sorted(v) if isinstance(v, frozenset) else v) for k, v in sorted(kw.items())]))
        if key not in _READ:
            _READ[key] = pickle.dumps(whole(page, schedule, **kw))
        return pickle.loads(_READ[key])
    CM.read_plan = read_plan
    try:
        return CM.read_set(s.pages, opened)
    finally:
        CM.read_plan = whole


def run(s, tmp_path):
    res = read_set(s, str(tmp_path / "s.pdf"))
    assert res, "the column schedule was not read"
    got = T.column_lines([{"record_type": "structure_track", "track": "filed", "columns_by_mark": CM.report(res)}])
    return res, got, A.judge(s, res, got)


@pytest.mark.parametrize("seed", range(2))
@pytest.mark.parametrize("name", list(CASES))
def test_an_ordinary_habit_never_makes_a_number_wrong_nor_loses_a_column(tmp_path, name, seed):
    s = A.Set(A.name_number(name) * 100 + seed)
    want = CASES[name](s) or {}
    _res, got, (shown, drawn, exact, fails, said) = run(s, tmp_path)
    assert not fails, (shown, drawn, exact, said)
    floors = A.said_of_floors(got)
    if "exact" in want:
        assert floors["2nd floor"] == (want["floor"], want["exact"]), said
    elif "says" in want:
        assert want["says"] in said and all(want["says"] in t.missing for t in got.totals), (said, got.totals)
    elif "floors" in want:                                                   # each floor's own number, and never "exact": two plans on the sheet
        assert {lv: n for lv, (n, _w) in floors.items()} == want["floors"] and not any(w for _n, w in floors.values()), said
    else:
        assert not any(w for _n, w in floors.values()), said
    assert not exact, "every one of these sets has a floor with no plan, or a floor that is not proven"


# ── several habits at once ────────────────────────────────────────────────

def _spot(s):
    """A free place inside the plan, and one apart from it."""
    return s.free.pop()


def _far(s):
    return s.apart.pop() if s.apart else None


def _add(s, sh, what):
    r = s.rng
    m = r.choice(s.marks)
    z = s.size[m]
    if what in ("unmarked", "odd_size", "turned", "L", "small", "hatched", "unknown_mark", "plain", "note", "box_tag", "dashed", "line"):
        x, y = _spot(s)
        if what == "unmarked":
            s.col(sh, x, y, None, z, kind=what, style=r.choice(["dark", "grey", "speck"]))
        elif what == "odd_size":
            s.col(sh, x, y, None, (10, 34), kind=what, style="dark")
        elif what == "turned":
            s.col(sh, x, y, None, z, kind=what, style="dark", ang=r.uniform(5, 85))
        elif what == "L":
            s.col(sh, x, y, None, (12, 36), shape="L", kind=what, style="dark")
        elif what == "small":
            s.col(sh, x, y, None, (8,), kind=what, style="dark")
        elif what == "hatched":
            hatched(s, sh, x, y, z, r.choice([0, 20, 45, 70]))
        elif what == "unknown_mark":
            s.col(sh, x, y, None, z, txt="X9", kind=what)
        elif what == "plain":
            s.col(sh, x, y, None, z, kind=what, style="plain")
        elif what == "note":
            s.col(sh, x, y, None, z, kind=what, style="dark")
            beside(sh, x + 45, y + 20, r.choice(["INDICATES SLAB EDGE", "LEGEND", "DETAIL 4", "TYP. UNLESS NOTED"]))
        elif what == "box_tag":
            sh.text(x, y, m, 6)
            sh.path([[(x - 9, y - 4.5), (x + 9, y - 4.5), (x + 9, y + 4.5), (x - 9, y + 4.5)]], w=0.4)
        elif what == "dashed":
            sh.pg.draw_rect(fitz.Rect(sh.p(x - 9, y - 18), sh.p(x + 9, y + 18)).normalize(), width=0.5, dashes="[3 2] 0")
        else:
            sh.line((1650, 90), (1650, 1630), 0.3)
        return
    at = _far(s)
    if at is None:
        return
    x, y = at
    if what == "legend":
        sh.text(x, y - 60, r.choice(["LEGEND", "NOTES", "COLUMN KEY"]), r.choice([9, 12]))
        s.col(sh, x, y, m, real=False)
        beside(sh, x + 50, y, r.choice(["CONCRETE COLUMN", "INDICATES COLUMN ABOVE", "= COLUMN AND MARK"]))
    elif what == "stair":
        grid(s, sh, x - 60, y, 2, 1, 130, real=False)
        sh.text(x, y + 90, r.choice(["STAIR B PLAN", "ENLARGED PART PLAN", "TYPICAL BAY", "KEY PLAN"]), r.choice([9, 12, 14]))
    elif what == "detail":
        s.col(sh, x, y, m, ppi=s.ppi * 2, real=False)
        sh.text(x, y + 110, r.choice(["DETAIL 3", "SECTION A", "COLUMN DETAIL"]), 12)
    elif what == "wing":
        grid(s, sh, x - 60, y, 2, 1, 130)
        if r.random() < 0.5:
            sh.text(x, y + 90, r.choice(["DETAIL 4", "SECTION B", "LEGEND"]), 12)
    else:
        s.col(sh, x, y, None, z, kind="alone, away from the plan", style="dark")


def _round_it(s, sh, what, pts):
    """What is printed close round the plan: some of it touches the plan's own ink."""
    r = s.rng
    nx, ny = len({x for x, _y in pts}), len({y for _x, y in pts})
    x1, y1 = pts[-1][0] + 60, pts[-1][1] + 60
    m = r.choice(s.marks)
    if what == "frame":
        sh.path([[(40, 40), (2550, 40), (2550, 1690), (40, 1690)]], w=1.5)
        sh.line((2380, 40), (2380, 1690), 1)
    elif what == "grid_lines":
        for i in range(nx):
            sh.line((250 + 150 * i, 100), (250 + 150 * i, y1 + r.choice([20, 600])), 0.2)
            sh.circle(250 + 150 * i, 88, 12)
            sh.text(250 + 150 * i, 88, str(i + 1), 9)
        for j in range(ny):
            sh.line((100, 250 + 150 * j), (x1 + r.choice([20, 900]), 250 + 150 * j), 0.2)
            sh.circle(88, 250 + 150 * j, 12)
            sh.text(88, 250 + 150 * j, "ABCD"[j], 9)
    elif what == "legend_at_the_plan":
        half = max(s.size[m]) * s.ppi / 2
        x = x1 + r.choice([4, 8, 20, 40]) + 20 + half
        sh.text(x + 20, 350, r.choice(["LEGEND", "COLUMN LEGEND", "KEY"]), r.choice([8, 10, 12]))
        s.col(sh, x, 400, m, real=False)
        beside(sh, x + half + 30, 400, "CONCRETE COLUMN")
    elif what == "stair_at_the_plan":
        gap = r.choice([5, 10, 30, 60])
        grid(s, sh, x1 + gap + 60, 300, 2, 1, 130, real=False)
        sh.text(x1 + gap + 125, 380, r.choice(["STAIR A PLAN", "PART PLAN", "STAIR B - ENLARGED PLAN"]), r.choice([9, 12]))
    elif what == "detail_at_the_plan":
        x = x1 + r.choice([5, 30]) + 80
        s.col(sh, x, 500, m, ppi=s.ppi * 2, real=False)
        sh.text(x, 610, r.choice(["DETAIL 3", "TYP. COLUMN DETAIL"]), 10)
    elif what == "second_print" and ny <= 3 and y1 + 140 + 150 * ny < 1600:
        s.apart = []
        grid(s, sh, 250, y1 + 140, nx, ny, real=False)
        sh.text(500, y1 + 80 + 150 * ny, r.choice(["TOP BARS", "2ND FLOOR TOP REINFORCING PLAN", "SLAB ON GRADE PLAN"]), 12)


ROUND = ["frame", "grid_lines", "legend_at_the_plan", "stair_at_the_plan", "detail_at_the_plan", "second_print"]
INSIDE = ["unmarked", "odd_size", "turned", "L", "small", "hatched", "unknown_mark", "plain", "note", "box_tag", "dashed", "line"]
OUTSIDE = ["legend", "stair", "detail", "wing", "alone"]


@pytest.mark.parametrize("seed", range(60))
def test_random_sheets_are_never_exact_and_wrong_nor_too_high_nor_silent(tmp_path, seed):
    r = random.Random(9000 + seed)
    s = A.Set(5000 + seed)
    s.style = r.choice(["dark", "grey", "speck", "plain"])
    s.schedule()
    for sn, title in (("S-102", FLOOR), ("S-103", "3RD FLOOR FRAMING PLAN"))[:r.choice([1, 1, 2])]:
        sh = s.plan(sn, title, slab=False)
        nx, ny = r.randint(3, 6), r.randint(2, 4)
        pts = grid(s, sh, 250, 250, nx, ny)
        s.free = [(x + 75, y + 75) for x, y in pts if x < 250 + 150 * (nx - 1) and y < 250 + 150 * (ny - 1)]
        s.apart = [(1900, 400), (1900, 1000), (500, 1250), (1200, 1250)]
        r.shuffle(s.free)
        r.shuffle(s.apart)
        s.did = r.sample(INSIDE, min(r.randint(0, 2), len(s.free))) + r.sample(OUTSIDE, r.choice([0, 0, 1, 2]))
        close = r.sample(ROUND, r.choice([0, 0, 1, 2]))
        for what in close:
            _round_it(s, sh, what, pts)
        for what in s.did:
            _add(s, sh, what)
        s.did += close
        if r.random() < 0.6:
            sh.text(700, 250 + 150 * ny + 20, title, 14)
    _res, _got, (shown, drawn, exact, fails, said) = run(s, tmp_path)
    assert not fails, (s.did, shown, drawn, exact, said)


# ── and a clean drawing earns its number ──────────────────────────────────

@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("style", ["dark", "grey", "speck", "plain"])
def test_a_clean_plan_is_exact(tmp_path, style, seed):
    s = A.Set(700 + seed)
    s.style = style
    sh, _pts = one_plan(s, 4 + seed % 2, 3 + seed % 2)
    sh.text(550, 250 + 150 * (3 + seed % 2) + 30, FLOOR, 14)
    _res, got, (shown, drawn, _exact, fails, said) = run(s, tmp_path)
    assert not fails, said
    assert A.said_of_floors(got) == {"2nd floor": (drawn, True)} and shown == drawn, said
