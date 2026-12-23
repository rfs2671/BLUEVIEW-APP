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
    assert plain.short_reason(out.refused[0].trade, out.refused[0].reason) == "4 doors have no tag and are not in this count"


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
