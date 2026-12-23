"""Doors are counted from what the plan draws (a leaf with its swing, or two facing leaves), a tag is read by the
outline its family is drawn in, and one double door tagged over each leaf is one door. Every plan here is generated:
the generator knows the doors it drew, and the reader is compared with that."""
import importlib
import math
import random

import pytest

fitz = pytest.importorskip("fitz")


class _Late:
    """The modules under test, imported when first used, so this file runs (and fails) on a tree without them."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attr):
        return getattr(importlib.import_module(self.name), attr)


dl = _Late("lib.plan_door_leaves")
pmo = _Late("lib.plan_mark_outlines")
ppt = _Late("lib.plan_plan_tags")
popen = _Late("lib.plan_openings")

PPI = 1.5                       # 1/4" = 1'-0"


def _turn(p, c, deg):
    a = math.radians(deg)
    x, y = p[0] - c[0], p[1] - c[1]
    return fitz.Point(c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a))


class Plan:
    def __init__(self, layer="DOORS"):
        self.doc = fitz.open()
        self.page = self.doc.new_page(width=2000, height=1400)
        self.oc = self.doc.add_ocg(layer) if layer else 0
        self.page.insert_text((1500, 1350), 'SCALE: 1/4" = 1\'-0"', fontsize=9)

    def line(self, p, q, door=True):
        self.page.draw_line(p, q, color=(0, 0, 0), width=0.6, oc=self.oc if door else 0)

    def leaf(self, hinge, tip, thick=1.9):
        ux, uy = tip[0] - hinge[0], tip[1] - hinge[1]
        n = math.hypot(ux, uy)
        ox, oy = -uy / n * thick, ux / n * thick
        c = [fitz.Point(*hinge), fitz.Point(*tip), fitz.Point(tip[0] + ox, tip[1] + oy),
             fitz.Point(hinge[0] + ox, hinge[1] + oy)]
        for i in range(4):
            self.line(c[i], c[(i + 1) % 4])

    def swing(self, hinge, radius, start_deg, way=1):
        pts = [fitz.Point(hinge[0] + radius * math.cos(math.radians(start_deg + way * k * 5)),
                          hinge[1] + radius * math.sin(math.radians(start_deg + way * k * 5))) for k in range(19)]
        for p, q in zip(pts, pts[1:]):
            self.line(p, q)

    def walls(self, at, deg, gap):
        """A wall's two ends, `gap` points apart from `at` in the direction `deg`, running on away from the doorway."""
        a = math.radians(deg)
        u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        for start, away in ((0.0, -1), (gap, 1)):
            end = [(at[0] + u[0] * start + v[0] * s, at[1] + u[1] * start + v[1] * s) for s in (-3.0, 3.0)]
            far = [(p[0] + away * u[0] * 20, p[1] + away * u[1] * 20) for p in end]
            for p, q in ((end[0], end[1]), (end[0], far[0]), (end[1], far[1])):
                self.page.draw_line(p, q, color=(0, 0, 0), width=1.4)

    def text(self, at, words):
        self.page.insert_text((at[0] - 4 * len(words) / 2, at[1] + 3), words, fontsize=8)

    def door(self, at, width, turn=0, text=None, swing=True, drawn=None):
        """One leaf hinged at `at`, drawn 2" short of its width, its swing, and its width printed beside it."""
        length = ((drawn or width) - 2) * PPI
        tip = _turn((at[0] + length, at[1]), at, turn)
        self.leaf(at, (tip.x, tip.y))
        if swing:
            self.swing(at, width * PPI, turn, 1)
        if not self.oc:                                 # off a door layer a door is known by the wall it stands in
            self.walls(at, turn + 90, width * PPI)
        label = f'{width}"' if text is None else text
        if label:
            mid = _turn((at[0] + length / 2, at[1] + 10), at, turn)
            self.text((mid.x, mid.y), label)

    def pair(self, at, width):
        """A true pair: two leaves open square to the wall, hung at opposite jambs, each shutting toward the other."""
        far = (at[0] + 2 * width * PPI, at[1])
        length = (width - 2) * PPI
        for hinge, thick, closed, way in ((at, 1.9, 0, 1), (far, -1.9, 180, -1)):
            self.leaf(hinge, (hinge[0], hinge[1] + length), -thick)
            self.swing(hinge, width * PPI, closed, way)
        self.walls(at, 0, 2 * width * PPI)

    def bifold(self, at, width, turn=0, text=None):
        """Two leaves of `width` hinged the two widths apart, turned toward each other (no swing)."""
        length = (width - 0.5) * PPI
        far = (at[0] + 2 * width * PPI, at[1])
        for hinge, deg in ((at, 45), (far, 135)):
            h = _turn(hinge, at, turn)
            t = _turn(_turn((hinge[0] + length, hinge[1]), hinge, deg), at, turn)
            self.leaf((h.x, h.y), (t.x, t.y), 1.9 if deg == 45 else -1.9)
        if not self.oc:
            self.walls(at, turn, 2 * width * PPI)
        label = f'(2){width}"' if text is None else text
        if label:
            mid = _turn((at[0] + width * PPI, at[1] + 8), at, turn)
            self.text((mid.x, mid.y), label)

    def oval(self, at, mark, crossed=False, w=29.0, h=12.5):
        r = h / 2
        x0, x1, y = at[0] - w / 2 + r, at[0] + w / 2 - r, at[1]
        sh = self.page.new_shape()
        k = 0.5523 * r
        sh.draw_line((x0, y - r), (x1, y - r))
        sh.draw_bezier((x1, y - r), (x1 + k, y - r), (x1 + r, y - k), (x1 + r, y))
        sh.draw_bezier((x1 + r, y), (x1 + r, y + k), (x1 + k, y + r), (x1, y + r))
        sh.draw_line((x1, y + r), (x0, y + r))
        sh.draw_bezier((x0, y + r), (x0 - k, y + r), (x0 - r, y + k), (x0 - r, y))
        sh.draw_bezier((x0 - r, y), (x0 - r, y - k), (x0 - k, y - r), (x0, y - r))
        sh.finish(color=(0, 0, 0), width=0.6, closePath=False)
        sh.commit()
        size = 9
        self.page.insert_text((at[0] - fitz.get_text_length(mark, fontsize=size) / 2, at[1] + 3), mark, fontsize=size)
        if crossed:
            self.line((at[0] + 4, at[1] - 30), (at[0] + 4, at[1] + 30), door=False)

    def read(self, tmp_path):
        from lib.plan_page import PlanPage
        path = str(tmp_path / f"p{random.randrange(10**9)}.pdf")
        self.doc.save(path)
        return PlanPage(path, 1)


