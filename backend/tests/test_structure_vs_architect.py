"""The structural plan and the architect's plan are compared where they draw the same concrete.

Synthetic pages only (a legend, concrete bodies, a door); nothing here reads a drawing. Every test names one rule.
The wording rule is checked everywhere: the two plans differ, ask the engineer and the architect, never which
one is right.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_structure_vs_arch as V  # noqa: E402

PPI = 1.125                      # 3/16" = 1'-0": points per real inch
CONC = (214, 214, 214)
STUD = (253, 245, 200)


def rect_item(x0, y0, x1, y1):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return [("l", pts[i], pts[i + 1]) for i in range(4)]


def shape(x0, y0, x1, y1, colour, filled=True):
    return {"items": rect_item(x0, y0, x1, y1), "rect": (x0, y0, x1, y1), "layer": "", "filled": filled,
            "colour": colour, "width": None}


def poly_shape(pts, colour):
    items = [("l", pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": True,
            "colour": colour, "width": None}


def inches(w, h):
    return w * PPI, h * PPI


def legend(concrete_fill=CONC, other_fill=STUD):
    """Four swatch rows down the left, a description beside each: rows 1-2 say CONCRETE, rows 3-4 do not."""
    d, words = [], []
    for i, (fill, text) in enumerate([(concrete_fill, "CONCRETE"), (concrete_fill, "CONCRETE"), (other_fill, "STUD"),
                                      (other_fill, "FRAME")]):
        y = 100 + i * 50
        d.append(shape(55, y, 110, y + 24, fill))
        words.append((text, 155.0, y + 4.0, 208.0, y + 14.0, "ltr"))
    return d, words


class Page:
    def __init__(self, drawings, words=()):
        self.drawings = drawings
        self.directed_word_boxes = list(words)
        self.directed_words = [(w[0],) + tuple(w[1:]) for w in words]

    def close(self):
        pass


def body(x0, y0, w_in, h_in, fill=CONC):
    w, h = inches(w_in, h_in)
    return shape(x0, y0, x0 + w, y0 + h, fill)


def col_row(level, x0, y0, w_in, h_in, sheet="A-101", s_sheet="S-200", rot=False):
    """A structural row: its outline in the A frame (the S frame is the same shifted)."""
    w, h = inches(w_in, h_in)
    pa = [[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]]
    ps = [[x - 379.0, y + 147.0] for x, y in pa]
    return {"level": level, "element": "column", "polygon_a": pa, "polygon_s": ps, "placement": "placed",
            "attrs": {"material": "concrete", "drawn_as": "at_level", "thickness_in": float(min(w_in, h_in)),
                      "length_in": float(max(w_in, h_in)), "size_in": f"{min(w_in, h_in):g}x{max(w_in, h_in):g}"},
            "a_sheet": {"page_id": "A14", "page_number": 14, "sheet_number": sheet, "file_name": "AR.pdf"},
            "s_sheet": {"page_id": "S4", "page_number": 4, "sheet_number": s_sheet, "file_name": "ST.pdf"}}


def wall_row(level, x0, y0, w_in, h_in):
    r = col_row(level, x0, y0, w_in, h_in)
    r["element"] = "shear_wall"
    return r


def run(rows, page, reg=None):
    summary = {"pairs": [{"level": r, "registration": reg or {"rms_in": 0.4, "max_in": 1.0}}
                         for r in sorted({x["level"] for x in rows})]}
    # the members' own sizes fix the scale; four members at least
    return V.check({"rows": rows, "summary": summary}, lambda ref: page)


def four(level="FLOOR_1", first=None):
    """Four same-size columns (the scale proof needs them) with the first replaced by `first`."""
    rows = [col_row(level, 400 + 60 * i, 600, 12, 24) for i in range(4)]
    if first:
        rows[0] = first
    return rows


def page_for(*bodies):
    d, w = legend()
    return Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(1, 4)] + list(bodies), w)


def only(out, floor="FLOOR_1"):
    return [m for m in out["members"] if floor in m["floors"]]


# ── the paint is learned ─────────────────────────────────────────────────────────────────────────────────────

def test_paint_is_learned_from_the_legend_rows_that_say_concrete():
    d, w = legend()
    got = V.learn_paint(Page(d, w))
    assert got["concrete"] == [CONC]


def test_a_sheet_that_paints_concrete_another_colour_is_read_by_its_own_legend():
    """The architect of another set paints concrete (180,200,230): nothing about 214 may be assumed."""
    new = (180, 200, 230)
    d, w = legend(concrete_fill=new)
    rows = four(first=col_row("FLOOR_1", 400, 600, 12, 24))
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24, fill=new) for i in range(4)], w)
    out = run(rows, pg)
    assert out["not_checked"] == [] and all(m["differences"] == ["same"] for m in only(out))
    # and the old paint on this sheet is not concrete
    pg2 = Page(d + [body(400, 600, 12, 24, fill=CONC)], w)
    assert V.learn_paint(pg2)["concrete"] == [new]


def test_a_paint_in_a_concrete_row_and_in_another_row_is_not_concrete():
    d, w = legend()
    d.append(shape(55, 300, 110, 324, CONC))                      # a stud row painted with the concrete grey too
    w.append(("STUD", 155.0, 304.0, 208.0, 314.0, "ltr"))
    assert V.learn_paint(Page(d, w))["concrete"] == []


def test_a_sheet_with_no_legend_is_not_compared_and_says_so():
    rows = four()
    out = run(rows, Page([body(400, 600, 12, 24)], []))
    # three of the four columns he draws nothing of: that is told in one line, and no size or place of any column is
    assert [(i["element"], i["count"]) for i in out["items"]] == [("not_shown", [3, 0])] and out["not_checked"] and "legend" in out["not_checked"][0]["why"]


def test_a_swatch_table_elsewhere_on_the_sheet_is_not_the_legend():
    d, w = legend()
    d.append(shape(47, 1422, 152, 1435, CONC))                    # a lighting table far below, in the same column
    w.append(("LIGHT", 160.0, 1424.0, 200.0, 1434.0, "ltr"))
    assert V.learn_paint(Page(d, w))["concrete"] == [CONC]


# ── the differences ──────────────────────────────────────────────────────────────────────────────────────────

def test_same_size_and_place_is_same():
    rows = four()
    pg = Page(legend()[0] + [body(400 + 60 * i, 600, 12, 24) for i in range(4)], legend()[1])
    out = run(rows, pg)
    assert out["items"] == []
    assert all(m["differences"] == ["same"] for m in out["members"])


def test_column_drawn_smaller_by_the_architect_is_larger_on_the_structural_plan():
    """The structural 20x30 against the architect's 12x24 (the Baily case, 1st floor)."""
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    out = run(four(first=first), page_for(body(400, 600, 12, 24)))
    it = out["items"][0]
    assert it["differences"] == ["larger"] and it["struct_in"] == [20, 30] and it["arch_in"] == [12, 24]
    assert it["kind"] == V.KIND and it["floors"] == ["FLOOR_1"]
    assert "two plans differ" in it["sentence"] and "ask the engineer and the architect" in it["sentence"]
    for banned in ("wrong", "mistake", "should be", "error", "correct"):
        assert banned not in it["sentence"].lower()


