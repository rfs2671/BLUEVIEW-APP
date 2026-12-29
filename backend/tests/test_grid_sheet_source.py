"""THE GRID OF A SHEET OF ITS OWN laid on a framing plan that draws none, on made-up sheets (no customer drawing).

The sheet is known by its title and its lines; a coordinate name counts only where the drawing agrees with it; the sheet is laid by the columns both plans draw,
and by nothing less than a proof: too few, two places as good, a mirror image and a missing scale are refused with the reason. A framing plan's own grid wins."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_grid_lines as G  # noqa: E402
from lib import plan_grid_sheets as GS  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib.plan_sleeve_dxf import dxf  # noqa: E402

#: the grid sheet is drawn at 3/16" and the framing plan at 1/4": points a real inch
K, F = 1.125, 1.5
SHEET = {"page_id": "G1", "file_id": "g", "file_name": "scan0001.pdf", "page_number": 1, "sheet_number": None, "sheet_title": "GRIDLINES", "discipline": "other"}
WALLS = [(300.0, 260.0, 520.0, 270.0), (300.0, 270.0, 310.0, 380.0), (510.0, 270.0, 520.0, 380.0)]


def building(n=16, seed=4):
    """[(x0, y0, x1, y1)] of columns in inches, no two steps alike."""
    r = random.Random(seed)
    out = []
    for i in range(n):
        x, y = (i % 4) * 230 + r.randrange(60), (i // 4) * 210 + r.randrange(50)
        w, h = (24, 12) if i % 3 == 0 else (12, 24)
        out.append((float(x), float(y), float(x + w), float(y + h)))
    return out


def box(b, k=F, dx=50.0, dy=80.0):
    x0, y0, x1, y1 = b
    return [[x0 * k + dx, y0 * k + dy], [x1 * k + dx, y0 * k + dy], [x1 * k + dx, y1 * k + dy], [x0 * k + dx, y1 * k + dy]]


def circle(c, r):
    q = [(c[0] + r, c[1]), (c[0], c[1] + r), (c[0] - r, c[1]), (c[0], c[1] - r)]
    k, off = 0.5523 * r, [(0, 1), (-1, 0), (0, -1), (1, 0)]
    it = [("c", a, (a[0] + k * o[0], a[1] + k * o[1]), (b[0] - k * p[0], b[1] - k * p[1]), b) for a, b, o, p in zip(q, q[1:] + q[:1], off, off[1:] + off[:1])]
    return {"items": it, "rect": (c[0] - r, c[1] - r, c[0] + r, c[1] + r), "filled": False, "layer": None, "width": 0.5}


def path(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": [("l", a, b) for a, b in zip(pts, pts[1:])], "rect": (min(xs), min(ys), max(xs), max(ys)), "filled": False, "layer": None, "width": 0.5}


def word(t, x, y, h=8.0):
    w = 5.0 * len(t)
    return (t, x - w / 2, y - h / 2, x + w / 2, y + h / 2, "ltr")


class Page(SimpleNamespace):
    @property
    def directed_words(self):
        return [(b[0], b[1], (b[2] + b[4]) / 2, b[5]) for b in self.directed_word_boxes]

    def close(self):
        pass


def grid_sheet(cols, xs, ys, walls=(), at=(300.0, 300.0), turn=None, scale='3/16"=1\'-0"', figures=True, beside=0.0, loose=False):
    """A sheet with `cols` and `walls`, and lines named by `xs`, `ys`: [(name or its two lines, inches)]. `beside`: how far a bubble stands off its line (points).
    `turn`: what is done to each real point before it is drawn. `loose`: each side of a column is a line of its own."""
    put = lambda x, y: tuple(v * K + o for v, o in zip((turn or (lambda a, b: (a, b)))(x, y), at))
    d, w = [], [word(scale, 60.0, 40.0)] if scale else []
    for x0, y0, x1, y1 in [*cols, *walls]:
        q = [put(*p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]
        d += [path([a, b]) for a, b in zip(q, q[1:])] if loose else [path(q)]
    lo, hi = -150.0, 1100.0

    def line(name, a, b):
        a, b = put(*a), put(*b)
        L = math.dist(a, b)
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        for p, s in ((a, -1), (b, 1)):
            c = (p[0] + s * u[0] * 18 + beside * abs(u[1]), p[1] + s * u[1] * 18 + beside * abs(u[0]))
            d.append(circle(c, 18.0))
            rows = [name] if isinstance(name, str) else list(name)
            for i, t in enumerate(rows):
                w.append(word(t, c[0], c[1] + (i - (len(rows) - 1) / 2) * 9))
        n = int(L // 40)
        for i in range(n + 1):
            s, e = i * 40.0, min(i * 40.0 + 32.0, L)
            if e > s:
                d.append(path([(a[0] + u[0] * s, a[1] + u[1] * s), (a[0] + u[0] * e, a[1] + u[1] * e)]))
        if n * 40 + 32 < L:
            d.append(path([(b[0] - u[0] * 8, b[1] - u[1] * 8), b]))
    for name, x in xs:
        line(name, (x, lo), (x, hi))
    for name, y in ys:
        line(name, (lo, y), (hi, y))
    if figures:
        for (_n, a), (_m, b) in zip(xs, xs[1:]):
            w.append(word(P.feet(b - a), *put((a + b) / 2, lo + 30)))
        for (_n, a), (_m, b) in zip(ys, ys[1:]):
            w.append(word(P.feet(b - a), *put(lo + 30, (a + b) / 2)))
    return Page(drawings=d, directed_word_boxes=w, words=[(b[0], b[1], b[2]) for b in w])


NUM = [("1", 0.0), ("2", 300.0), ("3", 640.0)]
ABC = [("A", 0.0), ("B", 260.0), ("C", 700.0)]
COX = [(("X-", "0'-0\""), 0.0), (("X-", "25'-0\""), 300.0), (("X-", "50'-0\""), 600.0), (("X-", "61'-1 3/8\""), 733.375)]
COY = [(("Y-", "0'-0\""), 0.0), (("Y-", "-25'-0\""), 300.0), (("Y-", "-50'-0\""), 600.0)]


def none_printed():
    return {"status": "none_printed", "why": "the sheet draws no grid line that ends in a bubble with a name", "lines": [], "checks": [], "left_out": [], "datum": None}


def laid(page, cols, walls=(), own=None, ppi=F, ref=SHEET, more=()):
    """The grids of one framing plan S2 after the sheets of the set were looked at."""
    grids = {"S2": own or none_printed()}
    pages = {ref["page_id"]: (ref, page), **{r["page_id"]: (r, p) for r, p in more}}

    def open_page(r):
        return pages[r["page_id"]][1]
    GS.add(grids, {"S2": {"sheet": "S-102", "ppi": ppi, "columns": [box(c) for c in cols], "walls": [box(w) for w in walls]}}, [("A2", ("S2",))],
           [r for r, _p in pages.values()], ["S2", "A2"], {"A2": F}, open_page)
    return grids


def off_in(g, name, v, axis):
    """How far (real inches) the line stands from where the building has it."""
    ln = next(q for q in g["lines"] if q["name"] == name)
    return max(abs(p[axis] - (v * F + (50.0, 80.0)[axis])) / F for p in (ln["p1_pt"], ln["p2_pt"]))


# ── laid on the framing plan ────────────────────────────────────────────────

@pytest.mark.parametrize("loose", [False, True])
def test_ordinary_names_are_laid_by_the_columns_and_say_where_they_come_from(loose):
    cols = building()
    moved = [*cols[:12], *[(a + 9, b, c + 9, d) for a, b, c, d in cols[12:]]]      # four columns stand elsewhere on the floor above
    g = laid(grid_sheet(cols, NUM, ABC, WALLS, loose=loose), moved, WALLS)["S2"]
    assert g["status"] == "proven", g["why"]
    assert {ln["name"] for ln in g["lines"]} == {"1", "2", "3", "A", "B", "C"}
    assert max([off_in(g, n, v, 0) for n, v in NUM] + [off_in(g, n, v, 1) for n, v in ABC]) < 0.05
    f = g["from"]
    assert (f["sheet"], f["columns"], f["of"], f["walls"], f["of_walls"]) == ("GRIDLINES", 12, 16, 3, 3) and f["rms_in"] < 0.1
    assert GS.source_words(f, "S-102").startswith("Grid lines from GRIDLINES, laid on S-102 by 12 of its 16 columns and 3 of its 3 shear walls, usual error under 0.1 in")


@pytest.mark.parametrize("figures", [True, False])
def test_coordinate_names_prove_themselves_and_run_right_across(figures):
    cols = building()
    g = laid(grid_sheet(cols, COX, COY, figures=figures), cols)["S2"]
    assert g["status"] == "proven", g["why"]
    assert [ln["name"] for ln in g["lines"] if ln["family"] == g["lines"][0]["family"]] and {ln["name"] for ln in g["lines"]} == {
        "X 0'-0\"", "X 25'-0\"", "X 50'-0\"", "X 61'-1 3/8\"", "Y 0'-0\"", "Y -25'-0\"", "Y -50'-0\""}
    assert max(off_in(g, "X 61'-1 3/8\"", 733.375, 0), off_in(g, "Y -50'-0\"", 600.0, 1)) < 0.05
    assert not g["left_out"]


def test_a_coordinate_line_that_stands_elsewhere_than_its_name_says_is_left_out_and_named():
    cols = building()
    wrong = [*COX[:2], (COX[2][0], 606.0), COX[3]]
    g = laid(grid_sheet(cols, wrong, COY, figures=False), cols)["S2"]
    assert g["status"] == "proven" and "X 50'-0\"" not in {ln["name"] for ln in g["lines"]}
    left = {x["name"]: x["why"] for x in g["left_out"]}
    assert set(left) == {"X 50'-0\""} and "its name says" in left["X 50'-0\""] and "drawn" in left["X 50'-0\""]


def test_an_ordinary_line_whose_printed_distance_is_wrong_is_left_out():
    cols = building()
    pg = grid_sheet(cols, NUM, ABC)
    pg.directed_word_boxes = [(P.feet(352.0), *b[1:]) if b[0] == P.feet(340.0) else b for b in pg.directed_word_boxes]
    g = laid(pg, cols)["S2"]
    assert g["status"] == "proven" and "3" not in {ln["name"] for ln in g["lines"]} and "3" in {x["name"] for x in g["left_out"]}


def test_two_equal_groups_of_coordinate_lines_prove_nothing():
    xs = [(("X-", "0'-0\""), 0.0), (("X-", "25'-0\""), 300.0), (("X-", "50'-0\""), 611.0), (("X-", "75'-0\""), 911.0)]
    g = G.read_grids(grid_sheet([], xs, COY, figures=False), K)
    assert g["status"] == "not_proven" and not [ln for ln in g["lines"] if ln["name"].startswith("X")]


def test_the_place_of_a_line_is_the_lines_and_not_its_bubbles():
    cols = building()
    g = laid(grid_sheet(cols, COX, COY, beside=1.3), cols)["S2"]
    assert g["status"] == "proven" and off_in(g, "X 25'-0\"", 300.0, 0) < 0.05


@pytest.mark.parametrize("words, name", [(("X-", "25'-0\""), "X 25'-0\""), (("Y-", "-50'-0\""), "Y -50'-0\""), (("X", "-25'-0\""), "X -25'-0\""), (("N 125'-6 1/2\"",), "N 125'-6 1/2\""), (("Y-50'-0\"",), "Y -50'-0\""),
                                         (("DOOR", "12"), None), (("25'-0\"",), None), (("X-1",), None)])
def test_a_coordinate_as_a_name(words, name):
    got = G._coordinate_name([word(t, 100.0, 100.0 + 9 * i) for i, t in enumerate(words)], (100.0, 104.0, 18.0))
    assert (got and got[0]) == name


def test_a_sheet_turned_a_quarter_is_laid_and_its_lines_turn_with_it():
    cols = building()
    g = laid(grid_sheet(cols, NUM, ABC, WALLS, at=(1300.0, 300.0), turn=lambda x, y: (-y, x)), cols, WALLS)["S2"]
    assert g["status"] == "proven", g["why"]
    assert max([off_in(g, n, v, 0) for n, v in NUM] + [off_in(g, n, v, 1) for n, v in ABC]) < 0.05
    assert {round(ln["angle_deg"]) % 180 for ln in g["lines"] if ln["name"] in "123"} == {90}


# ── refused, with the reason ────────────────────────────────────────────────

def refused(g):
    assert g["S2"]["status"] != "proven" and not g["S2"]["lines"] and "from" not in g["S2"]
    return g["S2"]["why"]


def test_a_mirrored_sheet_is_refused():
    cols = building()
    assert "mirror image" in refused(laid(grid_sheet(cols, NUM, ABC, WALLS, at=(1500.0, 300.0), turn=lambda x, y: (-x, y)), cols, WALLS))


def test_an_even_grid_of_columns_that_fits_at_two_places_is_refused_until_the_walls_tell():
    even = [(x * 240.0, y * 240.0, x * 240.0 + 12, y * 240.0 + 24) for x in range(5) for y in range(4)]
    floor = [c for c in even if c[0] < 900.0]                   # the floor above has one row less: it fits at two places
    assert "nothing tells which is right" in refused(laid(grid_sheet(even, NUM, ABC), floor))
    walls = [*WALLS, (40.0, 500.0, 160.0, 510.0)]
    g = laid(grid_sheet(even, NUM, ABC, walls), floor, walls)["S2"]
    assert g["status"] == "proven", g["why"]
    assert off_in(g, "2", 300.0, 0) < 0.05 and off_in(g, "B", 260.0, 1) < 0.05


def test_too_few_common_columns_are_refused():
    cols, other = building(), building(seed=11)
    assert "of the 16 columns" in refused(laid(grid_sheet(cols, NUM, ABC), [*cols[:5], *other[5:]]))
    assert "too few" in refused(laid(grid_sheet(cols, NUM, ABC), cols[:4]))


def test_columns_that_agree_in_one_corner_only_are_refused():
    near = [(5, 0), (71, 13), (160, 2), (22, 88), (97, 131), (181, 104), (3, 203), (66, 219), (149, 190)]
    cols = [(float(x), float(y), x + (12.0 if i % 2 else 24.0), y + (24.0 if i % 2 else 12.0)) for i, (x, y) in enumerate([*near, *[(900 + 31 * i, 100 + 113 * i) for i in range(7)]])]
    above = [*cols[:9], *[(a - 40 - 7 * i, b + 5 * i + 9, c - 40 - 7 * i, d + 5 * i + 9) for i, (a, b, c, d) in enumerate(cols[9:])]]
    assert "one part of the building" in refused(laid(grid_sheet(cols, NUM, ABC), above))


def test_a_scale_that_is_not_known_is_refused():
    cols = building()
    assert "the scale of S-102 was not read" in refused(laid(grid_sheet(cols, NUM, ABC), cols, ppi=None))
    assert "scale" in refused(laid(grid_sheet(cols, NUM, ABC, scale=None), cols))
    assert refused(laid(grid_sheet(cols, NUM, ABC), cols, ppi=F * 1.33))


def test_two_grid_sheets_that_differ_are_both_refused():
    cols = building()
    second = dict(SHEET, page_id="G2", sheet_title="COLUMN LAYOUT", sheet_number="SV-2")
    other = grid_sheet(cols, [("1", 0.0), ("2", 330.0), ("3", 640.0)], ABC)
    assert "not the same one" in refused(laid(grid_sheet(cols, NUM, ABC), cols, more=[(second, other)]))
    assert laid(grid_sheet(cols, NUM, ABC), cols, more=[(second, grid_sheet(cols, NUM, ABC))])["S2"]["status"] == "proven"


def test_a_set_without_a_grid_sheet_says_what_it_said():
    cols = building()
    for title, page in (("ROOF PLAN", grid_sheet(cols, NUM, ABC)), ("SITE SURVEY", grid_sheet(cols, [], []))):
        g = laid(page, cols, ref=dict(SHEET, sheet_title=title))
        assert g == {"S2": none_printed()}


@pytest.mark.parametrize("title, yes", [("GRIDLINES", True), ("GRID LINE PLAN", True), ("COLUMN GRID", True), ("COLUMN LAYOUT PLAN", True), ("BOUNDARY SURVEY", True), ("STAKE-OUT PLAN", True), ("LAYOUT AND CONTROL PLAN", True),
                                        ("2ND FLOOR FRAMING PLAN", False), ("GENERAL NOTES", False), ("COLUMN SCHEDULE", False)])
def test_a_sheet_is_known_by_its_title_and_never_by_its_files_name(title, yes):
    assert bool(GS.candidates([dict(SHEET, sheet_title=title, sheet_number="C-1", file_name="GRIDLINES.pdf")], [])) is yes


# ── the framing plan's own grid, and the architect's ────────────────────────

def own_grid(step=0.0):
    """The framing plan's own proven lines; line 2 `step` inches from where the grid sheet has it."""
    at = lambda v, k: v * F + (50.0, 80.0)[k]
    return {"status": "proven", "why": None, "ppi": F, "checks": [], "left_out": [], "lines": [
        {"name": n, "family": 0, "p1_pt": [at(v + step * (n == "2"), 0), 0.0], "p2_pt": [at(v + step * (n == "2"), 0), 1500.0], "angle_deg": 90.0, "curved": False} for n, v in NUM] + [
        {"name": n, "family": 1, "p1_pt": [0.0, at(v, 1)], "p2_pt": [1500.0, at(v, 1)], "angle_deg": 0.0, "curved": False} for n, v in ABC]}


