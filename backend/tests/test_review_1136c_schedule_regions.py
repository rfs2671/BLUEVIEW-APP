"""THIRD independent review of #1136, P1: `tag_column_row` dropped real tags and the short count went out confirmed.

The invariant now lives in two places only:
  pts.proven_schedule_regions(page)   a place is a TABLE ROW only inside a PROVEN schedule region (a ruled grid under a
                                      column head, or a titled list of >= 3 rows under one); nothing else is excluded
  the census guard                    every standalone printed mark minus the proven regions must be counted or the mark is
                                      refused (plan_openings.layerless_records: printed > counted -> refused)
Synthetic drawings only (the repo is public). Written to FAIL on 359a31ce."""
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_openings as op  # noqa: E402
from lib import plan_tag_symbols as pts  # noqa: E402

FAMS = {"DOOR SCHEDULE": {"tags": ["D3"], "shapes": {"D3": "hexagon"}, "form": "panels_text"}}


def hexagon(cx, cy, w=24, h=16):
    p = [(cx - w / 2, cy), (cx - w / 4, cy - h / 2), (cx + w / 4, cy - h / 2), (cx + w / 2, cy), (cx + w / 4, cy + h / 2),
         (cx - w / 4, cy + h / 2)]
    items = [("l", p[i], p[(i + 1) % 6]) for i in range(6)]
    return {"rect": (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), "items": items, "colour": (0, 0, 0), "width": 0.5}


def word(t, x0, y0, x1, y1):
    return (t, float(x0), float(y0), float(x1), float(y1), "ltr")


def line(x0, y0, x1, y1):
    return {"rect": (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)), "items": [("l", (x0, y0), (x1, y1))],
            "colour": (0, 0, 0), "width": 0.5}


def mkpage(words, draws):
    return SimpleNamespace(drawings=draws, directed_word_boxes=words, _box=(0, 0, 1400, 900), width=1400.0, height=900.0,
                           rotation=0, close=lambda: None)


def tag(cx, cy, mark="D3", w=24, h=16, around=True):
    ws = [word(mark, cx - 6, cy - 3, cx + 6, cy + 3)]
    if around:                      # the plan around every tag: a room name and a dimension on its text line
        ws += [word("BEDROOM", cx + 40, cy - 3, cx + 70, cy + 3), word("11'-0\"", cx + 100, cy - 3, cx + 120, cy + 3)]
    return ws, [hexagon(cx, cy, w, h)]


def run(page, mark="D3", fams=FAMS):
    with patch.object(op, "ocr_symbols_of", lambda p_, f_: {"symbols": [], "unread": [], "other": []}):
        res = op.layerless_records(page, fams, {t: n for n, f in fams.items() for t in f["tags"]}, None, None)
    counted = sum(1 for rs in res["records"].values() for r in rs if r["tag"] == mark)
    refused = {c["tag"] for c in res.get("count_refused") or []}
    return counted, refused


def _next_mark(mark, i):
    import re as _re
    m = _re.match(r"^([A-Z]+-?)(\d+)(.*)$", mark)
    return f"{m.group(1)}{int(m.group(2)) + i}{m.group(3)}" if m else f"{mark}{i}"


def schedule(head="TAG", rows=4, pitch=20, x=100, y=500, title="DOOR SCHEDULE", ruled=False, mark="D3"):
    """A schedule printed on the plan sheet: a title, a head row, `rows` rows of the mark. Returns (words, drawings, ys)."""
    ws, dr, ys = [], [], []
    if title:
        ws.append(word(title.split()[0], x, y - 40, x + 40, y - 30))
        ws.append(word("SCHEDULE" if "SCHEDULE" in title else title.split()[-1], x + 44, y - 40, x + 100, y - 30))
    hx = x
    for part in head.split():                               # the text layer prints "DOOR NO." as two words
        ws.append(word(part, hx, y, hx + 7 * len(part), y + 6))
        hx += 7 * len(part) + 3
    ws += [word("SIZE", x + 80, y, x + 100, y + 6),
           word("TYPE" if head != "TYPE" else "FINISH", x + 160, y, x + 180, y + 6)]
    for i in range(rows):
        ry = y + pitch + pitch * i
        ys.append(ry)
        # a schedule's marks are DISTINCT (the first row is the mark under test; the others are its neighbours D4, D5 ...)
        ws += [word(mark if i == 0 else _next_mark(mark, i), x + 2, ry, x + 14, ry + 6), word("3'-0\"X7'-0\"", x + 80, ry, x + 120, ry + 6), word("A", x + 160, ry, x + 166, ry + 6)]
    if ruled:
        top = y - 6
        bottoms = [top] + [y + pitch + pitch * i - 7 for i in range(rows + 1)]
        for by in bottoms:
            dr.append(line(x - 10, by, x + 300, by))
        for vx in (x - 10, x + 60, x + 140, x + 300):
            dr.append(line(vx, top, vx, bottoms[-1]))
    return ws, dr, ys