def test_column_turned_a_quarter_turn_is_turned():
    """Structural 12x30 stands across; the architect draws 24x12 lying along (column 33's case)."""
    first = col_row("FLOOR_1", 400, 600, 12, 30)
    w, h = inches(24, 12)
    out = run(four(first=first), page_for(shape(400, 600 + 30 * PPI - h, 400 + w, 600 + 30 * PPI, CONC)))
    d = out["items"][0]["differences"]
    assert "turned" in d


def test_a_square_column_is_never_called_turned():
    first = col_row("FLOOR_1", 400, 600, 24, 24)
    out = run(four(first=first), page_for(body(400, 600, 24, 24)))
    assert out["items"] == []


def test_a_shift_over_the_limit_is_reported_in_inches():
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    out = run(four(first=first), page_for(body(400 + 12 * PPI, 600, 12, 24)))       # 12 in along x
    it = out["items"][0]
    assert it["differences"] == ["shifted"] and abs(it["shift_in"] - 12.0) < 0.6
    assert "stands about 12 inches from where the architect draws it" in it["sentence"]


def test_a_shift_inside_the_limit_is_same():
    """The limit is the floor's worst registration residual plus half the pen sum: 1 in here, so 1.0 is not reported."""
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    out = run(four(first=first), page_for(body(400 + 1.0 * PPI, 600, 12, 24)))
    assert out["items"] == []


def test_the_limit_is_made_of_the_registration_residual_and_the_line_width():
    lim = V.limits({"rms_in": 0.4, "max_in": 1.0}, PPI)
    assert lim["registration_worst_in"] == pytest.approx(1.33, abs=0.01)         # 1/4" units -> true inches at 3/16"
    assert lim["size_in"] == pytest.approx(lim["structural_pen_in"] + lim["architect_edge_in"], abs=0.01)
    assert lim["shift_in"] == pytest.approx(lim["registration_worst_in"] + lim["size_in"] / 2, abs=0.02)
    worse = V.limits({"rms_in": 0.8, "max_in": 2.0}, PPI)
    assert worse["shift_in"] > lim["shift_in"]                                    # a worse registration reports less


def test_a_difference_under_the_size_limit_is_same():
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    out = run(four(first=first), page_for(body(400, 600, 12.5, 24.6)))
    assert out["items"] == []


def test_no_concrete_at_all_is_not_drawn():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    d, w = legend()
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(1, 4)], w)
    out = run(four(first=first), pg)
    assert out["items"][0]["differences"] == ["not_drawn"]
    assert "draws no concrete there" in out["items"][0]["sentence"]


def test_concrete_with_no_structural_member_is_counted_behind_the_detail_not_listed():
    """Refuse rooms, mechanical rooms, corridor walls: the framing plan does not carry them. Not a disagreement."""
    d, w = legend()
    out = run(four(), Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + [body(900, 300, 12, 24)], w))
    assert out["items"] == []
    assert out["not_on_framing"] and out["not_on_framing"][0]["count"] == 1
    assert any("not on the framing plan" in s_ for s_ in out["summary"])


def test_a_label_box_drawn_over_a_body_is_not_a_difference():
    """A parking stall number: a white box and a thin red outline drawn on top of the concrete body."""
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    label = shape(400 + 2, 600 + 2, 400 + 10, 600 + 14, (255, 255, 255))
    red = shape(400 + 1, 600 + 1, 400 + 11, 600 + 15, (145, 0, 0), filled=False)
    pg = page_for(body(400, 600, 12, 24), label, red)
    out = run(four(first=first), pg)
    assert out["items"] == []


def test_a_wall_drawn_in_pieces_round_a_door_is_one_wall_with_a_gap():
    """Structural: one 12x120 wall. Architect: two bodies with a 36 in gap between."""
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    rows = four() + [w]
    d, words = legend()
    pieces = [body(200, 300, 12, 40), body(200, 300 + 76 * PPI, 12, 44)]
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + pieces, words)
    out = run(rows, pg)
    it = [i for i in out["items"] if i["element"] == "shear_wall_core"]
    assert it and it[0]["differences"] == ["absent_in_architect"]
    assert it[0]["stretches"][0]["long_in"] == pytest.approx(36.0, abs=2.0)


def test_a_wall_the_architect_draws_whole_is_same():
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    d, words = legend()
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + [body(200, 300, 12, 120)], words)
    assert [i for i in run(four() + [w], pg)["items"] if i["element"] == "shear_wall_core"] == []


# ── what a difference hits ───────────────────────────────────────────────────────────────────────────────────

def test_a_door_the_larger_outline_reaches_is_named_and_comes_first():
    """The structural 24x24 stands where the architect draws a 36 in exit door with its frame: the door is
    reported with how much of the clear opening is overlapped, and it sorts before a plain difference."""
    first = col_row("FLOOR_1", 400, 600, 24, 24)
    plain = col_row("FLOOR_1", 700, 600, 20, 30)
    rows = four(first=first)
    rows[1] = plain
    d, w = legend()
    door = {"kind": "door", "axis": "v", "c": 400 + 6 * PPI, "t": 4.0, "a0": 600 + 0 * PPI, "a1": 600 + 24 * PPI,
            "frame_deg": 0.0, "hinge": "a0", "swing_side": 1, "width_in": 24.0, "leaf_in": 24.0,
            "_tag": {"tag": "FE2", "exit": True}}
    arch = V.read_arch(Page(d + [body(400, 600 + 12 * PPI, 12, 12)], w), PPI, doors=False)
    arch["doors"] = [door]
    pgs = Page(d + [body(400, 600 + 12 * PPI, 12, 12), body(700, 600, 12, 24)] + [body(400 + 60 * i, 600, 12, 24) for i in (2, 3)], w)
    lim = V.limits({"rms_in": 0.4, "max_in": 1.0}, PPI)
    c = V.compare_member(rows[0], arch["bodies"], lim, PPI)
    hits = V.hits_of(c, arch, PPI)
    assert hits and hits[0]["what"] == "exit door" and hits[0]["label"] == "FE2"
    assert hits[0]["clear_opening_overlap_in"] > 0 and hits[0]["width_in"] == 24.0
    out = run(rows, pgs)
    assert out["items"]                                            # the plain one is there
    ranked = sorted([{"rank": V._rank(hits)}, {"rank": V._rank([])}], key=lambda i: i["rank"])
    assert ranked[0]["rank"] == 0