def test_the_framing_plans_own_grid_wins_and_a_difference_is_said():
    cols = building()
    same = laid(grid_sheet(cols, NUM, ABC), cols, own=own_grid())["S2"]
    assert same == own_grid()
    g = laid(grid_sheet(cols, NUM, ABC), cols, own=own_grid(4.0))["S2"]
    assert g["lines"] == own_grid(4.0)["lines"] and "from" not in g
    assert g["against"].startswith("CONTRADICTION: GRIDLINES has the line 2 0'-4\" from where S-102 has it")


def test_the_framing_plans_own_zero_wins_and_a_difference_is_said():
    cols = building()
    own = lambda dx: dict(none_printed(), datum={"at_pt": [50.0 + dx * F, 80.0], "y_up": True, "ppi": F, "columns": 14, "of": 16, "names": "centre", "corner": 0, "off": []})
    page = grid_sheet(cols, COX, COY)
    assert laid(page, cols, own=own(0.0))["S2"] == own(0.0)
    g = laid(page, cols, own=own(7.0))["S2"]
    assert g["datum"] == own(7.0)["datum"] and "0'-7\"" in g["against"]


def test_the_architects_grid_is_taken_when_no_grid_sheet_can_be():
    cols = building()
    ref = dict(SHEET, page_id="A2", sheet_title="2ND FLOOR PLAN", sheet_number="A-102", discipline="AR")
    page = grid_sheet(cols, NUM, ABC, scale='1/4"=1\'-0"')
    page.drawings = [dict(d, items=[(i[0], *[tuple(v * F / K for v in p) for p in i[1:]]) for i in d["items"]], rect=tuple(v * F / K for v in d["rect"])) for d in page.drawings]
    page.directed_word_boxes = [(b[0], *[v * F / K for v in b[1:5]], b[5]) for b in page.directed_word_boxes]
    g = laid(page, cols, ref=ref)
    assert g["S2"] == none_printed() and g["A2"]["status"] == "proven" and g["A2"]["from"]["kind"] == "architect"
    both = laid(page, cols, ref=ref, more=[(SHEET, grid_sheet(cols, NUM, ABC))])
    assert "A2" not in both and both["S2"]["from"]["kind"] == "layout"


