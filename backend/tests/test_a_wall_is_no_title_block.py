"""WHERE THE DRAWING OF A SHEET ENDS (lib.plan_sheet_edge).

A plan that fills its sheet has walls as long as the line beside the title block. The leftmost long line was taken for that line, and everything right
of such a wall was gone from the walls, the tags and the counts, in silence. The other way round is as bad: a key plan or a legend in the title block
is no part of the plan. Made-up sheets, each with its strip on any of the four edges."""
import numpy as np
import pytest

from lib import plan_cells as PC
from lib import plan_scale as SC
from lib import plan_sheet as PS
from lib import plan_sheet_edge as E
from lib import plan_text_marks as TM

W, H, BLOCK = 2592.0, 1728.0, 180.0
SIDES = ("right", "bottom", "left", "top")
PT_PER_IN = {"1/8": 0.75, "3/16": 1.125, "1/4": 1.5, "3/8": 2.25, "1/2": 3.0, "1:50": 1.44}


def box(x0, y0, x1, y1):
    return [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]


def plan(ppi, w=W, h=H, left=60.0, strip=BLOCK, full=False):
    """A plan at this scale, as much building as the sheet holds beside a strip on the right: outer walls of two lines, inner walls from front to back, rooms between
    them. `full`: its walls run from border to border."""
    wide, high = (w - strip - 2 * left) * 0.98, h - (40 if full else 0.09 * h)
    x0, y0 = left, (h - high) / 2
    x1, y1, t = x0 + wide, y0 + high, 8 * ppi
    s = box(x0, y0, x1, y1) + box(x0 + t, y0 + t, x1 - t, y1 - t)
    for k in (0.3, 0.62, 0.8):
        x = x0 + k * wide
        s += [(x, y0, x, y1), (x + 5 * ppi, y0, x + 5 * ppi, y1)]
        s += [(x + 5 * ppi, y0 + high * q, min(x + 0.17 * wide, x1), y0 + high * q) for q in (0.2, 0.45, 0.7)]
    return s


def block(w=W, h=H, strip=BLOCK, border=20.0, twice=False, rows=(0.1, 0.2, 0.35, 0.5, 0.7, 0.85)):
    """The border, and the title block's line with its rows."""
    s = box(border, border, w - border, h - border) + (box(8, 8, w - 8, h - 8) if twice else [])
    x = w - border - strip
    return s + [(x, border, x, h - border)] + [(x, h * r, w - border, h * r) for r in rows]


SAID = ("OWNER", "ENGINEER", "DATE:", "DRAWN", "CHECKED", "SCALE", "PROJECT", "SHEET")


def words(w=W, h=H, strip=BLOCK, said=SAID):
    x = w - 20 - strip + 8
    return [(t, x, 120 + 150.0 * i, x + 60, 130 + 150.0 * i, "ltr") for i, t in enumerate(said)] + [("KITCHEN", 300, 300, 360, 310, "ltr")]


def turned(side, segs=(), ws=()):
    """The same sheet with its strip on another edge: (width, height, lines, words)."""
    w, h = (W, H) if side in ("right", "left") else (H, W)
    at = {"right": lambda u, v, w, h: (u, v), "bottom": lambda u, v, w, h: (v, u), "left": lambda u, v, w, h: (w - u, v), "top": lambda u, v, w, h: (v, h - u)}[side]
    lines = [(*at(a, b, w, h), *at(c, d, w, h)) for a, b, c, d in segs]
    out = []
    for t, x0, y0, x1, y1, d in ws:
        (a, b), (c, e) = at(x0, y0, w, h), at(x1, y1, w, h)
        out.append((t, min(a, c), min(b, e), max(a, c), max(b, e), {"right": d, "left": "rtl", "bottom": "ttb", "top": "btt"}[side]))
    return w, h, lines, out


def strip_of(side, area, w, h):
    return {"right": w - area.box[2], "left": area.box[0], "bottom": h - area.box[3], "top": area.box[1]}[side]


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("scale", PT_PER_IN)
def test_a_plan_that_fills_its_sheet_is_kept_whole(scale, side):
    for full in (False, True):
        for ws in (words(), ()):
            w, h, lines, said = turned(side, plan(PT_PER_IN[scale], full=full) + block(), ws)
            got = E.area(lines, w, h, said)
            assert (got.side, round(strip_of(side, got, w, h))) == (side, BLOCK + 20), (full, bool(ws), got)


def test_the_x_of_the_live_rule():
    for ppi in PT_PER_IN.values():
        assert PC.title_block_edge(plan(ppi) + block(), W, H) == W - 20 - BLOCK