def test_hits_are_ordered_door_then_room_then_stall_then_nothing():
    mk = lambda w: [{"what": w}]
    ranks = [V._rank(mk("exit door")), V._rank(mk("door")), V._rank(mk("window")), V._rank(mk("room")),
             V._rank(mk("parking stall line")), V._rank([])]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks)


# ── grouping and wording ─────────────────────────────────────────────────────────────────────────────────────

def test_a_column_on_several_floors_is_one_item_with_its_floors():
    rows = []
    for lv in ("FLOOR_2", "FLOOR_3"):
        rows += four(lv, first=col_row(lv, 400, 600, 20, 30))
    for r in rows:
        r["a_sheet"] = dict(r["a_sheet"])
    out = run(rows, page_for(body(400, 600, 12, 24)))
    its = [i for i in out["items"] if i["differences"] == ["larger"]]
    assert len(its) == 1 and its[0]["floors"] == ["FLOOR_2", "FLOOR_3"]
    assert "floors 2 to 3" in its[0]["sentence"].lower()


def test_summary_counts_per_floor_in_one_sentence():
    members = [{"element": "column", "floors": ["FLOOR_1"], "differences": ["larger"]} for _ in range(14)]
    members.append({"element": "column", "floors": ["FLOOR_1"], "differences": ["same"]})
    assert V.summarize(members)[0].startswith("14 columns on the 1st floor are larger on the structural plan.")
    assert V.summarize(members[:1])[0].startswith("1 column on the 1st floor is larger on the structural plan.")
    for line in V.summarize(members):
        assert line.endswith("The two plans differ: ask the engineer and the architect.")


def test_item_carries_polygons_in_both_frames():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    out = run(four(first=first), page_for(body(400, 600, 12, 24)))
    pg = out["items"][0]["polygons"]
    assert pg["structural_a"] and pg["structural_s"] and pg["architect_a"]
    assert pg["structural_s"][0] != pg["structural_a"][0]


def test_every_sentence_ends_with_the_ask_and_never_picks_a_side():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    out = run(four(first=first), page_for(body(400, 600, 12, 24), body(900, 300, 12, 24)))
    assert out["items"]
    for it in out["items"]:
        assert it["sentence"].endswith("The two plans differ: ask the engineer and the architect.")


# ── 588 ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_layered_steel_stud_set_is_not_compared():
    """588: wall rows are steel studs (material cold-formed, not concrete). The check says so and reads nothing."""
    rows = [{"level": "FLOOR_2", "element": "column", "polygon_a": [[0, 0], [10, 0], [10, 10], [0, 10]],
             "polygon_s": [[0, 0], [10, 0], [10, 10], [0, 10]], "placement": "placed",
             "attrs": {"material": "steel_stud", "drawn_as": "at_level"},
             "a_sheet": {"page_id": "A1", "page_number": 1, "sheet_number": "A-201"},
             "s_sheet": {"page_id": "S1", "page_number": 1, "sheet_number": "S-101"}}]

    def boom(_ref):
        raise AssertionError("a steel-stud set must not even open an architectural page")
    out = V.check({"rows": rows, "summary": {"pairs": []}}, boom)
    assert out["applicable"] is False and out["items"] == []
    assert "steel studs" in out["not_checked"][0]["why"]


# ── round 2: tilted bodies, cores, merging, words, stalls ───────────────────────────────────────────────────

import math  # noqa: E402


def tilted(cx, cy, w_in, h_in, deg, fill=CONC):
    w, h = w_in * PPI / 2, h_in * PPI / 2
    c, s_ = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    pts = [(cx + a * c - b * s_, cy + a * s_ + b * c) for a, b in ((-w, -h), (w, -h), (w, h), (-w, h))]
    return poly_shape(pts, fill)


def test_a_tilted_body_is_measured_along_its_own_edges():
    """A 24x12 body turned 5 degrees reads 12x24, not the bounding box (27 x 15 or so)."""
    mr = V.min_rect([tuple(p) for p in [(0, 0)]] + [(x, y) for x, y in V._subpaths(tilted(500, 500, 24, 12, 5.3))[0]])
    pts = V._subpaths(tilted(500, 500, 24, 12, 5.3))[0][:-1]
    mr = V.min_rect(pts)
    assert round(mr["short"] / PPI) == 12 and round(mr["long"] / PPI) == 24


def test_a_tilted_architect_column_the_same_size_is_same():
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    cx, cy = 400 + 6 * PPI, 600 + 12 * PPI
    out = run(four(first=first), page_for(tilted(cx, cy, 12, 24, 4.0)))
    assert out["items"] == [], out["items"]


def test_a_core_whose_corner_is_owned_by_another_piece_is_not_a_difference():
    """Structural: two limbs meeting at a corner. Architect: the same concrete cut the other way round."""
    limbs = [wall_row("FLOOR_1", 200, 300, 12, 120), wall_row("FLOOR_1", 200 + 12 * PPI, 300, 100, 12)]
    d, words = legend()
    arch = [body(200, 300, 112, 12), body(200, 300 + 12 * PPI, 12, 108)]          # same L, cut along the other limb
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + arch, words)
    assert [i for i in run(four() + limbs, pg)["items"] if i["element"] == "shear_wall_core"] == []


def test_one_column_across_floors_is_one_item_when_the_sheets_shift_a_few_points():
    rows = four("FLOOR_1", first=col_row("FLOOR_1", 400, 600, 20, 30))
    rows += four("FLOOR_2", first=col_row("FLOOR_2", 403.0, 598.5, 20, 30))
    out = run(rows, page_for(body(400, 600, 12, 24)))
    its = [i for i in out["items"] if i["element"] == "column"]
    assert len(its) == 1 and its[0]["floors"] == ["FLOOR_1", "FLOOR_2"] and len(its[0]["per_floor"]) == 2