# ── the two repros from the review ─────────────────────────────────────────

def test_a_note_with_TYPE_above_a_tag_does_not_remove_the_tag():
    words, draws = [], []
    for cx, cy in [(300, 100), (600, 300), (600, 500)]:
        w_, d_ = tag(cx, cy)
        words += w_
        draws += d_
    words += [word('5/8"', 276, 84, 292, 90), word("TYPE", 294, 84, 310, 90), word("X", 312, 84, 316, 90),
              word("GWB", 318, 84, 332, 90), word("EA.", 334, 84, 344, 90), word("SIDE", 346, 84, 362, 90)]
    counted, refused = run(mkpage(words, draws))
    assert counted == 3 and not refused, (counted, refused)


def test_a_unit_label_above_a_column_of_stacked_tags_does_not_remove_the_column():
    words, draws = [], []
    for i in range(6):
        w_, d_ = tag(600, 300 + 26 * i, "D3", w=20, h=12)
        words += w_
        draws += d_
    words += [word("UNIT", 560, 272, 588, 278), word("TYPE", 592, 272, 608, 278), word("B", 610, 272, 614, 278)]
    counted, refused = run(mkpage(words, draws))
    assert counted == 6 and not refused, (counted, refused)


# ── real schedule variants are excluded, and only when PROVEN ──────────────

HEADS = ["TAG", "MARK", "NO.", "DOOR NO.", "NUMBER", "TYPE", "ID", "SYMBOL"]


@pytest.mark.parametrize("head", HEADS)
@pytest.mark.parametrize("pitch", [14, 20, 30])
def test_a_titled_unruled_schedule_is_excluded_under_every_common_head_and_row_pitch(head, pitch):
    ws, dr, ys = schedule(head=head, rows=4, pitch=pitch)
    page = mkpage(ws, dr)
    regions = pts.proven_schedule_regions(page)
    boxes, _ = pts.word_frame(page)
    rows = [b for b in boxes if b[0] in {"D3", "D4", "D5", "D6", "D7"}]
    assert len(rows) == 4 and all(pts.table_place(b, regions) for b in rows), (head, pitch, regions)


@pytest.mark.parametrize("head", HEADS)
@pytest.mark.parametrize("pitch", [14, 20, 30])
def test_a_ruled_schedule_is_excluded_without_any_title(head, pitch):
    ws, dr, ys = schedule(head=head, rows=3, pitch=pitch, title=None, ruled=True)
    page = mkpage(ws, dr)
    regions = pts.proven_schedule_regions(page)
    boxes, _ = pts.word_frame(page)
    rows = [b for b in boxes if b[0] in {"D3", "D4", "D5", "D6", "D7"}]
    assert len(rows) == 3 and all(pts.table_place(b, regions) for b in rows), (head, pitch, regions)


def test_a_table_with_no_title_and_no_grid_is_NOT_proven_so_its_rows_are_refused_not_dropped():
    ws, dr, _ys = schedule(rows=4, title=None)
    real = []
    for cx, cy in [(300, 100), (700, 200)]:
        w_, d_ = tag(cx, cy)
        real += w_
        dr += d_
    counted, refused = run(mkpage(ws + real, dr))
    # the two hexagon tags are read; the four unproven rows are census places nobody counted: refused, never confirmed
    assert refused == {"D3"}, (counted, refused)


@pytest.mark.parametrize("ruled", [False, True])
@pytest.mark.parametrize("head", ["TAG", "NO.", "NUMBER"])
def test_a_schedule_row_on_the_plan_sheet_is_a_printed_place_that_is_asked_about_never_dropped(ruled, head):
    ws, dr, _ys = schedule(head=head, rows=4, ruled=ruled, title=None if ruled else "DOOR SCHEDULE")
    for cx, cy in [(300, 100), (700, 200), (700, 300)]:
        w_, d_ = tag(cx, cy)
        ws += w_
        dr += d_
    counted, refused = run(mkpage(ws, dr))
    # THE ROW IS A CENSUS PLACE (nothing on a plan sheet is dropped automatically): three read tags + one row nobody counted
    # is refused and ASKED ("a tag on the plan, or a row of a table?"), never confirmed at 3
    assert refused == {"D3"} and counted == 0, (counted, refused)


# ── property test: any layout, many spacings: never a silent undercount ────