@pytest.mark.parametrize("side", SIDES)
def test_without_a_title_block_nothing_is_cut(side):
    for frame in ([], box(20, 20, W - 20, H - 20), box(20, 20, W - 20, H - 20) + box(8, 8, W - 8, H - 8)):
        for ws in ([], [("KITCHEN", 300, 300, 360, 310, "ltr")], [("SCALE:", 300, 1600, 340, 1610, "ltr")]):
            w, h, lines, said = turned(side, plan(1.5, strip=0) + frame, ws)
            got = E.area(lines, w, h, said)
            assert got.box == (0.0, 0.0, w, h) and not got.known and "not proven" in got.why, (len(frame), ws, got)


@pytest.mark.parametrize("side", SIDES)
def test_a_border_within_a_border(side):
    for ws in (words(), ()):
        w, h, lines, said = turned(side, plan(1.5) + block(twice=True), ws)
        assert round(strip_of(side, E.area(lines, w, h, said), w, h)) == BLOCK + 20


def test_an_edge_drawn_double_is_one_edge_and_a_wall_beside_it_is_not():
    x = W - 20 - BLOCK
    assert E.area(plan(1.5) + block() + [(x - 14, 20, x - 14, H - 20)], W, H, words()).box[2] == x - 14
    assert E.area(plan(1.5) + block() + [(x - 14, 60, x - 14, H - 60)], W, H, words()).box[2] == x


@pytest.mark.parametrize("band", (6.0, 14.0, 50.0))
@pytest.mark.parametrize("side", SIDES)
def test_a_shaded_band_rules_a_title_block_off_as_a_line_does(side, band):
    """A filled strip and no stroke, and the rows of the block stop short of it: the sheet's own border was taken, and the whole title block for plan."""
    x = W - 20 - BLOCK
    rows = [(x + 8, H * r, W - 28, H * r) for r in (0.1, 0.2, 0.35, 0.5, 0.7, 0.85)]
    sheet = plan(1.5, strip=BLOCK + band) + box(20, 20, W - 20, H - 20) + box(x - band, 20, x, H - 20) + rows
    for ws in (words(), ()):
        w, h, lines, said = turned(side, sheet, ws)
        assert BLOCK + 20 - 0.1 <= strip_of(side, E.area(lines, w, h, said), w, h) <= BLOCK + 20 + band + 0.1


def test_a_line_the_plan_runs_through_is_none():
    grid = [(2000.0, 20.0, 2000.0, H - 20)] + [(1700, y, 2300, y) for y in (300, 600, 900)]
    for ws in (words(), ()):
        assert E.area(block() + grid, W, H, ws).box[2] == W - 20 - BLOCK


@pytest.mark.parametrize("side", SIDES)
def test_a_title_block_in_drawn_letters_beside_notes_that_speak_of_sheets(side):
    said = "THE OWNER SHALL DATE EACH DRAWING OF THE PROJECT AND STATE ITS SCALE".split()
    notes = [(t, 200.0 + 40 * i, 900, 235.0 + 40 * i, 910, "ltr") for i, t in enumerate(said)]
    x = W - 20 - BLOCK
    short = box(20, 20, W - 20, H - 20) + [(x, 20, x, H - 20)] + [(x + 6, y, W - 26, y) for y in (300, 700, 1200)]
    for segs, strip in ((plan(1.5) + block(), BLOCK + 20), (plan(1.5) + short, BLOCK + 20), (plan(1.5, strip=0) + box(20, 20, W - 20, H - 20), 0)):
        w, h, lines, said = turned(side, segs, notes)
        assert round(strip_of(side, E.area(lines, w, h, said), w, h)) == strip


@pytest.mark.parametrize("side", SIDES)
def test_the_foot_of_a_title_block_makes_no_strip_of_the_sheets_foot(side):
    """Most of its words stand in the corner, and a wall or a table's frame runs along the foot of the sheet above them."""
    low = [(t, W - 190, 1420 + 32.0 * i, W - 130, 1430 + 32.0 * i, "ltr") for i, t in enumerate(SAID)]
    segs = box(20, 20, W - 20, H - 20) + [(W - 200, 20, W - 200, H - 20), (20, 1390, W - 20, 1390), (60, 200, 60, 1390)]
    w, h, lines, said = turned(side, segs, low + [("SCALE:", 300, 1600, 340, 1610, "ltr"), ("SEAL", 300, 1640, 340, 1650, "ltr")])
    got = E.area(lines, w, h, said)
    assert (got.side, round(strip_of(side, got, w, h))) == (side, 200)