def test_the_place_is_a_room_label_with_its_area_figure_never_a_coordinate_or_a_note():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    d, w = legend()
    w = w + [("CORRIDOR", 380.0, 640.0, 440.0, 650.0, "ltr"), ("122SF", 395.0, 652.0, 430.0, 662.0, "ltr"),
             ("SLOPED", 380.0, 560.0, 420.0, 570.0, "ltr"), ("FLOOR", 424.0, 560.0, 450.0, 570.0, "ltr")]
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(1, 4)] + [body(400, 600, 12, 24)], w)
    it = run(four(first=first), pg)["items"][0]
    assert "CORRIDOR (122 SF)" in it["sentence"] and "SLOPED" not in it["sentence"]
    assert "position" not in it["sentence"] and " pt" not in it["sentence"]


def stall_page(extra):
    d, w = legend()
    lines = [shape(430 + i * 115, 300, 434 + i * 115, 544, (251, 251, 115)) for i in range(7)]
    numbers = []
    for i, n in enumerate(("4", "5")):
        x = 440 + i * 115
        numbers.append(shape(x, 520, x + 9, 540, (145, 0, 0), filled=False))
    words = w + [("4", 442.0, 524.0, 448.0, 536.0, "ltr"), ("5", 557.0, 524.0, 563.0, 536.0, "ltr")]
    return Page(d + lines + numbers + extra, words)


def test_a_column_on_a_stall_line_is_a_parking_item_with_clear_width_architect_against_structural():
    first = col_row("FLOOR_1", 540, 520, 20, 30)                  # on the divider at x = 545 between stalls 4 and 5
    rows = [first] + [col_row("FLOOR_1", 900 + 60 * i, 900, 12, 24) for i in range(3)]
    pg = stall_page([body(540 + 4 * PPI, 520 + 3 * PPI, 12, 24)] + [body(900 + 60 * i, 900, 12, 24) for i in range(3)])
    out = run(rows, pg)
    pk = [i for i in out["items"] if i["element"] == "parking"]
    assert len(pk) == 1 and not [i for i in out["items"] if i["element"] == "column_group"]
    sp = {q["number"]: q for q in pk[0]["spaces"]}
    assert set(sp) == {"4", "5"}
    for q in sp.values():
        assert q["width_in"] == pytest.approx(102.0, abs=2.0)
        assert q["arch_clear_in"] > q["struct_clear_in"] and q["loss_in"] > 2.0
    # a 12 in column against a 20 in one on the line: 4 in more into each side it touches
    assert sum(q["loss_in"] for q in sp.values()) == pytest.approx(8.0, abs=1.5)
    assert "1st floor parking: spaces 4 and 5 lose" in pk[0]["sentence"] and "because the structural columns are bigger" in pk[0]["sentence"]
    assert any("clear width between columns" in line and "structural" in line for line in pk[0]["detail"])


def test_stall_lines_of_different_lengths_in_one_run_still_make_cells():
    first = col_row("FLOOR_1", 540, 520, 20, 30)
    d, w = legend()
    lines = [shape(430 + i * 115, 300, 434 + i * 115, 544 - (60 if i == 2 else 0), (251, 251, 115)) for i in range(7)]
    words = w + [("4", 442.0, 524.0, 448.0, 536.0, "ltr"), ("5", 557.0, 524.0, 563.0, 536.0, "ltr")]
    from lib import plan_structure_vs_arch as VV
    pg = Page(d + lines, words)
    cells = VV.read_arch(pg, PPI)["stall_cells"]
    assert len(cells) == 6


def test_a_door_in_the_architects_gap_is_named_from_its_size_label():
    """The structural wall runs unbroken through a 36 x 84 door the architect draws, tag F2."""
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    d, words = legend()
    pieces = [body(200, 300, 12, 40), body(200, 300 + 76 * PPI, 12, 44)]
    mid = 200 + 6 * PPI
    words = words + [('36"', 214.0, 300 + 50 * PPI, 224.0, 300 + 56 * PPI, "ltr"), ("x", 226.0, 300 + 50 * PPI, 232.0, 300 + 56 * PPI, "ltr"),
                     ('84"', 234.0, 300 + 50 * PPI, 244.0, 300 + 56 * PPI, "ltr"), ("F2", 218.0, 300 + 60 * PPI, 230.0, 300 + 66 * PPI, "ltr")]
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + pieces, words)
    out = run(four() + [w], pg)
    it = [i for i in out["items"] if i["element"] == "shear_wall_core"][0]
    assert it["stretches"][0]["door_labels"] == [{"tag": "F2", "size_in": [36, 84]}]
    assert "36 x 84 door (F2)" in it["sentence"] and "ask the engineer and the architect" in it["sentence"]
    assert "must approve" not in it["sentence"]
    # ... and it goes to the line on walls that the architect does not have, where it lies: the wall is there, with this door in it
    from lib import plan_clash_concrete as X, plan_clash_parts as CP
    views = X.plan_difference_views(out, "t")
    (o,) = CP.told_openings(views)
    assert o["told"] and o["page_id"] == str(w["a_sheet"]["page_id"]) and not any("openings_at" in v for v in views)
    g = {"name": "a wall", "by_in": None, "drawn": w["polygon_a"], "plan": [], "bare_in": 36, "whole": False, "bare_at": [[40 / 120, 76 / 120]]}
    q = g["drawn"]
    if abs(q[1][0] - q[0][0]) > abs(q[1][1] - q[0][1]):                            # its first side runs along the wall
        g["drawn"] = q[1:] + q[:1]
    r = {"registration": {"usable": True, "walls_apart": [g]}, "a_sheet": w["a_sheet"], "s_sheet": w["s_sheet"], "track": "t"}
    assert len(CP.walls_apart([r])) == 1 and CP.walls_apart(CP.with_openings([r], {o["page_id"]: [o]})) == []


def test_columns_that_differ_alike_are_one_item_not_one_each():
    rows = [col_row("FLOOR_1", 400 + 80 * i, 600, 16, 24) for i in range(4)]
    d, w = legend()
    pg = Page(d + [body(400 + 80 * i, 600, 12, 24) for i in range(4)], w)
    out = run(rows, pg)
    assert len(out["items"]) == 1 and out["items"][0]["element"] == "column_group" and len(out["items"][0]["members"]) == 4


def test_a_thinner_wall_and_short_ends_are_not_a_stretch_of_absent_concrete():
    """The structural wall 12 in thick and 120 long; the architect's is 10 thick and 111 long (4.5 in short at each end):
    slivers of a wall's width are registration and line work, not a missing stretch."""
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    d, words = legend()
    arch = body(200 + 4.5 * PPI, 300 + 1.0 * PPI, 10.5, 111)
    arch = shape(200 + 1.0 * PPI, 300 + 4.5 * PPI, 200 + 11.0 * PPI, 300 + 115.5 * PPI, CONC)
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + [arch], words)
    assert [i for i in run(four() + [w], pg)["items"] if i["element"] == "shear_wall_core"] == []


