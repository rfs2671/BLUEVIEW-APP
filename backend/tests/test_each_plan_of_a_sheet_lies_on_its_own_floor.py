"""A MECHANICAL OR SPRINKLER SHEET OF SEVERAL PLANS, on made-up plans (no customer drawing): each plan by its own title on the architect's plan of its own floor, through the
real reading and the real line-up; a plan whose title or place is not proven has no lines and says why."""
from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_the_3d_shows_ducts_and_sprinkler_pipes import Page as Drawn  # noqa: E402
from lib import plan_run_lines as RL  # noqa: E402
from lib import plan_sleeve_ducts as DU  # noqa: E402
from lib import plan_sleeve_store as SV  # noqa: E402

PPI = 0.75                      # points per inch at 1/8" = 1'-0", ... 9 points to the foot
NOTE = 'SCALE: 1/8" = 1\'-0"'
WIDE, HIGH = 900.0, 300.0


class Page(Drawn):
    """A sheet with plans on it. The rest is what a page of a file has."""
    page_number, frame_shift, frame_refusal, is_picture = 1, (0.0, 0.0), None, False

    def __init__(self, width=1200.0, height=900.0):
        super().__init__()
        self.width, self.height = width, height

    def walls(self, floor, x0, y0):
        """The walls of a made-up floor: rooms of their own sizes for every floor inside one outline."""
        r = random.Random(f"floor {floor}")
        w = dict(layer="A-WALL", colour=(0.4, 0.4, 0.4))
        put = lambda a, b, c, d: self.line((x0 + a, y0 + b), (x0 + c, y0 + b), (x0 + c, y0 + d), (x0 + a, y0 + d), (x0 + a, y0 + b), **w)      # noqa: E731
        put(0, 0, WIDE, HIGH)
        put(4.5, 4.5, WIDE - 4.5, HIGH - 4.5)
        y = 4.5
        for deep in (r.uniform(75, 110), r.uniform(60, 90), 400.0):
            end, x = min(y + deep, HIGH - 4.5), 4.5
            while x < WIDE - 60:
                to = min(x + r.uniform(35, 130), WIDE - 4.5)
                put(x + 1.5, y + 1.5, to - 1.5, end - 1.5)
                if r.random() < 0.5:                       # a closet in the corner of the room
                    put(to - r.uniform(14, 24), y + 3.0, to - 3.0, y + r.uniform(16, 30))
                x = to
            y = end

    def titled(self, text, x, y, scale=NOTE):
        self.note(x, y, [text] + ([scale] if scale else []), high=9.0)

    def register(self, x, y):
        self.box(x, y, 7, 7, cross=2)

    def run(self, x0, y0, long=320.0, size="8X6"):
        """One duct between two registers, with its size."""
        self.register(x0, y0)
        self.register(x0 + long, y0)
        self.pen((x0 + 3.5, y0), (x0 + long - 3.5, y0))
        self.word(size, x0 + long / 2, y0 - 5)


#: where the two plans of a sheet stand, one over the other
ONE, TWO = (120.0, 60.0), (120.0, 470.0)
UNDER = 330.0


def arch(floor, at=ONE, title=None):
    p = Page()
    p.walls(floor, *at)
    p.titled(title or f"FLOOR {floor}", at[0], at[1] + UNDER)
    return p


def hvac(titles=("1ST FLOOR HVAC PLAN", "2ND FLOOR HVAC PLAN"), floors=("1", "2"), scale=NOTE):
    p = Page()
    for i, (at, f, t) in enumerate(zip((ONE, TWO), floors, titles)):
        p.walls(f, *at)
        p.run(at[0] + 200 + 100 * i, at[1] + 130)
        if t:
            p.titled(t, at[0], at[1] + UNDER, scale)
    return p


def ref(n, title, disc):
    return {"page_id": n, "sheet_number": n, "sheet_title": title, "discipline": disc, "file_name": "made-up.pdf", "page_number": 1}


def read(pages, refs, page_of=None, scales=None, monkeypatch=None):
    """The stored rows of the real reading."""
    page_of = {"1": "A-101", "2": "A-102"} if page_of is None else page_of
    held = {"plumbing": [{"level": f"FLOOR_{f}", "page_id": p, "stacks": [], "record_type": "x"} for f, p in page_of.items()], "structure": [], "titles": {}}
    held["scales"] = {p: PPI for p in page_of.values()} if scales is None else scales

    class S:
        pass
    S.page_of, S.pages = dict(page_of), {r["page_id"]: r for r in refs}
    monkeypatch.setattr(DU, "_set_of", lambda _h: S)

    def open_page(r):
        if isinstance(pages[r["page_id"]], Exception):
            raise pages[r["page_id"]]
        return pages[r["page_id"]]
    held["trades"] = DU.read_sheets(held, refs, open_page)
    return held["trades"]["sheets"], SV.sideways([{"track": "filed", "held": held, "pages": refs}], open_page, 60.0)