@pytest.mark.parametrize("side", SIDES)
def test_a_ruled_legend_along_the_foot_is_not_taken_for_the_title_block(side):
    """It is narrower than the title block and ends with that one's lower corner, where five of its eight words stand."""
    at = (120, 300, 600) + tuple(1600 + 20 * i for i in range(5))
    said = [(t, W - 190, y, W - 130, y + 8, "ltr") for t, y in zip(SAID, at)]
    segs = box(20, 20, W - 20, H - 20) + [(W - 200, 20, W - 200, H - 20), (20, 1580, W - 20, 1580)]
    w, h, lines, ws = turned(side, segs, said)
    got = E.area(lines, w, h, ws)
    assert (got.side, round(strip_of(side, got, w, h))) == (side, 200)


def test_a_table_along_the_other_edge_of_a_sheet_without_words():
    x = W - 20 - BLOCK
    for strip in (100, 300):
        table = [(20.0 + strip, 20, 20.0 + strip, H - 20)] + [(20, y, 20.0 + strip, y) for y in range(200, 1500, 100)]
        assert E.area(block() + table, W, H).box == (0.0, 0.0, x, H)


@pytest.mark.parametrize("side", SIDES)
def test_a_plain_title_block_of_one_line_and_two_fields(side):
    x = W - 20 - BLOCK
    for extra, strip in (([], BLOCK + 20), ([("DATE", 300, 1600, 340, 1610, "ltr")], 0)):      # (... and where such a word stands in the drawing too, it is not told)
        w, h, lines, said = turned(side, plan(1.5) + [(x, 20, x, H - 20)], words(said=("SHEET", "SCALE:")) + extra)
        assert round(strip_of(side, E.area(lines, w, h, said), w, h)) == strip


@pytest.mark.parametrize("side", SIDES)
def test_a_title_block_of_one_line_and_one_name_beside_drawings_with_their_scales(side):
    w, h = W, H
    under = [("SCALE:", 200.0, 0.8 * h, 240.0, 0.8 * h + 8, "ltr"), ("SCALE:", 900.0, 0.8 * h, 940.0, 0.8 * h + 8, "ltr")]
    name = [("SHEET", w - 150.0, 0.7 * h, w - 120.0, 0.7 * h + 8, "ltr"), ("TITLE", w - 117.0, 0.7 * h, w - 90.0, 0.7 * h + 8, "ltr")]
    line = [(w - BLOCK, 20.0, w - BLOCK, h - 20.0)]

    def read(segs, ws):
        wide, high, lines, said = turned(side, segs, ws)
        return E.area(lines, wide, high, said), wide, high
    got, wide, high = read(line, under + name)
    assert got.side == side and abs(strip_of(side, got, wide, high) - BLOCK) <= 1.0
    # the same line with the plan going on behind it is a wall, and a name alone takes nothing of the plan away
    rooms = [(w - BLOCK, y, w - BLOCK + 120.0, y) for y in (0.3 * h, 0.5 * h)]
    assert not read(line + rooms, under + name)[0].known
    # ... and so is a line with the scale of a drawing beyond it, or with no name at all
    assert not read(line, [("SCALE:", w - 150.0, 0.7 * h, w - 110.0, 0.7 * h + 8, "ltr")] + under)[0].known
    assert not read(line, under)[0].known


@pytest.mark.parametrize("side", SIDES)
def test_a_stamp_over_the_line_does_not_hide_it(side):
    """An approval stamp and a seal, each set half over the title block's line."""
    x = W - 20 - BLOCK
    stamps = box(x - 40, 1180, x + 40, 1280) + [(x - 30, 1200 + 12 * i, x + 30, 1200 + 12 * i) for i in range(5)] + box(x - 50, 300, x + 30, 380)
    large = box(x - 30, 1000, x + 140, 1170) + [(x - 25, 1020 + 30 * i, x + 135, 1020 + 30 * i) for i in range(5)]
    for ws in (words(), ()):
        for over in (stamps, large):
            w, h, lines, said = turned(side, plan(1.5) + block() + over, ws)
            assert round(strip_of(side, E.area(lines, w, h, said), w, h)) == BLOCK + 20


