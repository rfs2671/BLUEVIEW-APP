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
    assert out["items"] == [] and out["not_checked"] and "legend" in out["not_checked"][0]["why"]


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
    assert "shifted 12 in" in it["sentence"]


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


def test_concrete_the_architect_draws_with_no_structural_member_is_reported():
    out = run(four(), page_for(body(900, 300, 12, 24)))
    rev = [i for i in out["items"] if i["differences"] == ["architect_only"]]
    assert len(rev) == 1 and rev[0]["arch_in"] == [12, 24]
    assert "no column or shear wall" in rev[0]["sentence"]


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
    it = [i for i in out["items"] if i["element"] == "shear_wall"]
    assert it and "gap" in it[0]["differences"] and it[0]["gaps_in"][0] == pytest.approx(36.0, abs=1.5)


def test_a_wall_the_architect_draws_whole_is_same():
    w = wall_row("FLOOR_1", 200, 300, 12, 120)
    d, words = legend()
    pg = Page(d + [body(400 + 60 * i, 600, 12, 24) for i in range(4)] + [body(200, 300, 12, 120)], words)
    assert [i for i in run(four() + [w], pg)["items"] if i["element"] == "shear_wall"] == []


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
    assert "floors 2 to 3" in its[0]["sentence"]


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