def _layout(seed, table):
    rnd = random.Random(seed)
    words, draws = [], []
    real = 0
    cells = [(x, y) for x in range(150, 1000, 170) for y in range(80, 380, 100)]
    rnd.shuffle(cells)
    for cx, cy in cells[:rnd.randint(2, 8)]:
        w_, d_ = tag(cx, cy, around=rnd.random() < 0.8)
        words += w_
        draws += d_
        real += 1
        if rnd.random() < 0.5:      # a rated-wall note / unit label / keynote line printed above this tag, at any spacing
            d = rnd.choice([8, 12, 16, 20, 28, 40])
            note = rnd.choice([['5/8"', "TYPE", "X", "GWB"], ["UNIT", "TYPE", "B"], ["MARK", "ALL", "DOORS"], ["NO.", "4", "BAR"],
                               ["TAG", "TYPE"], ["SEE", "TYPE", "A"]])
            x = cx - 24
            for t in note:
                words.append(word(t, x, cy - 3 - d - 6, x + 6 * len(t), cy - 3 - d))
                x += 6 * len(t) + 4
    if rnd.random() < 0.6:          # a stacked run of tags (closets) under a label, 20 to 40 pt apart
        pitch = rnd.choice([20, 22, 26, 30, 40])
        n = rnd.randint(2, 6)
        for i in range(n):
            w_, d_ = tag(1150, 420 + pitch * i, w=20, h=12, around=False)
            words += w_
            draws += d_
            real += 1
        words += [word("UNIT", 1120, 420 - 30, 1140, 420 - 24), word("TYPE", 1144, 420 - 30, 1164, 420 - 24)]
    if rnd.random() < 0.5:          # a corridor of aligned identical tags
        for i in range(rnd.randint(2, 5)):
            w_, d_ = tag(200 + 90 * i, 600, around=False)
            words += w_
            draws += d_
            real += 1
    if rnd.random() < 0.5:          # a keynote list: head word, numbered rows, text beside
        for i in range(rnd.randint(2, 6)):
            words += [word("NO.", 40, 700, 56, 706)] if i == 0 else []
            words += [word(str(i + 1), 40, 712 + 14 * i, 46, 718 + 14 * i), word("PROVIDE", 70, 712 + 14 * i, 110, 718 + 14 * i)]
    if table == "titled":
        ws, dr, _ = schedule(head=rnd.choice(["TAG", "MARK", "NO.", "NUMBER"]), rows=rnd.randint(3, 6),
                             pitch=rnd.choice([14, 20, 30]), x=1000, y=700)
        words += ws
        draws += dr
    elif table == "ruled":
        ws, dr, _ = schedule(head=rnd.choice(["TAG", "MARK", "NO.", "DOOR NO."]), rows=rnd.randint(3, 6),
                             pitch=rnd.choice([14, 20, 30]), x=1000, y=700, title=None, ruled=True)
        words += ws
        draws += dr
    elif table == "untitled":
        ws, dr, _ = schedule(rows=rnd.randint(3, 6), pitch=rnd.choice([14, 20, 30]), x=1000, y=700, title=None)
        words += ws
        draws += dr
    return mkpage(words, draws), real


@pytest.mark.parametrize("table", [None, "titled", "ruled"])
@pytest.mark.parametrize("seed", range(25))
def test_any_layout_is_counted_exactly_or_asked_and_a_table_on_the_sheet_is_always_asked(seed, table):
    page, real = _layout(seed, table)
    counted, refused = run(page)
    if table is None:
        assert counted == real and not refused, (seed, table, counted, real, refused)
    else:                           # the table's D3 row is a printed place: asked, never dropped and never counted
        assert refused == {"D3"} and counted == 0, (seed, table, counted, real, refused)


@pytest.mark.parametrize("seed", range(25))
def test_an_unproven_table_is_never_a_silent_undercount(seed):
    page, real = _layout(seed, "untitled")
    counted, refused = run(page)
    assert "D3" in refused or counted == real, (seed, counted, real)       # the invariant: counted short => refused


def test_a_misflagged_table_symbol_is_refused_by_the_census_guard():
    """The guard does not trust the table flag: a symbol the table test wrongly set aside leaves a printed place nobody
    counted, and the mark is refused, never confirmed short."""
    words, draws = [], []
    syms = []
    for cx, cy in [(300, 100), (600, 300), (600, 500)]:
        w_, d_ = tag(cx, cy)
        words += w_
        draws += d_
        syms.append({"text": "D3", "x": cx, "y": cy, "box": (cx - 12, cy - 8, cx + 12, cy + 8), "shape": "hexagon", "table": False})
    syms[0]["table"] = True
    page = mkpage(words, draws)
    with patch.object(op, "tag_symbols_of", lambda pg: {"symbols": [dict(s) for s in syms], "why": None}):
        counted, refused = run(page)
    assert refused == {"D3"} and counted == 0, (counted, refused)


# ── 588 audit: a ruled "ROOM # / AREA SF." table (light and air) lists A2, B1, D1 as ROOM numbers, not tags ─────────────