def _found(page):
    from lib import plan_tag_symbols as pts
    boxes = pts.word_frame(page)[0]
    assert dl.sheet_scale(boxes) == pytest.approx(PPI)
    return dl.openings(page, boxes, PPI)


def _tally(found):
    out = {}
    for o in found:
        out[(o["n"], o["width_in"])] = out.get((o["n"], o["width_in"]), 0) + 1
    return out


@pytest.mark.parametrize("seed", range(40))
def test_the_reader_counts_the_doors_the_plan_draws(tmp_path, seed):
    rnd = random.Random(seed)
    plan = Plan("DOORS" if seed % 3 else "")            # a third of the plans name no door layer
    truth, cells = {}, [(200 + 220 * i, 150 + 220 * j) for i in range(8) for j in range(5)]
    rnd.shuffle(cells)
    for at in cells[:rnd.randint(1, 18)]:
        turn = rnd.choice((0, 90, 180, 270))
        kind = rnd.choice(("swing", "swing", "swing", "bifold"))
        if kind == "swing":
            w = rnd.choice((24, 28, 30, 32, 36, 42))
            plan.door(at, w, turn)
            truth[(1, w)] = truth.get((1, w), 0) + 1
        else:
            w = rnd.choice((15, 18, 24))
            plan.bifold(at, w, turn)
            truth[(2, w)] = truth.get((2, w), 0) + 1
    assert _tally(_found(plan.read(tmp_path))) == truth