# ── on the drawing ──────────────────────────────────────────────────────────

def floor(grids):
    return M.build([M.riser("2", "S-1", "sanitary", 230.25, 251, '4" UP&DN')], grids=grids)["2"]


def test_the_drawing_dimensions_the_sleeve_to_the_laid_lines_and_says_whose_they_are():
    src = {"kind": "layout", "sheet": "GRIDLINES", "page_id": "G1", "columns": 27, "of": 33, "walls": 0, "of_walls": 0, "rms_in": 0.4, "worst_in": 0.9}
    names = {"1": "X 0'-0\"", "2": "X 16'-8\"", "3": "X 35'-0\"", "A": "Y 0'-0\"", "B": "Y -22'-6\""}
    grid = dict(M.GRID, lines=[dict(ln, name=names[ln["name"]]) for ln in M.GRID["lines"]], **{"from": src})
    d, plain = floor({"S2": grid}), floor({"S2": M.GRID})
    s, t = d["sleeves"][0], plain["sleeves"][0]
    assert s["dims"]["x"]["text"] == "2'-6 1/4\" right of X 16'-8\"" and s["dims"]["x"]["distance_in"] == t["dims"]["x"]["distance_in"]
    assert s["tolerance_in"] > t["tolerance_in"] and "from" not in plain["grids"] and "against" not in plain["grids"]
    said = "Grid lines from GRIDLINES, laid on S-102 by 27 of its 33 columns, usual error 0.4 in"
    assert any(said in n for n in H.note_lines(d)) and d["grids"]["source_sheet"] == "GRIDLINES"
    text = dxf(d, {}).decode("ascii")
    assert "16'-8\"" in text and "laid on S-102" in text
    assert H.sheets(d, {}, {"project": "Test", "address": "", "date": ""})["pages"]