def test_with_no_printed_name_near_the_item_says_it_is_marked_on_the_picture():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    it = run(four(first=first), page_for(body(400, 600, 12, 24)))["items"][0]
    assert it["place"] == "marked on the picture" and "marked on the picture" in it["sentence"]
    assert "position" not in it["sentence"] and " pt" not in it["sentence"]


def _door_core_page():
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    d, words = legend()
    pieces = [body(200, 300, 12, 40), body(200, 300 + 76 * PPI, 12, 44)]
    words = words + [('36"', 214.0, 300 + 50 * PPI, 224.0, 300 + 56 * PPI, "ltr"), ("x", 226.0, 300 + 50 * PPI, 232.0, 300 + 56 * PPI, "ltr"),
                     ('84"', 234.0, 300 + 50 * PPI, 244.0, 300 + 56 * PPI, "ltr"), ("F2", 218.0, 300 + 60 * PPI, 230.0, 300 + 66 * PPI, "ltr")]
    return four() + [w], Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + pieces, words)


def test_with_the_engineers_note_the_sentence_says_who_must_approve_and_quotes_the_sheet_and_note():
    rows, pg = _door_core_page()
    note = {"sheet": "S-401", "note": "3", "text": "NO OPENING BEYOND WHAT IS SHOWN WITHOUT THE ENGINEER'S APPROVAL"}
    out = V.check({"rows": rows, "summary": {"pairs": [{"level": "FLOOR_1", "registration": {"rms_in": 0.4, "max_in": 1.0}}]}},
                  lambda ref: pg, notes=[note])
    it = [i for i in out["items"] if i["element"] == "shear_wall_core"][0]
    assert "The engineer must approve these openings before the walls are poured (S-401 note 3)." in it["sentence"]
    assert any("S-401 note 3: NO OPENING" in d_ for d_ in it["detail"])


def test_a_door_through_a_solid_wall_comes_before_every_other_item():
    rows, pg = _door_core_page()
    rows[0] = col_row("FLOOR_1", 400, 600, 20, 30)
    out = run(rows, pg)
    assert out["items"][0]["element"] == "shear_wall_core"


def test_notes_are_found_by_their_printed_words_and_stroke_lettering_finds_none():
    words = [("3.", 100.0, 100.0, 110.0, 110.0, "ltr"), ("NO", 120.0, 100.0, 135.0, 110.0, "ltr"), ("OPENING", 140.0, 100.0, 190.0, 110.0, "ltr"),
             ("WITHOUT", 195.0, 100.0, 250.0, 110.0, "ltr"), ("ENGINEER'S", 255.0, 100.0, 320.0, 110.0, "ltr"),
             ("APPROVAL", 325.0, 100.0, 380.0, 110.0, "ltr")]
    got = V.find_opening_notes([{"sheet_number": "S-401"}], lambda ref: Page([], words))
    assert got and got[0]["sheet"] == "S-401" and got[0]["note"] == "3"
    assert V.find_opening_notes([{"sheet_number": "S-401"}], lambda ref: Page([], [])) == []


def test_a_core_is_named_only_when_its_walls_are_the_limbs_of_one_drawn_section():
    secs = [{"limbs": [(288.0, 12.0), (91.2, 12.0), (79.2, 12.0)], "marks": ["SW-2B", "SW-3A", "SW-3B"]},
            {"limbs": [(164.4, 10.0)], "marks": ["SW-1A"]}]
    def wr(l, t):
        return {"polygon_a": [[0, 0], [l * PPI, 0], [l * PPI, t * PPI], [0, t * PPI]]}
    got = V.core_marks([wr(288, 12), wr(91, 12), wr(90, 12)], secs, PPI)
    assert got and got["marks"] == ["SW-2B", "SW-3A", "SW-3B"]
    assert V.core_marks([wr(288, 12), wr(60, 12), wr(90, 12)], secs, PPI) is None


def test_every_item_carries_a_picture_the_clash_lane_can_draw():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    it = run(four(first=first), page_for(body(400, 600, 12, 24)))["items"][0]
    pic = it["picture"]
    assert pic["a_sheet"]["page_id"] == "A14" and len(pic["box"]) == 4 and pic["polygons"]["structural_a"]
    x0, y0, x1, y1 = pic["box"]
    assert x0 < 400 < x1 and y0 < 600 < y1


def test_notes_stored_at_indexing_are_a_second_source_marked_as_read_from_the_picture():
    rows = [{"sheet_number": "S-401.00", "notes": "1. ADDITIONAL BAR AT EACH SIDE OF OPENING.\n3. NO OPENING BEYOND WHAT IS SHOWN SHALL BE PLACED WITHOUT ENGINEER'S APPROVAL - SUBMIT SHOP DRAWING FOR ALL OPENINGS"},
            {"sheet_number": "S-402.00", "notes": "1.. SEE FLOOR PLANS.\n2.. VERIFY OPENINGS IN SHEAR WALLS WITH ARCHITECTURAL & APPROVED ELEVATOR SHOP DRAWINGS."}]
    got = V.find_opening_notes([], lambda r: None, rows)
    assert {(n["sheet"], n["note"]) for n in got} >= {("S-401.00", "3"), ("S-402.00", "2")}
    assert all(n["source"] == "read from the picture of the sheet" for n in got)
    ap = V.approval_note(got)
    assert ap["sheet"] == "S-401.00" and ap["note"] == "3"
    assert V.approval_note([{"sheet": "S-402.00", "note": "2", "text": "VERIFY OPENINGS WITH APPROVED SHOP DRAWINGS"}]) is None
    assert V.approval_note([{"sheet": "S-401.00", "note": "", "text": "OPENING ENGINEER APPROVAL"}]) is None


def test_the_column_difference_is_said_as_what_a_person_sees():
    first = col_row("FLOOR_1", 400, 600, 20, 30)
    it = run(four(first=first), page_for(body(400, 600, 12, 24)))["items"][0]
    assert "draws it 8 inches thinner and 6 inches shorter" in it["sentence"]


def test_a_difference_under_4_inches_away_from_doors_and_parking_is_behind_the_detail_not_first_level():
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    out = run(four(first=first), page_for(body(400, 600, 10, 26)))
    assert out["items"] == [] and len(out["minor"]) == 1
    assert any("Behind the detail" in l for l in out["summary"])