SHEETS = {"A-101": lambda: arch("1"), "A-102": lambda: arch("2"), "M-101": hvac}
REFS = [ref("A-101", "FIRST FLOOR PLAN", "AR"), ref("A-102", "SECOND FLOOR PLAN", "AR"), ref("M-101", "FIRST AND SECOND FLOOR HVAC PLANS", "ME")]


def of(rows):
    return {tuple(r["levels"]): r for r in rows}


def ends(r):
    return [[tuple(round(v) for v in p) for p in q["pts"]] for q in r["lines"]]


def test_each_plan_of_a_sheet_stands_on_the_architects_plan_of_its_own_floor(monkeypatch):
    pages = {k: f() for k, f in SHEETS.items()}
    _sheets, rows = read(pages, REFS, monkeypatch=monkeypatch)
    got = of(rows)
    assert set(got) == {("FLOOR_1",), ("FLOOR_2",)}
    one, two = got[("FLOOR_1",)], got[("FLOOR_2",)]
    assert (one["arch_page_id"], two["arch_page_id"]) == ("A-101", "A-102")
    # (the second plan is drawn 410 points further down its sheet than the architect draws that floor)
    for r, x0 in ((one, 320), (two, 420)):
        (a, b), = ends(r)
        assert sorted((a, b)) == [(x0 + 4, 190), (x0 + 316, 190)]
        assert r["lines"][0]["size"] == "8x6" and r["why_none"] is None
    assert one["plan_title"] == "1ST FLOOR HVAC PLAN" and one["plan_box"][3] < two["plan_box"][1]


def test_titles_over_their_plans_and_titles_between_two_plans_that_touch(monkeypatch):
    over = Page()
    for f, at, t in (("1", ONE, "1ST FLOOR HVAC PLAN"), ("2", TWO, "2ND FLOOR HVAC PLAN")):
        over.walls(f, *at)
        over.run(at[0] + 200, at[1] + 130)
        over.titled(t, at[0], at[1] - 34)
    joined = hvac()
    for x in (300.0, 600.0):                               # a line down the sheet makes one body of ink of the two
        joined.line((x, ONE[1]), (x, TWO[1] + HIGH), layer="A-GRID", colour=(0.7, 0.7, 0.7))
    for sheet in (over, joined):
        _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": sheet}, REFS, monkeypatch=monkeypatch)
        assert [(r["levels"], r["arch_page_id"], [y for q in ends(r) for _x, y in q]) for r in rows] == [(["FLOOR_1"], "A-101", [190, 190]), (["FLOOR_2"], "A-102", [190, 190])]


def test_the_architects_sheet_of_two_plans_is_asked_for_the_plan_of_the_floor(monkeypatch):
    both = Page()
    both.walls("1", *ONE)
    both.titled("FIRST FLOOR PLAN", ONE[0], ONE[1] + UNDER)
    both.walls("2", *TWO)
    both.titled("SECOND FLOOR PLAN", TWO[0], TWO[1] + UNDER)
    refs = [ref("A-101", "FIRST AND SECOND FLOOR PLANS", "AR"), ref("M-102", "SECOND FLOOR HVAC PLAN", "ME"), REFS[2]]
    alone = Page()                                         # one floor on a sheet of its own, in the place where the architect draws the other one
    alone.walls("2", *ONE)
    alone.run(420, 190)
    alone.titled("2ND FLOOR HVAC PLAN", ONE[0], ONE[1] + UNDER)
    for sheet in ({"M-102": alone}, {"M-101": hvac()}):
        used = [refs[0]] + [r for r in refs[1:] if r["page_id"] in sheet]
        _s, rows = read(dict(sheet, **{"A-101": both}), used, page_of={"1": "A-101", "2": "A-101"}, monkeypatch=monkeypatch)
        two = of(rows)[("FLOOR_2",)]
        assert ends(two) and all(y == 600 for q in ends(two) for _x, y in q), two["why_none"]
        assert two["arch_box"][1] == pytest.approx(TWO[1], abs=6)