def test_a_contradiction_is_a_note_and_the_architects_grid_reaches_the_floor():
    d = floor({"S2": dict(M.GRID, against="CONTRADICTION: GRIDLINES has the line 2 0'-4\" from where S-102 has it")})
    assert any("CONTRADICTION: GRIDLINES" in str(n) for n in d["notes"]) and d["sleeves"][0]["dims"]
    none = dict(M.GRID, status="none_printed", why="no line", lines=[])
    d = floor({"S2": none, "A2": dict(M.GRID, datum=None, **{"from": {"kind": "architect", "sheet": "A-102", "page_id": "A2", "rms_in": 0.0}})})
    assert d["grids"]["status"] == "proven" and d["sleeves"][0]["dims"] and any("Grid lines from A-102, the architect's plan" in n for n in H.note_lines(d))
    assert not floor({"S2": none})["sleeves"][0]["dims"]


def test_the_reading_looks_for_a_grid_sheet_once_the_framing_plans_are_read(monkeypatch):
    seen = []
    monkeypatch.setattr(P.GS, "add", lambda grids, framing, floors, pages, skip, scales, open_page, mine=None: seen.append((sorted(framing), sorted(skip), [p["page_id"] for p in pages], floors)))

    def shut(ref):
        raise OSError("no file")
    P.read_sheets(plumbing=[M.riser("2", "P-1", "sanitary", 100, 100, "both")], structure=M.columns("2"), scales={"A2": M.PPI}, pages=[SHEET], open_page=shut)
    assert seen and seen[0][0] == ["S2"] and {"A2", "S2", "P-102"} <= set(seen[0][1]) and seen[0][2] == ["G1"] and seen[0][3] == [("A2", ("S2",))]