def test_a_long_concrete_body_on_a_stall_line_is_a_wall_or_slab_edge_not_a_column_in_the_clear_width():
    first = col_row("FLOOR_1", 540, 520, 20, 30)
    pg = stall_page([body(545 - 35 * PPI, 520, 70, 10)])
    out = run([first] + [col_row("FLOOR_1", 900 + 60 * i, 900, 12, 24) for i in range(3)], pg)
    pk = [i for i in out["items"] if i["element"] == "parking"]
    assert pk and pk[0]["spaces"] and all(q["arch_clear_in"] > 95 for q in pk[0]["spaces"])


def test_a_column_on_a_stall_line_that_also_blocks_an_exit_door_is_never_downgraded_to_a_parking_item(monkeypatch):
    """A column that overlaps an exit door AND a stall line keeps its door rank and its door evidence: it is not replaced by the parking
    item (always rank 4, no hits)."""
    orig = V.hits_of

    def with_door(c, arch, ppi):
        return list(orig(c, arch, ppi)) + [{"what": "exit door", "label": "FE2", "width_in": 36.0, "clear_opening_overlap_in": 5.0, "polygon": None}]
    monkeypatch.setattr(V, "hits_of", with_door)
    first = col_row("FLOOR_1", 540, 520, 20, 30)
    rows = [first] + [col_row("FLOOR_1", 900 + 60 * i, 900, 12, 24) for i in range(3)]
    pg = stall_page([body(540 + 4 * PPI, 520 + 3 * PPI, 12, 24)] + [body(900 + 60 * i, 900, 12, 24) for i in range(3)])
    out = run(rows, pg)
    doors = [i for i in out["items"] if i["element"] == "column" and any(h["what"] == "exit door" for h in i["hits"])]
    assert len(doors) == 1 and doors[0]["rank"] == 1
    assert min(i["rank"] for i in out["items"]) <= 1


def test_a_small_difference_on_a_stall_line_is_not_dropped_behind_the_detail(monkeypatch):
    """The 'behind the detail' rule says away from doors, openings AND parking; a column whose only hit is a stall line is parking too."""
    monkeypatch.setattr(V, "hits_of", lambda c, a, p: [{"what": "parking stall line", "label": None, "polygon": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]}])
    first = col_row("FLOOR_1", 400, 600, 12, 24)
    out = run(four(first=first), page_for(body(400, 600, 10, 26)))
    assert out["minor"] == []


def _two_sheets():
    """Parking on A-101 (1st floor, page A14) and on A-102 (2nd floor, page A15): one column on a stall divider on each."""
    r1 = [col_row("FLOOR_1", 540, 520, 20, 30)] + [col_row("FLOOR_1", 900 + 60 * i, 900, 12, 24) for i in range(3)]
    r2 = [col_row("FLOOR_2", 770, 520, 20, 30, sheet="A-102")] + [col_row("FLOOR_2", 900 + 60 * i, 900, 12, 24, sheet="A-102") for i in range(3)]
    for r in r2:
        r["a_sheet"] = dict(r["a_sheet"], page_id="A15", page_number=15)
    pg = stall_page([body(540 + 4 * PPI, 520 + 3 * PPI, 12, 24), body(770 + 4 * PPI, 520 + 3 * PPI, 12, 24)] + [body(900 + 60 * i, 900, 12, 24) for i in range(3)])
    summary = {"pairs": [{"level": lv, "registration": {"rms_in": 0.4, "max_in": 1.0}} for lv in ("FLOOR_1", "FLOOR_2")]}
    return {"rows": r1 + r2, "summary": summary}, pg


def test_parking_on_two_sheets_gives_each_item_only_its_own_sheets_columns(monkeypatch):
    seen = []
    orig = V._parking_item

    def spy(pk, cols):
        seen.append((pk["a_sheet"]["page_id"], sorted({c["pictures"][0]["a_sheet"]["page_id"] for c in cols}),
                     sorted({f for c in cols for f in c["floors"]}), sorted(pk["floors"])))
        return orig(pk, cols)
    monkeypatch.setattr(V, "_parking_item", spy)
    rows, pg = _two_sheets()
    out = V.check(rows, lambda ref: pg)
    pks = [i for i in out["items"] if i["element"] == "parking"]
    assert len(pks) == 2
    assert sorted(seen) == [("A14", ["A14"], ["FLOOR_1"], ["FLOOR_1"]), ("A15", ["A15"], ["FLOOR_2"], ["FLOOR_2"])]


def test_a_stall_line_column_on_a_floor_with_no_parking_entry_keeps_its_own_item():
    rows, pg = _two_sheets()
    # the 2nd floor's page has no stalls at all: its column on a "line" cannot be told from a plain bigger column
    plain = Page([d for d in pg.drawings if d["colour"] != (251, 251, 115)], pg.directed_word_boxes)
    out = V.check(rows, lambda ref: pg if ref["page_id"] == "A14" else plain)
    assert [i["floors"] for i in out["items"] if i["element"] == "parking"] == [["FLOOR_1"]]
    assert not [i for i in out["items"] if i["element"] == "parking" and "FLOOR_2" in i["floors"]]


def test_a_steel_stud_wall_is_never_compared_to_the_architects_concrete_when_the_track_also_has_concrete():
    """A track with concrete framing on some sheets and cold-formed steel on others: the CFS shear wall is not a concrete core."""
    rows = four()
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    w["attrs"] = dict(w["attrs"], material="cfs")
    d, words = legend()
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)], words)       # architect draws NO concrete where the steel wall is
    out = run(rows + [w], pg)
    assert [i for i in out["items"] if i["element"] == "shear_wall_core"] == []
    assert out["members"] == [m for m in out["members"] if m["element"] == "column"]
    assert any("not cast-in-place concrete" in n.get("why", "") and n.get("count") == 1 for n in out["not_checked"])


def _bigger_on_two_sheets():
    """Two columns drawn bigger on A-101 (1st floor, page A14) and two on A-102 (2nd floor, page A15), all in different places."""
    spots = [(400, 600), (500, 700)]
    r1 = [col_row("FLOOR_1", x, y, 20, 30) for x, y in spots] + [col_row("FLOOR_1", 900 + 60 * i, 900, 12, 24) for i in range(3)]
    r2 = [col_row("FLOOR_2", x + 300, y, 20, 30, sheet="A-102") for x, y in spots] + \
         [col_row("FLOOR_2", 900 + 60 * i, 900, 12, 24, sheet="A-102") for i in range(3)]
    for r in r2:
        r["a_sheet"] = dict(r["a_sheet"], page_id="A15", page_number=15)
    d, w = legend()
    pg = Page(d + [body(x, y, 12, 24) for x, y in spots] + [body(x + 300, y, 12, 24) for x, y in spots] +
              [body(900 + 60 * i, 900, 12, 24) for i in range(3)], w)
    summary = {"pairs": [{"level": lv, "registration": {"rms_in": 0.4, "max_in": 1.0}} for lv in ("FLOOR_1", "FLOOR_2")]}
    return {"rows": r1 + r2, "summary": summary}, pg