@pytest.mark.parametrize("head", [["ROOM", "#"], ["#"], ["ITEM"], ["REF"]])
def test_a_ruled_table_headed_ROOM_number_is_a_table_like_region_so_its_room_numbers_are_asked_about(head):
    ws, dr = [], []
    x, y = 100, 500
    hx = x
    for part in head:
        ws.append(word(part, hx, y, hx + 8 * len(part), y + 6))
        hx += 8 * len(part) + 3
    ws.append(word("AREA", x + 80, y, x + 110, y + 6))
    ys = [y - 6, y + 12, y + 30, y + 48, y + 66]
    for i, ry in enumerate(ys[1:-1]):
        ws += [word("A2" if i == 0 else f"A{2 + i}", x + 2, ry + 3, x + 14, ry + 9), word("96", x + 80, ry + 3, x + 90, ry + 9)]
    for by in ys:
        dr.append(line(x - 10, by, x + 200, by))
    for vx in (x - 10, x + 70, x + 200):
        dr.append(line(vx, ys[0], vx, ys[-1]))
    for cx, cy in [(300, 100), (700, 200)]:
        w_, d_ = tag(cx, cy, "A2")
        ws += w_
        dr += d_
    fams = {"WINDOW SCHEDULE": {"tags": ["A2"], "shapes": {"A2": "hexagon"}, "form": "panels_text"}}
    counted, refused = run(mkpage(ws, dr), "A2", fams)
    assert counted == 0 and refused == {"A2"}, (head, counted, refused)


# ── 588 audit: families that SHARE a label (wall type W2 is a diamond, window W2 is a hexagon) ────────────────────────────

def diamond(cx, cy, w=22, h=22):
    p = [(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)]
    items = [("l", p[i], p[(i + 1) % 4]) for i in range(4)]
    return {"rect": (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), "items": items, "colour": (0, 0, 0), "width": 0.5}


def _shared_label_page(diamonds=3, windows=2, draw_diamonds=True):
    words, draws = [], []
    for i in range(windows):
        w_, d_ = tag(200 + 220 * i, 150, "W2", around=False)
        words += w_
        draws += d_
    for i in range(diamonds):
        cx, cy = 200 + 150 * i, 400
        words.append(word("W2", cx - 6, cy - 3, cx + 6, cy + 3))
        if draw_diamonds:
            draws.append(diamond(cx, cy))
    return mkpage(words, draws)


WIN = {"WINDOW SCHEDULE": {"tags": ["W2"], "shapes": {"W2": "hexagon"}, "form": "panels_text"}}


def test_a_wall_type_diamond_that_shares_the_window_label_is_accounted_for_not_refused():
    counted, refused = run(_shared_label_page(), "W2", WIN)
    assert counted == 2 and not refused, (counted, refused)           # the windows are counted, the wall-type diamonds are not, no refusal


def test_a_shared_label_whose_diamond_is_not_read_stays_in_the_census_and_refuses():
    counted, refused = run(_shared_label_page(draw_diamonds=False), "W2", WIN)
    assert refused == {"W2"}, (counted, refused)                      # an unread symbol never excuses a word


def test_when_the_set_does_not_establish_the_windows_shape_the_diamond_stays_in_the_census():
    fams = {"WINDOW SCHEDULE": {"tags": ["W2"], "shapes": {}, "form": "panels_text"}}
    counted, refused = run(_shared_label_page(), "W2", fams)
    assert "W2" in refused or counted == 5, (counted, refused)        # never a silent short count


def test_a_diamond_of_a_different_label_family_never_hides_a_missing_window_tag():
    # three diamonds are read, but one window word has no symbol at all: refused
    page = _shared_label_page(windows=2)
    page.directed_word_boxes = list(page.directed_word_boxes) + [word("W2", 900, 150, 912, 156)]
    counted, refused = run(page, "W2", WIN)
    assert refused == {"W2"}, (counted, refused)


def test_a_different_shape_symbol_on_a_word_outside_the_census_cannot_pay_for_a_missing_window_word():
    """The diamond's word stands in a PROVEN schedule table (so it is no census place); the diamond must not be counted as
    accounting for another W2 word that has no symbol (cancellation)."""
    page = _shared_label_page(diamonds=0, windows=1)
    ws, dr, _ = schedule(rows=3, mark="W2", title="WALL SCHEDULE", x=900, y=500)
    page.directed_word_boxes = list(page.directed_word_boxes) + ws + [word("W2", 300, 300, 312, 306)]   # a window word, no symbol
    page.drawings = list(page.drawings) + dr + [diamond(902 + 6, 520 + 3)]                              # a diamond round a table row
    counted, refused = run(page, "W2", WIN)
    assert refused == {"W2"}, (counted, refused)