def test_a_width_that_is_missing_or_disagrees_is_asked_not_filled_in(tmp_path):
    plan = Plan()
    plan.door((200, 200), 36, text="")
    plan.door((600, 200), 36, text='24"', drawn=36)
    plan.door((1000, 200), 30)
    found = _found(plan.read(tmp_path))
    assert [o["width_in"] for o in found] == [None, None, 30]
    assert "no width is printed" in found[0]["why"] and "drawn about" in found[1]["why"]


def test_two_parallel_panels_are_one_question_and_not_two_doors(tmp_path):
    plan = Plan()
    plan.leaf((200, 200), (254, 200))
    plan.leaf((226, 206), (280, 206))
    found = _found(plan.read(tmp_path))
    assert len(found) == 1 and found[0]["width_in"] is None and "sliding" in found[0]["why"]


def test_a_thin_rectangle_with_no_swing_off_a_door_layer_is_not_a_door(tmp_path):
    plan = Plan("")
    plan.leaf((200, 200), (254, 200))
    assert _found(plan.read(tmp_path)) == []


def test_a_tag_takes_one_door_and_the_rest_are_listed_and_asked(tmp_path):
    plan = Plan()
    plan.door((200, 300), 36)
    plan.door((600, 300), 36)
    plan.door((1000, 300), 24, text="")
    plan.oval((230, 260), "D-4")
    page = plan.read(tmp_path)
    found, why = ppt.drawn_doors(page, [], ["D-4"])
    assert why is None
    items = ppt.untagged_items(found)
    assert [(i["subject"], i["count"], i["counted"]) for i in items] == [('36" doors', 1, True),
                                                                        ("width not read", 1, False)]
    assert items[1]["detail"].startswith("1 door has no tag and is not in this count")
    assert items[1]["places"]


def test_doors_with_no_tag_become_lines_and_the_unsettled_ones_say_how_many(tmp_path):
    from lib import plan_takeoff_export as export
    from lib import plan_takeoff_plain as plain
    base = {"kind": "tags_counted_from_plans", "class": "untagged", "kind_of": "door", "sheet": "A-101",
            "track": "filed", "levels": ["2"], "floor": "SECOND FLOOR PLAN", "record_type": "set_health"}
    out = export.build([dict(base, subject='36" doors', count=3, counted=True, detail="x"),
                        dict(base, subject="width not read", count=4, counted=False,
                             detail="4 doors have no tag and are not in this count: no width is printed at this door (4)")])
    assert [(ln.item, ln.tag, ln.qty) for ln in out.lines] == [("Doors with no tag, by width", '36" doors', 3)]
    assert plain.short_reason(out.refused[0].trade, out.refused[0].reason) \
        == "4 doors have no tag and are not in this count: no width is printed at this door (4) (sheet A-101)"


@pytest.mark.parametrize("seed", range(12))
def test_a_mark_in_its_familys_outline_is_a_tag_whatever_crosses_it(tmp_path, seed):
    rnd = random.Random(seed)
    plan = Plan("")
    marks = [f"W-{n}" for n in range(1, 4)] + ["W-11", "W-12"]
    want = {}
    cells = [(150 + 170 * i, 150 + 130 * j) for i in range(10) for j in range(8)]
    rnd.shuffle(cells)
    proven = 0
    for k, at in enumerate(cells[:30]):
        mark = marks[k % len(marks)]
        crossed = k >= 10 and rnd.random() < 0.6        # the first ten are drawn clean
        plan.oval(at, mark, crossed=crossed)
        want[mark] = want.get(mark, 0) + 1
    page = plan.read(tmp_path)
    fams = {"WINDOW SCHEDULE": {"kind": "window", "tags": marks, "shapes": {}}}
    pmo.extend([page], fams)
    got = {}
    for s in popen.tag_symbols_of(page)["symbols"]:
        if s["text"] in marks:
            got[s["text"]] = got.get(s["text"], 0) + 1
    assert got == want