@pytest.mark.parametrize("titles, scale, floors", [((None, "2ND FLOOR HVAC PLAN"), NOTE, None), (("HVAC PLAN", "HVAC PLAN"), NOTE, None), (("1ST FLOOR HVAC PLAN", "ENLARGED PLAN"), NOTE, {"FLOOR_1"})])
def test_a_plan_without_a_title_that_names_its_floor_has_no_lines_and_says_why(monkeypatch, titles, scale, floors):
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": hvac(titles, scale=scale)}, REFS, monkeypatch=monkeypatch)
    if floors is None:
        assert rows and not any(r["lines"] for r in rows) and all("titles" in r["why_none"] or "title" in r["why_none"] for r in rows)
    else:
        assert {v for r in rows if r["lines"] for v in r["levels"]} == floors and all(y == 190 for r in rows for q in ends(r) for _x, y in q)


def test_a_sheet_of_details_that_names_no_floor_keeps_its_own_reason(monkeypatch):
    refs = REFS[:2] + [ref("M-101", None, "ME")]
    sheets, (row,) = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": hvac((None, None))}, refs, monkeypatch=monkeypatch)
    assert sheets[0]["why_not"] and row["why_none"] == sheets[0]["why_not"] and not row["lines"]


def test_titles_that_are_lettered_in_strokes_are_read(monkeypatch):
    from test_grid_lines_and_stroke_lettering import write
    m = hvac((None, None))
    for t, at in (("1ST FLOOR HVAC PLAN", ONE), ("2ND FLOOR HVAC PLAN", TWO)):
        for i, line in enumerate((t, "SCALE 1/8 1-0")):
            for poly in write(line, at[0], at[1] + UNDER + 16 * i, 9.0):
                m.line(*poly, layer="M-TEXT")
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": m}, REFS, monkeypatch=monkeypatch)
    assert [(r["levels"], r["arch_page_id"], r.get("plan_title"), len(r["lines"])) for r in rows] == [
        (["FLOOR_1"], "A-101", "1ST FLOOR HVAC PLAN", 1), (["FLOOR_2"], "A-102", "2ND FLOOR HVAC PLAN", 1)], [r["why_none"] for r in rows]


def test_a_plan_of_another_building_part_is_not_laid_by_force(monkeypatch):
    """The second plan is titled for the floor, and draws other walls."""
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": hvac(floors=("1", "9"))}, REFS, monkeypatch=monkeypatch)
    got = of(rows)
    assert got[("FLOOR_1",)]["lines"] and not got[("FLOOR_2",)]["lines"] and got[("FLOOR_2",)]["why_none"]


def test_no_line_runs_from_one_plan_into_the_other(monkeypatch):
    m = hvac()
    m.pen((320, 193.5), (320, 596.5))                      # from a register of the first plan straight down to one drawn in the second
    m.register(320, 600)
    _s, rows = read({"A-101": arch("1"), "A-102": arch("2"), "M-101": m}, REFS, monkeypatch=monkeypatch)
    assert [len(r["lines"]) for r in rows] == [1, 1]       # each its own duct, and not the line between them
    assert all(0 <= y - ONE[1] <= HIGH for r in rows for q in ends(r) for _x, y in q)
    assert all(abs(a[1] - b[1]) <= 1 for r in rows for a, b in ends(r))


def test_a_floor_no_pipe_was_read_for_stands_on_the_plan_titled_for_it(monkeypatch):
    """No plumbing plan of the fourth floor gave a page: its architect's sheet says "PROPOSED 4TH FLOOR", and the scale is the one both sheets print."""
    m = Page()
    m.walls("4", *ONE)
    m.run(320, 190)
    m.titled("4TH FLOOR HVAC PLAN", ONE[0], ONE[1] + UNDER)
    refs = [ref("A-104", "PROPOSED 4TH FLOOR", "AR"), ref("A-504", "4TH FLOOR DETAILS", "AR"), ref("M-104", "FOURTH FLOOR HVAC PLAN", "ME")]
    _s, rows = read({"A-104": arch("4", title="4TH FLOOR"), "M-104": m}, refs, page_of={}, monkeypatch=monkeypatch)
    row, = rows
    assert row["arch_page_id"] == "A-104" and ends(row) == [[(324, 190), (636, 190)]], row["why_none"]