def test_a_grid_sheet_of_another_set_is_not_opened(monkeypatch):
    """A job with a filed set and a later one: each set's framing plans are held against that set's own sheets."""
    from lib import plan_sleeve_store as S
    later = dict(SHEET, page_id="G2", file_name="scan0002.pdf")
    refs = lambda *ids: [{"page_id": i, "file_name": "x.pdf", "page_number": 1, "sheet_number": i, "sheet_title": "PLAN"} for i in ids]  # noqa: E731
    seen = []
    real = GS.candidates

    def looked(pages, skip):                             # one entry a call: an id() of a list that is gone is given to the next one
        got = list(real(pages, skip))
        seen.append([p["page_id"] for p in got])
        return got
    monkeypatch.setattr(GS, "candidates", looked)

    def shut(ref):
        raise OSError("no file")
    rows = [dict(M.riser("2", "P-1", "sanitary", 100, 100, "both"), track=t) for t in ("filed", "post_co")]
    st = [dict(r, track=t) for t in ("filed", "post_co") for r in M.columns("2")]
    job = S.job_of([("filed", refs("A2") + [SHEET]), ("post_co", refs("A3") + [later])], rows, st, None)
    S.read(job, shut)
    got = [g for s in seen for g in [sorted(set(s) & {"G1", "G2"})] if g]
    assert [g for i, g in enumerate(got) if not i or g != got[i - 1]] == [["G1"], ["G2"]]