def test_a_mark_standing_in_no_outline_is_not_made_a_tag(tmp_path):
    plan = Plan("")
    for i in range(4):
        plan.oval((200 + 100 * i, 200), "W-1")
    plan.text((800, 800), "W-2")
    plan.line((790, 790), (830, 790), door=False)
    page = plan.read(tmp_path)
    fams = {"WINDOW SCHEDULE": {"kind": "window", "tags": ["W-1", "W-2"], "shapes": {}}}
    assert pmo.extend([page], fams).get("W-2") is None
    assert [s["text"] for s in popen.tag_symbols_of(page)["symbols"] if s["text"] == "W-2"] == []


@pytest.mark.parametrize("width,kept", [(72, 1), (36, 2), (None, 2), (60, 2)])
def test_one_double_door_tagged_over_each_leaf_is_one_door(tmp_path, width, kept):
    plan = Plan()
    left, right = (400, 400), (400 + 72 * PPI, 400)
    for hinge, way, start in ((left, 1, 0), (right, -1, 180)):
        tip = (hinge[0], hinge[1] + 34 * PPI)
        plan.leaf(hinge, tip, -1.9 if way > 0 else 1.9)
        plan.swing(hinge, 36 * PPI, start, way)
    page = plan.read(tmp_path)
    fams = {"DOOR SCHEDULE": {"kind": "door", "tags": ["D-11"], "widths": {"D-11": width} if width else {}}}
    recs = {"DOOR SCHEDULE": [{"tag": "D-11", "label_at": (420, 420)}, {"tag": "D-11", "label_at": (485, 420)}]}
    table = {"D-11": {"counted": 2, "census": 2}}
    pmo.fold_pairs(page, recs, fams, table)
    assert len(recs["DOOR SCHEDULE"]) == kept
    assert table["D-11"]["counted"] == kept and table["D-11"]["counted"] + table["D-11"].get("paired", 0) == 2


def test_width_tags_side_by_side_are_settled_by_the_door_drawn_at_each(tmp_path):
    plan = Plan()
    plan.door((300, 300), 24, turn=90, text="")         # two narrow doors, hinged back to back
    plan.door((318, 300), 24, turn=90, text="")
    page = plan.read(tmp_path)
    tags = [{"text": '24"', "x": 295, "y": 320}, {"text": '24"', "x": 325, "y": 320}]
    found, why = ppt.drawn_doors(page, tags, [])
    assert why is None
    assert ppt.settle_pairs(found, 24.0, [(295, 320), (325, 320)]) == {1: 2, 2: 0}