def test_a_title_that_names_a_second_floor_is_asked_for_its_plans(monkeypatch):
    """"4TH FLOOR AND PENTHOUSE PLAN": the reading of the title holds the penthouse alone."""
    m = hvac(("4TH FLOOR HVAC PLAN", "PENTHOUSE HVAC PLAN"), ("4", "PH"))
    refs = [ref("A-104", "FOURTH FLOOR PLAN", "AR"), ref("M-104", "MECHANICAL 4TH FLOOR AND PENTHOUSE PLAN", "ME")]
    _s, rows = read({"A-104": arch("4"), "M-104": m}, refs, page_of={"4": "A-104"}, monkeypatch=monkeypatch)
    got = of(rows)
    assert ends(got[("FLOOR_4",)]) == [[(324, 190), (636, 190)]]
    assert all(not r["lines"] and r["why_none"] for v, r in got.items() if v != ("FLOOR_4",)) and len(got) == 2


def test_the_sleeve_drawing_keeps_the_same_whether_the_lines_are_read_or_not_and_when_they_fail(monkeypatch):
    from lib import plan_sheet_pieces as PC
    pages = lambda: {"A-101": arch("1"), "A-102": arch("2"), "M-101": hvac()}                                         # noqa: E731
    sheets, _rows = read(pages(), REFS, monkeypatch=monkeypatch)
    held = {"plumbing": [], "structure": [], "scales": {"A-101": PPI, "A-102": PPI}}
    p = pages()
    assert DU.read_sheets(held, REFS, lambda r: p[r["page_id"]])["sheets"] == sheets

    def broken(*_a):
        raise ValueError("made up")
    monkeypatch.setattr(PC, "pieces", broken)
    again, rows = read(pages(), REFS, monkeypatch=monkeypatch)
    assert again == sheets and all(r["not_read"] and not r["lines"] and "could not be read" in r["why_none"] for r in rows) and rows


def test_an_alternate_plan_of_a_floor_is_not_shown_over_the_plan_of_it():
    k = 12.0 / 18.0
    p = Page()
    p.run(200, 200)
    got = RL.of_sheet(p, None, True, [], k)
    q = Page()
    q.run(200, 420)
    alt = RL.of_sheet(q, None, True, [], k)
    reg = {"a5": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}
    sh = lambda pid, title, floors=("5",): {"page_id": pid, "sheet": pid, "title": title, "trade": "mechanical", "floors": list(floors), "regs": reg, "why_not": None, "file_name": "m.pdf"}      # noqa: E731
    put = lambda sheets: RL.rows("filed", sheets, {"m5": got, "alt": alt}, {"5": "a5"}, {"a5": 1.5}, lambda s, a: lambda p: True)                                                                # noqa: E731
    main, other = put([sh("m5", "FIFTH FLOOR HVAC PLAN"), sh("alt", "FIFTH FLOOR ALTERNATE HVAC PLAN")])
    assert main["lines"] and not other["lines"] and "alternate" in other["why_none"]
    row, = put([sh("alt", "FIFTH FLOOR ALTERNATE HVAC PLAN")])
    assert row["lines"]                                    # the only plan there is


def test_a_plan_that_was_not_read_keeps_its_own_earlier_row_and_no_other():
    old = lambda t, n: {"record_type": RL.RECORD, "track": "filed", "page_id": "m", "plan_title": t, "lines": [n], "not_read": False, "_id": n}      # noqa: E731
    had = [old("1ST FLOOR", 1), old("2ND FLOOR", 2)]
    new = [dict(old("1ST FLOOR", 11)), dict(old("2ND FLOOR", 0), lines=[], not_read=True)]
    assert sorted(r["lines"][0] for r in RL.kept(new, had, ["m"])) == [2, 11]
    all_lost = [dict(old(None, 0), lines=[], not_read=True)]
    assert sorted(r["lines"][0] for r in RL.kept(all_lost, had, ["m"])) == [1, 2]


# ── an architect's plan that is a picture ───────────────────────────────────

class Picture(Page):
    """The architect's sheet put out as a picture: its walls are in no list of lines."""
    is_picture = True

    def __init__(self, page):
        super().__init__(page.width, page.height)
        self._of, self.directed_word_boxes = page, page.directed_word_boxes

    def render(self, clip, dpi):
        from PIL import Image, ImageDraw
        s = dpi / 72.0
        x0, y0, x1, y1 = clip
        im = Image.new("RGB", (round((x1 - x0) * s), round((y1 - y0) * s)), "white")
        d = ImageDraw.Draw(im)
        for g in self._of.drawings:
            for it in g["items"]:
                d.line([((x - x0) * s, (y - y0) * s) for x, y in it[1:]], fill=(20, 20, 20), width=2)
        return im