@pytest.mark.parametrize("side", SIDES)
def test_what_stands_in_the_title_block_is_not_the_plan(side):
    """A key plan and a small site plan in the strip, walls and all."""
    key = box(2410, 1000, 2550, 1180) + [(2450, 1000, 2450, 1180), (2500, 1000, 2500, 1180), (2410, 1090, 2550, 1090)]
    for ws in (words(), ()):
        w, h, lines, said = turned(side, plan(1.5) + block() + key, ws)
        got = E.area(lines, w, h, said)
        at = turned(side, [(2480, 1090, 2480, 1090), (1200, 800, 1200, 800)])[2]
        assert not got.holds(*at[0][:2]) and got.holds(*at[1][:2])


def test_a_ruled_column_of_notes_goes_with_the_title_block_and_a_room_does_not():
    x, to = 2000.0, W - 20 - BLOCK
    column = [(x, 20, x, H - 20)] + [(x, y, to, y) for y in (400, 900)]
    assert E.area(block() + column, W, H, words()).box[2] == x
    assert E.area(block() + column + [(x, 1200, x + 90, 1200)], W, H, words()).box[2] == to      # something else starts on it: a wall
    assert E.area(block() + column[:1], W, H, words()).box[2] == to                              # nothing shows it is a column


def test_a_few_words_do_not_make_a_strip():
    """A note of the plan that speaks of a sheet and its scale, right of a long wall."""
    for ws in (words(said=("SHEET", "SCALE")), [(t, 1900.0 + 50 * i, 1500, 1940.0 + 50 * i, 1510, "ltr") for i, t in enumerate(("SEE", "SHEET", "DRAWING"))]):
        got = E.area(plan(1.5, strip=0) + box(20, 20, W - 20, H - 20), W, H, ws)
        assert got.box[2] == W


class Page:
    """A page as the readers see it."""
    rotation, page_number, path, frame_refusal, _box = 0, 1, "made up", None, (0, 0, W, H)

    def __init__(self, w, h, segs, ws):
        self.width, self.height, self.directed_word_boxes = w, h, ws
        self.drawings = [{"items": [("l", (a, b), (c, d))], "rect": (min(a, c), min(b, d), max(a, c), max(b, d)), "layer": "", "width": 1.0, "colour": (0, 0, 0),
                          "filled": False} for a, b, c, d in segs]
        self.words = [(t, (x0 + x1) / 2, (y0 + y1) / 2) for t, x0, y0, x1, y1, _d in ws]


@pytest.mark.parametrize("side", SIDES)
def test_the_readers_see_the_whole_plan_and_nothing_of_the_title_block(side):
    far = ("EF-1", 2300.0, 1400.0, 2324.0, 1408.0, "ltr")                                             # in the last room of the plan
    key = ("EF-2", 2480.0, 1400.0, 2504.0, 1408.0, "ltr")                                             # in the title block's legend
    page = Page(*turned(side, plan(1.5) + block(), words() + [far, key]))
    corners = PS.viewport(PS.corners([s for s in PS.display_segments(page)]), page)
    x0, y0, x1, y1 = E.of_page(page).box
    assert len(corners) and (corners[:, 0] <= x1).all() and (corners[:, 1] <= y1).all() and (corners[:, 0] >= x0).all() and (corners[:, 1] >= y0).all()
    last = turned(side, [(60 + (W - BLOCK - 120) * 0.98, 800, 0, 0)])[2][0][:2]                       # the plan's outer wall, farthest from the other edge
    gap = np.abs(corners[:, 0 if side in ("right", "left") else 1] - last[0 if side in ("right", "left") else 1]).min()
    assert gap < 1.0
    tags = {t for t, _b in TM.printed(E.within(page), x1)}
    assert "EF-1" in tags and "EF-2" not in tags


def test_a_scale_in_a_title_block_at_the_foot_is_the_sheets(monkeypatch):
    page = Page(*turned("bottom", plan(1.5) + block(), words()))
    page.directed_word_boxes += [("1/4\"", 1000, 2500, 1020, 2508, "ltr"), ("=", 1024, 2500, 1028, 2508, "ltr"), ("1'-0\"", 1032, 2500, 1056, 2508, "ltr")]
    asked = []
    real = SC.find_scale_notes
    monkeypatch.setattr(SC, "find_scale_notes", lambda boxes, *a, **k: asked.append(real(boxes, *a, **k)) or asked[-1])
    SC.read_sheet(page)
    assert [len(n) for n in asked] == [0, 1]


def test_words_of_another_frame_say_nothing():
    """A turned page whose words stand in another frame than its lines: told by its lines alone."""
    page = Page(W, H, plan(1.5) + block(), [(t, y, x, y + 60, x + 8, "ltr") for t, x, y, *_r in words()])
    page.frame_refusal = "the page is rotated"
    assert E.of_page(page).box == (0.0, 0.0, W - 20 - BLOCK, H)