def test_a_length_that_is_not_counted_as_a_tag_takes_no_door(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((200, 300), 36)
    plan.door((600, 300), 36)
    plan.oval((230, 260), "D-4")
    page = plan.read(tmp_path)
    dimension = {"text": "2'-0\"", "x": 640, "y": 330, "shape": "hexagon", "layer_kind": None}
    tag = {"text": "D-4", "x": 230, "y": 260, "shape": "stadium", "layer_kind": None}
    monkeypatch.setattr(ppt.__getattr__("pts"), "printed_places", lambda *a, **k: {})
    monkeypatch.setattr(importlib.import_module("lib.plan_plan_tags"), "page_tags", lambda p: ([dimension, tag], False))
    items = ppt.page_items(page, [], {"door"}, ["D-4"])
    assert [(i["subject"], i["count"]) for i in items if i["class"] == "untagged"] == [('36" doors', 1)]


@pytest.mark.parametrize("cells,held", [(("5", "5", "W-1"), False), (("W-1", "W-2", "W-3"), True)])
def test_a_column_that_repeats_a_value_is_not_a_schedule_for_an_outlined_mark(cells, held):
    region = {"x0": 0, "y0": 0, "x1": 200, "y1": 200, "cells": [(c, (c, 90, 90, 110, 100, "ltr")) for c in cells]}
    assert (not pmo._only_in_repeating_columns("W-1", (90, 90, 110, 100), [region])) is held


def test_a_mark_with_a_size_not_read_keeps_its_count_and_says_so():
    from lib import plan_schedule_any as psa
    from lib import plan_takeoff_export as export
    s = {"columns": [{"header": h} for h in ("TAG NO", "SIZE", "DESCRIPTION", "FIRE RATING")],
         "rows": [["D-1", "3'-0\" x 6'-8\"", "WOOD", ""], ["D-2", "VARIES", "WOOD", ""], ["D-3", "", "METAL", ""]]}
    got = psa.sizes("DOOR SCHEDULE", s)
    assert got["no_size"] == {"D-2": "VARIES", "D-3": ""}
    line = export.Line("Doors and windows", "DOOR SCHEDULE", "D-2", "Floor", "2", 3, "ea", "filed", "A-1", "", "", "s")

    class Ctx:
        out, refused = [line], []
    export._size_notes(Ctx, [{"record_type": "set_health", "kind": "schedule_size_not_read", "subject": "D-2",
                              "family": "DOOR SCHEDULE", "detail": "D-2: size not read"}])
    assert Ctx.out[0].qty == 3 and Ctx.out[0].check == "D-2: size not read"


def test_a_schedule_that_states_no_size_at_all_names_no_mark():
    from lib import plan_schedule_any as psa
    s = {"columns": [{"header": "TAG NO"}, {"header": "DESCRIPTION"}], "rows": [["D-1", "WOOD"], ["D-2", "METAL"]]}
    assert "no_size" not in psa.sizes("DOOR SCHEDULE", s)


@pytest.mark.parametrize("words,said", [(['32"', '4"'], '32"'), (['4"', '30"'], '30"'), (['32"'], '32"'),
                                        (['32"', '24"'], '32"24"'), (["D-", "4"], "D-4")])
def test_a_dimension_crossing_a_tag_does_not_spoil_its_width(words, said):
    assert ppt.tag_text(words) == said


# ── what the plan draws against what the schedule says ─────────────────────

def _tagged(monkeypatch, tags, layered):
    mod = importlib.import_module("lib.plan_plan_tags")
    monkeypatch.setattr(mod, "page_tags", lambda p: ([dict(t) for t in tags], layered))
    monkeypatch.setattr(mod.pts, "printed_places", lambda *a, **k: {})


def _row(mark, width, words="", family="DOOR SCHEDULE"):
    return {"mark": mark, "width_in": width, "words": words, "family": family, "sheet": "A-9", "kind": "door"}


def _tag(text, x, y, kind="door"):
    return {"text": text, "x": x, "y": y, "shape": "hexagon", "layer_kind": kind}


def test_a_marked_door_whose_printed_width_is_not_the_scheduled_one_names_both_sheets(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((300, 300), 36)
    page = plan.read(tmp_path)
    _tagged(monkeypatch, [_tag("D-4", 330, 270, None)], False)
    rows = [_row("D-4", 38.0)]
    got = [i for i in ppt.page_items(page, rows, {"door"}, ["D-4"]) if i["class"] == "schedule_plan"]
    assert [(i["subject"], i["schedule_width"], i["plan_width"]) for i in got] == [("D-4", 38.0, 36.0)]
    assert not [i for i in ppt.page_items(page, [_row("D-4", 36.0)], {"door"}, ["D-4"])
                if i["class"] == "schedule_plan"]
    said = ppt.disagreements([dict(i, sheet="p3") for i in got], "filed")
    assert said[0]["kind"] == "schedule_plan_width_disagrees" and said[0]["subject"] == "D-4"
    assert "A-9" in said[0]["detail"] and "p3" in said[0]["detail"] and '36"' in said[0]["detail"] \
        and "3'-2\"" in said[0]["detail"] and ";" not in said[0]["detail"]


def test_a_width_no_schedule_row_states_is_named_as_a_disagreement(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((300, 300), 30, text="")
    page = plan.read(tmp_path)
    _tagged(monkeypatch, [_tag('30"', 320, 280)], True)
    (item,) = ppt.page_items(page, [_row("1", 36.0), _row("3", 34.0)], {"door"})
    assert item["count"] == 1 and item["counted"] and "Schedule and plan disagree" in item["detail"]
    assert "A-9" in item["detail"] and '34", 36"' in item["detail"]
    (item,) = ppt.page_items(page, [_row("1", 30.0)], {"door"})
    assert "disagree" not in item["detail"]


def test_a_drawn_pair_is_the_type_whose_row_says_double_door_and_a_single_at_a_named_closet_is_said(tmp_path,
                                                                                                    monkeypatch):
    rows = [_row("3", 32.0), _row("4", None, "@ CLOSETS, W/D & HWH CLOSETS DOUBLE DOOR")]
    plan = Plan()
    plan.pair((300, 300), 32)
    plan.door((600, 300), 32, text="")
    plan.text((640, 330), "HWH")
    page = plan.read(tmp_path)
    _tagged(monkeypatch, [_tag('32"', 325, 320), _tag('32"', 370, 320), _tag('32"', 620, 280)], True)
    items = ppt.page_items(page, rows, {"door"})
    pair = next(i for i in items if i["subject"] == 'pair of 32" doors')
    single = next(i for i in items if i["subject"] == '32" doors')
    assert pair["count"] == 1 and pair["mark"] == "4" and "type 4" in pair["detail"]
    assert single["count"] == 1 and single["counted"] and "HWH" in single["detail"] \
        and "double door" in single["detail"]
    # a row that does not say it is a double door names nothing
    items = ppt.page_items(page, [_row("4", None, "CLOSETS")], {"door"})
    assert next(i for i in items if i["subject"] == 'pair of 32" doors')["mark"] is None


def test_sliding_panels_beside_an_elevator_label_are_elevator_doors_outside_the_total(tmp_path, monkeypatch):
    plan = Plan()
    for x, y in ((300, 300), (330, 305)):                       # two leaves along one line, overlapping
        plan.leaf((x, y), (x + 34 * PPI, y))
    plan.text((340, 350), "ELEVATOR")
    plan.door((700, 300), 36)
    page = plan.read(tmp_path)
    _tagged(monkeypatch, [_tag("D-4", 730, 270, None)], False)
    items = ppt.page_items(page, [_row("D-4", 36.0)], {"door"}, ["D-4"])
    lift = [i for i in items if i["class"] == "elevator"]
    assert [(i["subject"], i["count"]) for i in lift] == [("Elevator doors", 1)]
    assert not [i for i in items if i["class"] == "untagged"]


def test_a_layered_sheet_is_looked_at_too(tmp_path, monkeypatch):
    plan = Plan()
    plan.door((300, 300), 36)
    page = plan.read(tmp_path)
    _tagged(monkeypatch, [], True)
    floors = [{"arch_p": {"sheet_number": "A-1", "page_number": 1, "sheet_title": "1ST FLOOR PLAN"}}]
    families = {"DOOR SCHEDULE": {"kind": "door", "tags": [], "numeric": ["101"], "widths": {"101": 36.0}}}
    (said,) = [h for h in ppt.census(floors, lambda p: page, [], families) if h.get("class") == "untagged"]
    assert said["counted"] and said["count"] == 1 and said["sheet"] == "A-1"


@pytest.mark.parametrize("families", [{"DOOR SCHEDULE": {"kind": "door", "tags": ["D-1"]}}, {}])
def test_a_plan_with_no_tag_layers_is_looked_at_with_or_without_a_schedule(tmp_path, monkeypatch, families):
    """Doors with no tag are read from the drawing there: nothing says they were not looked for."""
    page = Plan().read(tmp_path)
    _tagged(monkeypatch, [], False)
    floors = [{"arch_p": {"sheet_number": "A-1", "page_number": 1, "sheet_title": "1ST FLOOR PLAN"}}]
    assert not [h for h in ppt.census(floors, lambda p: page, [], families)
                if "not looked for" in str(h.get("detail"))]


def test_the_not_looked_for_statement_reaches_the_sheet():
    from lib import plan_takeoff_plain as plain
    said = "Doors with no tag were not looked for on this set: no door schedule was read"
    assert plain.short_reason("Doors & windows", said + " (sheet (set))") == said