def test_a_column_group_never_spans_two_architectural_pages():
    rows, pg = _bigger_on_two_sheets()
    out = V.check(rows, lambda ref: pg)
    groups = [i for i in out["items"] if i["element"] == "column_group"]
    assert len(groups) == 2
    for g in groups:
        assert {m["picture"]["a_sheet"]["page_id"] for m in g["members"]} == {g["picture"]["a_sheet"]["page_id"]}
    assert sorted(g["picture"]["a_sheet"]["page_id"] for g in groups) == ["A14", "A15"]
    assert sorted(tuple(g["floors"]) for g in groups) == [("FLOOR_1",), ("FLOOR_2",)]


def test_two_sheets_on_one_page_at_different_scales_are_read_at_their_own_scale(monkeypatch):
    rows = four() + [col_row("FLOOR_2", 400 + 60 * i, 600, 12, 24, sheet="A-102") for i in range(4)]
    scale = {"A-101": 1.0, "A-102": 2.0}
    monkeypatch.setattr(V, "member_ppi", lambda rs: scale[rs[0]["a_sheet"]["sheet_number"]])
    seen = []
    monkeypatch.setattr(V, "read_arch", lambda pg, ppi: seen.append(ppi) or {"refused": "test"})
    d, w = legend()
    V.check({"rows": rows, "summary": {"pairs": []}}, lambda ref: Page(d, w))
    assert sorted(seen) == [1.0, 2.0]


def _joined_page():
    """The architect draws the column joined into an L-shaped wall strip that covers all of it but its last 3.5 in: no body of its own."""
    d, w = legend()
    x0, y0 = 400.0, 600.0
    pts = [(x0, y0 - 30 * PPI), (x0 + 60 * PPI, y0 - 30 * PPI), (x0 + 60 * PPI, y0 - 18 * PPI), (x0 + 12 * PPI, y0 - 18 * PPI),
           (x0 + 12 * PPI, y0 + 20.5 * PPI), (x0, y0 + 20.5 * PPI)]
    return Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(1, 4)] + [poly_shape(pts, CONC)], w)


def test_a_column_that_reaches_past_the_end_of_the_architects_wall_is_a_difference_with_its_distance():
    """The architect's column cannot be told from the wall it is drawn in, so no size is claimed; what stands out of his concrete is measured."""
    out = run(four(), _joined_page())
    it = [i for i in out["items"] if i["element"] == "column"]
    assert len(it) == 1 and out["minor"] == [] and it[0]["differences"] == ["one_face"] and it[0]["arch_in"] is None
    assert it[0]["one_face"]["in"] == pytest.approx(3.5, abs=0.6) and "stands about 3.5 inches outside the concrete" in it[0]["sentence"] and "down on the drawing" in it[0]["sentence"]
    assert not any("not compared" in s_ for s_ in out["summary"])


def test_a_column_out_of_the_architects_wall_that_reaches_a_door_makes_no_size_claim(monkeypatch):
    monkeypatch.setattr(V, "hits_of", lambda c, a, p: [{"what": "door", "label": "D1", "width_in": 36.0, "clear_opening_overlap_in": 5.0,
                                                       "frame_overlap_sqin": 1.0, "swing_overlap_sqin": 1.0, "polygon": None}])
    out = run(four(), _joined_page())
    it = [i for i in out["items"] if i["element"] == "column"]
    assert len(it) == 1 and "by door D1" in it[0]["sentence"] and "outside the concrete" in it[0]["sentence"]
    assert "larger" not in it[0]["differences"]


# ── a sheet with no wall legend of its own ───────────────────────────────────────────────────────────────────

def on(row, page_id, sheet, level):
    r = dict(row, level=level)
    r["a_sheet"] = dict(row["a_sheet"], page_id=page_id, sheet_number=sheet)
    return r


def run_pages(rows, pages):
    summary = {"pairs": [{"level": lv, "registration": {"rms_in": 0.4, "max_in": 1.0}} for lv in sorted({x["level"] for x in rows})]}
    return V.check({"rows": rows, "summary": summary}, lambda ref: pages[ref["page_id"]])


def roof_set(gaps=((40.0, 36.0),), roof_paint=CONC, first_words=None, extra=(), length=160.0, first_paint=CONC, words=()):
    """Floor 1 with a legend, and a roof plan with none: four columns and one 12 in wall, open at `gaps` (start, width) in inches."""
    wall = wall_row("FLOOR_1", 200, 300, length, 12)
    rows = [on(r, "A1", "A-101", "FLOOR_1") for r in four() + [wall]] + [on(r, "A6", "A-106", "ROOF") for r in four() + [wall]]
    d, w = legend(concrete_fill=first_paint)
    cols = lambda fill: [body(400 + 60 * i, 600, 12, 24, fill) for i in range(4)]
    pieces, at = [], 0.0
    for g, gw in sorted(gaps):
        pieces.append(body(200 + at * PPI, 300, g - at, 12, roof_paint))
        at = g + gw
    pieces.append(body(200 + at * PPI, 300, length - at, 12, roof_paint))
    first = Page(d + cols(first_paint) + [body(200, 300, length, 12, first_paint)], w)
    return rows, {"A1": first, "A6": Page(cols(roof_paint) + pieces + list(extra), list(words))}


def size_label(x, y, w_in, h_in, tag):
    return [(f'{w_in}"', x - 15, y - 4, x - 6, y + 4, "ltr"), ("x", x - 2, y - 4, x + 2, y + 4, "ltr"), (f'{h_in}"', x + 6, y - 4, x + 15, y + 4, "ltr"),
            (tag, x - 6, y - 13, x + 6, y - 5, "ltr")]


def cores(out):
    return [i for i in out["items"] if i["element"] == "shear_wall_core"]


def test_the_paint_another_plan_proves_is_used_on_a_plan_with_no_legend():
    rows, pages = roof_set()
    out = run_pages(rows, pages)
    assert len(cores(out)) == 1 and "ROOF" in cores(out)[0]["floors"] and "FLOOR_1" not in cores(out)[0]["floors"]
    assert cores(out)[0]["stretches"][0]["long_in"] == pytest.approx(36.0, abs=1.5)
    assert out["not_checked"] == [] and "A-106" in out["paint_lent"][0]["why"]