def test_a_sheet_is_laid_on_an_architects_plan_that_is_a_picture(monkeypatch):
    m = Page()
    m.walls("4", 60.0, 100.0)
    m.run(260, 230)
    m.titled("4TH FLOOR HVAC PLAN", 60, 100 + UNDER)
    refs = [ref("A-104", "FOURTH FLOOR PLAN", "AR"), ref("M-104", "FOURTH FLOOR HVAC PLAN", "ME")]
    _s, (row,) = read({"A-104": Picture(arch("4")), "M-104": m}, refs, page_of={"4": "A-104"}, monkeypatch=monkeypatch)
    assert row["why_none"] is None and row["registration"]["usable"]
    (a, b), = [q["pts"] for q in row["lines"]]
    assert a == pytest.approx([323.5, 190], abs=0.75) and b == pytest.approx([636.5, 190], abs=0.75)
    _s, (row,) = read({"A-104": Picture(arch("7")), "M-104": m}, refs, page_of={"4": "A-104"}, monkeypatch=monkeypatch)
    assert not row["lines"] and row["why_none"]            # another plan in the picture


# ── what is new of the lines themselves ─────────────────────────────────────

def test_pipes_go_on_beyond_the_last_wall_and_never_onto_another_plan():
    """An open garage: the walls both sheets draw end above it, its pipes hang on those of the house."""
    p = Page()
    p.pen((300, 200), (300, 700), 2.0)
    for y in (300, 400, 500, 600):
        p.pen((300, y), (500, y), 2.0)
        for x in (400, 500):
            p.ring(x, y, 4.0)
            p.ring(x, y, 2.0)
    got = RL.of_sheet(p, None, False, [], 12.0 / 18.0)
    assert len(got["heads"]) == 8
    reg = {"a1": {"usable": True, "rms_in": 0.2, "scale": 1.0, "dx": 0.0, "dy": 0.0}}
    sh = {"page_id": "s", "sheet": "SP-1", "title": "FIRST FLOOR", "trade": "sprinkler", "floors": ["1"], "regs": reg, "why_not": None, "file_name": "s.pdf"}
    for past, heads in ((None, 8), (False, 4)):            # beside the plan: not said; on the plan of another floor: never
        row, = RL.rows("filed", [sh], {"s": got}, {"1": "a1"}, {"a1": 1.5}, lambda s, a: lambda q: True if q[1] < 450 else past)
        assert len(row["heads"]) == heads, past


def curl(p, x, y, up=True):
    """The small S that breaks a line off, its middle at (x, y), in two halves."""
    a, b = (x - 4.5, y), (x + 4.5, y)
    p.path([("c", a, (x - 3.5, y - 3), (x - 1, y - 3), (x, y))])
    p.path([("c", (x, y), (x + 1, y + 3), (x + 3.5, y + 3), b)])


def test_a_fan_of_dryer_ducts_broken_off_is_read_with_each_ones_size():
    """Seven ducts from their risers' rings to an S each, the sizes beside the S."""
    p = Page()
    for i in range(7):
        x = 300.0 + 14 * i
        p.ring(x, 200 + 3 * i, 3.0, slash=True)
        p.note(x - 40 - 30 * i, 140 - 12 * i, ['4"Ø UP'], to=((x, 200 + 3 * i), 3.0), high=4.0)
        end = 300.0 + 10 * i
        p.pen((x, 203 + 3 * i), (x, end), 0.7)
        curl(p, x, end)
        p.directed_word_boxes.append(('4"Ø', x - 2, end + 5, x + 2, end + 17, "ttb"))
    from lib import plan_duct_marks as D
    got = RL.ducts(p, D.read(p, True)["marks"], None, 12.0 / 18.0)
    assert [q["size"] for q in got["lines"]] == ['4"Ø'] * 7
    assert sorted(round(max(y for _x, y in q["pts"])) for q in got["lines"]) == [300 + 10 * i for i in range(7)]


def test_risers_that_move_over_without_a_size_or_a_floor_are_counted_and_not_drawn():
    p = Page()
    for i in range(5):
        x = 300.0 + 12 * i
        for y in (300, 340):
            p.ring(x, y, 3.0)
        p.pen((x, 303), (x, 337), 0.7)
    got = RL.ducts(p, [], None, 12.0 / 18.0)
    assert got["lines"] == [] and len(got["unread"]) == 5