def test_a_lent_paint_that_does_not_cover_the_structural_walls_is_not_used():
    rows, pages = roof_set(roof_paint=(200, 180, 180))
    out = run_pages(rows, pages)
    assert cores(out) == [] and [n["sheet"] for n in out["not_checked"]] == ["A-106"] and not out.get("paint_lent")


def test_two_legends_that_disagree_lend_nothing():
    rows, pages = roof_set()
    other = (180, 180, 180)
    rows += [on(r, "A2", "A-102", "FLOOR_2") for r in four()]
    d, w = legend(concrete_fill=other, other_fill=CONC)
    pages["A2"] = Page(d + [body(400 + 60 * i, 600, 12, 24, other) for i in range(4)], w)
    out = run_pages(rows, pages)
    assert [n["sheet"] for n in out["not_checked"]] == ["A-106"]


def test_a_printed_size_goes_to_the_gap_it_fits():
    """A 36 in door and a 20 in window side by side in one wall, both sizes printed near both gaps."""
    y = 300 - 12
    words = size_label(200 + 58 * PPI, y, 36, 84, "FE2") + size_label(200 + 100 * PPI, y, 20, 60, "W0")
    rows, pages = roof_set(gaps=((40.0, 36.0), (90.0, 20.0)), words=words)
    it = cores(run_pages(rows, pages))[0]
    doors = [(round(s["long_in"]), [d["tag"] for d in s["door_labels"]], [d["tag"] for d in s["window_labels"]]) for s in it["stretches"]]
    assert sorted(doors) == [(20, [], ["W0"]), (36, ["FE2"], [])]
    assert "a 36 x 84 door (FE2) and a window (W0)" in it["sentence"]


def two_floors(tags=("F2", "FE2"), rooms=(None, None)):
    """One wall with a gap at the same place on two plans, each with its own door tag, and a room name printed at it (or none)."""
    y = 300 - 12
    words = [size_label(200 + 58 * PPI, y, 36, 84, t) for t in tags]
    rows, pages = roof_set(words=words[1])
    first = pages["A1"]
    first.drawings[:] = [d for d in first.drawings if not (d["rect"][1] == 300 and d["rect"][2] - d["rect"][0] > 150 * PPI)] + \
        [body(200, 300, 40, 12, CONC), body(200 + 76 * PPI, 300, 84, 12, CONC)]
    first.directed_word_boxes += words[0]
    for pg, room in zip((first, pages["A6"]), rooms):
        if room:
            pg.directed_word_boxes += [(room[0], 275, 330, 305, 338, "ltr"), (room[1] + "SF", 280, 341, 300, 349, "ltr")]
    return cores(run_pages(rows, pages))


def test_a_wall_that_differs_on_two_plans_never_takes_the_door_of_one_plan_as_its_place_on_the_other():
    it, = two_floors()
    assert it["floors"] == ["FLOOR_1", "ROOF"]
    assert "FE2" not in it["place"] or it["place"].endswith("on the roof")
    assert it["by_floor"] == "1st floor: 1 door F2 (A-101); roof: 1 door FE2 (A-106)" and it["sheets_all"] == ["A-101", "A-106"]
    from lib import plan_clash_concrete as X
    v, = X.plan_difference_views({"applicable": True, "items": [it]}, "t")
    assert it["by_floor"] in v["story"][0] and v["sheets"] == ["A-101", "A-106"] and "ROOF" not in v["title"] + v["place"] + v["floors_text"]


def test_a_room_name_both_plans_print_there_is_the_place():
    it, = two_floors(rooms=(("STAIRS", "67"), ("STAIRS", "53")))
    assert it["place"] == "by STAIRS"


def test_with_no_legend_in_the_set_a_door_that_stands_in_a_concrete_wall_is_still_found(monkeypatch):
    rows, pages = roof_set()
    rows = [r for r in rows if r["level"] == "ROOF"]
    from lib import plan_doors as PD
    door = {"kind": "door", "axis": "h", "c": 300 + 6 * PPI, "t": 12 * PPI, "a0": 200 + 40 * PPI, "a1": 200 + 76 * PPI, "frame_deg": 0.0, "hinge": "a0",
            "swing_side": -1, "width_in": 36.0, "leaf_in": 36.0, "arc": True}
    beside = dict(door, c=300 + 60 * PPI)                                 # the same door in a partition five feet off
    seen = {}

    def found(drawings, rects, ppi, labels=(), skewed=None):
        seen["rects"] = rects
        return {"doors": seen["doors"], "openings": [], "windows": []}
    monkeypatch.setattr(PD, "find_doors", found)
    seen["doors"] = [door]
    out = run_pages(rows, {"A6": pages["A6"]})
    assert len(cores(out)) == 1 and cores(out)[0]["hits"][0]["what"] == "door" and "draws a door" in cores(out)[0]["sentence"]
    assert "only the doors the app could read" in out["not_checked"][0]["why"] and seen["rects"]
    for none in ([beside], [dict(door, arc=False)], [dict(door, a1=200 + 170 * PPI, a0=200 + 134 * PPI)], []):
        seen["doors"] = none
        assert cores(run_pages(rows, {"A6": pages["A6"]})) == []


@pytest.mark.parametrize("seed", range(40))
def test_random_walls_on_a_plan_with_no_legend_find_every_gap_and_no_other(seed):
    import random
    rnd = random.Random(seed)
    gaps, at = [], 0.0
    for _ in range(rnd.randint(0, 4)):
        g, w = at + rnd.uniform(18, 60), rnd.choice([20.0, 24.0, 32.0, 36.0, 40.0, 72.0])
        gaps.append((g, w))
        at = g + w
    rows, pages = roof_set(gaps=gaps, length=at + rnd.uniform(18, 60))
    got = sorted(round(s["long_in"]) for c in cores(run_pages(rows, pages)) for s in c["stretches"] if s["side"] == "structural_only")
    assert len(got) == len(gaps) and all(abs(a - b) <= 2 for a, b in zip(got, sorted(w for _g, w in gaps)))


def test_a_set_whose_concrete_was_not_read_is_not_called_a_steel_building():
    rows = [dict(r, polygon_a=None, placement="refused", attrs={}) for r in four()]
    why = run_pages(rows, {})["not_checked"][0]["why"]
    assert "was read" in why and "is not cast-in-place" not in why
