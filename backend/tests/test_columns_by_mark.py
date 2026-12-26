"""Columns counted by schedule mark: generated structural sets (mark style, schedule layout, layers, page rotation, decoys), the
truth taken from the generator. Nothing here is a real drawing."""
from __future__ import annotations

import math
import random
from collections import Counter

import pytest

fitz = pytest.importorskip("fitz")

from lib import plan_column_certificate as CERT
from lib import plan_columns_by_mark as CM  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

W, H = 1600.0, 1100.0
PPI = 1.125                                  # 3/16" = 1'-0"
FLOORS = ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR"]


class Sheet:
    """Draws in DISPLAY coordinates on a page that may be stored rotated."""

    def __init__(self, doc, rotation, layered):
        self.rotation = rotation
        uw, uh = (H, W) if rotation in (90, 270) else (W, H)
        self.page = doc.new_page(width=uw, height=uh)
        self.page.set_rotation(rotation)
        self.doc = doc
        self.ocg = {}
        self.layered = layered
        self.placed = []

    lane_short = 40.0

    def _p(self, x, y):
        return fitz.Point(x, y) * self.page.derotation_matrix

    def layer(self, name):
        if not self.layered or not name:
            return 0
        if name not in self.ocg:
            self.ocg[name] = self.doc.add_ocg(name)
        return self.ocg[name]

    def text(self, x, y, s, size=9.0, upright=True, colour=(0, 0, 0)):
        """Centred on (x, y) as read on screen."""
        w = fitz.get_text_length(s, fontsize=size)
        if upright:
            self.page.insert_text(self._p(x - w / 2, y + size * 0.35), s, fontsize=size, rotate=self.rotation, color=colour)
        else:                                 # reads bottom to top
            self.page.insert_text(self._p(x + size * 0.35, y + w / 2), s, fontsize=size, rotate=(self.rotation + 90) % 360)

    def line(self, a, b, width=0.5, colour=(0, 0, 0), layer=None, dashes=None):
        self.page.draw_line(self._p(*a), self._p(*b), width=width, color=colour, oc=self.layer(layer), dashes=dashes)

    def rect(self, x0, y0, x1, y1, width=0.84, layer=None, dashes=None, fill=None, stroke=(0, 0, 0)):
        r = fitz.Rect(self._p(x0, y0), self._p(x1, y1))
        r.normalize()
        self.page.draw_rect(r, color=stroke, fill=fill, width=width, oc=self.layer(layer), dashes=dashes)

    def slab(self, pad=70.0, lane=50.0):
        """The floor everything on the sheet stands in: its edge, a beam lane under each row, and a beam from each column to its
        lane. Drawn in short pieces, and never touching what stands on the plan. A lane stops short of the slab's edge: from edge to edge it
        would close a strip of its own round a column that touches none of its beams, as a yard is closed round a detail."""
        def run(a, b):
            n = max(int(math.dist(a, b) // 150) + 1, 1)
            at = [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(n + 1)]
            for p, q in zip(at, at[1:]):
                self.line(p, q, width=0.25)
        if not self.placed:
            return
        x0, x1 = min(b[0] for b in self.placed) - pad, max(b[2] for b in self.placed) + pad
        y0, y1 = min(b[1] for b in self.placed) - pad, max(b[3] for b in self.placed) + pad
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            run(a, b)
        for c in self.placed:
            x, y = (c[0] + c[2]) / 2, (c[1] + c[3]) / 2
            self.line((x, c[3] + 4), (x, y + lane), width=0.25)
        for y in sorted({(c[1] + c[3]) / 2 + lane for c in self.placed}):
            run((x0 + self.lane_short, y), (x1 - self.lane_short, y))

    def circle(self, x, y, r, width=0.84):
        if r > 11.5:
            self.placed.append((x - r, y - r, x + r, y + r))
        self.page.draw_circle(self._p(x, y), r, width=width, color=(0, 0, 0))


def speckle(sh, x0, y0, x1, y1, rng, n=8):
    for _ in range(n):
        x, y = rng.uniform(x0 + 2, x1 - 2), rng.uniform(y0 + 2, y1 - 2)
        sh.line((x, y), (x + 0.6, y + 0.5), width=0.1, layer="S-HATCH")


def draw_schedule(sh, marks, cells, layout, rng):
    """cells: {mark: {floor index: (a, b)}}. `layout`: marks across or down; floors named in the rows or on the level lines."""
    across, lines = layout
    cw, rh, lw = 62.0, 58.0, 110.0
    n_f = len(FLOORS)
    levels = FLOORS + ["ROOF"] if lines else FLOORS

    def at(u, v):                              # u along the marks, v along the floors
        return (u, v) if across else (v, u)

    u0, v0 = 150.0, 130.0
    v_of = lambda f: v0 + (n_f - 1 - f) * rh   # noqa: E731  story f, top of its row
    u_end = u0 + cw * len(marks)
    sh.text(*at(u0 + 160, v0 - 70), "COLUMN SCHEDULE", size=12)
    for i, m in enumerate(marks):
        sh.text(*at(u0 + cw * i + cw / 2, v0 - 14), m)
        sh.line(at(u0 + cw * i, v0 - 26), at(u0 + cw * i, v0 + rh * n_f), width=0.4)
    sh.line(at(u_end, v0 - 26), at(u_end, v0 + rh * n_f), width=0.4)
    for k in range(n_f + 1):
        v = v0 + rh * k
        sh.line(at(u0 - lw, v), at(u_end, v), width=0.4)
    if lines:
        # the level's name above its line, its elevation below it
        for k, name in enumerate(levels):
            v = v0 + rh * (n_f - k)
            x, y = at(u0 - lw / 2, v)
            if across:
                sh.text(x, y - 7, name, size=8)
                sh.text(x, y + 7, f"EL.+{10 + 10 * k}.00'", size=8)
            else:
                sh.text(x, y - 7, name, size=8)
                sh.text(x, y + 7, f"EL.+{10 + 10 * k}.00'", size=8)
    else:
        for f, name in enumerate(levels):
            sh.text(*at(u0 - lw / 2, v_of(f) + rh / 2), name, size=8)
    for i, m in enumerate(marks):
        for f, size in cells[m].items():
            if size is None:
                sh.text(*at(u0 + cw * i + cw / 2, v_of(f) + rh / 2), "SEE PLAN", size=7)
                continue
            x, y = at(u0 + cw * i + cw / 2, v_of(f) + rh / 2)
            a, b = size
            sh.text(x, y - 6, f"{a}X{b}", size=8)
            sh.text(x, y + 7, "6-#6", size=8)


def outline(sh, x, y, size, turn, ppi=PPI):
    a, b = size[0] * ppi, size[1] * ppi
    w, h = (b, a) if turn else (a, b)
    box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    getattr(sh, "placed", []).append(box)
    return box


def make_set(seed, tmp_path, **force):
    rng = random.Random(seed)
    style = force.get("style", rng.choice(["C", "bare", "zero", "T", "alias"]))
    n = rng.randint(6, 9)
    if style == "C":
        marks = [f"C{i}" for i in range(1, n + 1)]
        printed = list(marks)
    elif style == "bare":
        marks = [str(i) for i in range(1, n + 1)]
        printed = list(marks)
    elif style == "zero":
        marks = [str(i) for i in range(1, n + 1)]
        printed = [f"0{i}" for i in range(1, n + 1)]
    elif style == "alias":                                              # C1.. in the schedule, bare numbers on the plan
        marks = [f"C{i}" for i in range(1, n + 1)]
        printed = [str(i) for i in range(1, n + 1)]
    else:
        marks = [f"T{i}" for i in range(1, n + 1)]
        printed = list(marks)
    sizes = [(12, 24), (12, 30), (16, 16), (14, 24)]
    cells = {}
    for m in marks:
        size = rng.choice(sizes)
        cells[m] = {f: size for f in range(len(FLOORS))}
    layout = force.get("layout", (rng.random() < 0.7, rng.random() < 0.5))
    rotation = force.get("rotation", rng.choice([0, 90, 180, 270]))
    layered = force.get("layered", rng.random() < 0.5)
    doc = fitz.open()
    sched = Sheet(doc, rotation, layered)
    draw_schedule(sched, marks, cells, layout, rng)
    plan = Sheet(doc, rotation, layered)
    col_layer = "XR|S-CONCRETE_COLUMN_WALL"
    spots = [(260 + 190 * i, 260 + 190 * j) for j in range(4) for i in range(7)]
    rng.shuffle(spots)
    truth = Counter()
    beside = force.get("beside", rng.random() < 0.3)
    dark = random.Random(seed).random() < 0.2                         # a set fills its columns one way
    for m, p in zip(marks, printed):
        for _ in range(rng.choice([1, 1, 2])):
            x, y = spots.pop()
            turn = rng.random() < 0.5
            r = outline(plan, x, y, cells[m][0], turn)
            rng.random()
            plan.rect(*r, layer=col_layer, fill=(0, 0, 0) if dark and beside else None)
            speckle(plan, *r, rng)
            if beside:
                plan.text(r[2] + fitz.get_text_length(p, fontsize=9) / 2 + 3, y, p)
            else:
                plan.text(x, y, p)
            if rng.random() < 0.5:                                   # rebar across it, with its bar count beside
                plan.line((r[0] - 60, y + 3), (r[2] + 60, y + 3), width=2.6)
                plan.text(r[2] + 45, y - 8, f"{rng.randint(2, 6)} #5T")
            truth[m] += 1
    decoys = {}
    x, y = spots.pop()                                                # a shear wall
    plan.rect(x - 70, y - 7, x + 70, y + 7, layer=col_layer)
    speckle(plan, x - 70, y - 7, x + 70, y + 7, rng, 20)
    plan.text(x, y - 18, "SW1")
    x, y = spots.pop()                                                # a grid bubble with its grid line
    plan.circle(x, y, 11)
    plan.line((x, y + 11), (x, y + 130), width=0.3)
    plan.text(x, y, printed[0])
    x, y = spots.pop()                                                # a section mark
    plan.circle(x, y, 10)
    plan.line((x - 10, y), (x + 10, y), width=0.5)
    plan.text(x, y - 5, printed[1], size=7)
    x, y = spots.pop()                                                # a dashed column: below this slab
    r = outline(plan, x, y, cells[marks[0]][0], False)
    if force.get("segment_dashes", rng.random() < 0.5):
        for a, b in (((r[0], r[1]), (r[2], r[1])), ((r[0], r[3]), (r[2], r[3])),
                     ((r[0], r[1]), (r[0], r[3])), ((r[2], r[1]), (r[2], r[3]))):
            L = math.dist(a, b)
            k = 0.0
            while k < L:
                e = min(k + 3.0, L)
                plan.line((a[0] + (b[0] - a[0]) * k / L, a[1] + (b[1] - a[1]) * k / L),
                          (a[0] + (b[0] - a[0]) * e / L, a[1] + (b[1] - a[1]) * e / L), width=0.6)
                k += 5.0
    else:
        plan.rect(*r, dashes="[3 2] 0")
    plan.text(x, y, printed[0])
    decoys["dashed"] = marks[0]
    x, y = spots.pop()                                                # a column that stops under the slab: corner strokes only
    r = outline(plan, x, y, cells[marks[0]][0], True)
    k = 0.4
    for cx, cy, dx, dy in ((r[0], r[1], 1, 1), (r[2], r[1], -1, 1), (r[0], r[3], 1, -1), (r[2], r[3], -1, -1)):
        plan.line((cx, cy), (cx + dx * k * (r[2] - r[0]), cy), width=0.42)
        plan.line((cx, cy), (cx, cy + dy * k * (r[3] - r[1])), width=0.42)
    plan.text(x, y, printed[0])
    x, y = spots.pop()                                                # below the slab: open at the middle of its long sides,
    r = outline(plan, x, y, cells[marks[0]][0], False)                # a heavy bar close beside it, dots crowded inside and out
    mid = (r[1] + r[3]) / 2
    for a, b in (((r[0], r[1]), (r[2], r[1])), ((r[0], r[3]), (r[2], r[3])),
                 ((r[0], r[1]), (r[0], mid - 2.3)), ((r[0], mid + 2.3), (r[0], r[3])),
                 ((r[2], r[1]), (r[2], mid - 2.3)), ((r[2], mid + 2.3), (r[2], r[3]))):
        plan.line(a, b, width=0.42)
    for i in range(200):
        dx, dy = -30 + (i % 10) * 6.3, -11 + (i // 10) * 1.15
        plan.line((x + dx, y + dy), (x + dx + 0.3, y + dy), width=0.1)
    plan.line((r[2] + 6, r[1] - 40), (r[2] + 6, r[3] + 40), width=2.0)
    plan.text(x, y, printed[0])
    x, y = spots.pop()                                                # below the slab, open top and bottom, but a beam line
    r = outline(plan, x, y, cells[marks[0]][0], True)                 # runs along the bottom and closes that side
    mid = (r[0] + r[2]) / 2
    for a, b in (((r[0], r[1]), (mid - 2.3, r[1])), ((mid + 2.3, r[1]), (r[2], r[1])),
                 ((r[0], r[1]), (r[0], r[3])), ((r[2], r[1]), (r[2], r[3]))):
        plan.line(a, b, width=0.42)
    plan.line((r[0] - 80, r[3]), (r[2] + 80, r[3]), width=0.8)
    plan.text(x, y, printed[0])
    x, y = spots.pop()                                                # a section tag in a box: a sheet reference, not a mark
    plan.rect(x - 14, y - 8, x + 14, y + 8, layer=col_layer)           # (plain: a filled or speckled one is asked)
    plan.text(x, y, "A-300", size=7)
    x, y = spots.pop()                                                # a column whose number touches a bar label
    r = outline(plan, x, y, cells[marks[1]][0], False)
    plan.rect(*r, layer=col_layer, fill=(0, 0, 0) if dark and beside else None)
    speckle(plan, *r, rng)
    plan.text(x, y, printed[1], colour=(1, 1, 1) if dark and beside else (0, 0, 0))    # it can be read
    w = fitz.get_text_length(printed[1], fontsize=9)
    plan.text(x - w / 2 - 4 - fitz.get_text_length("4-#5 T", fontsize=9) / 2, y, "4-#5 T")
    truth[marks[1]] += 1
    x, y = spots.pop()                                                # a mark that is not in the schedule
    other = {"C": "C77", "bare": "77", "zero": "077", "T": "T77", "alias": "77"}[style]
    r = outline(plan, x, y, (12, 24), False)
    plan.rect(*r, layer=col_layer)
    speckle(plan, *r, rng)
    plan.text(x, y, other)
    x, y = spots.pop()                                                # a column drawn with no mark
    r = outline(plan, x, y, cells[marks[0]][0], False)
    plan.rect(*r, layer=col_layer)
    speckle(plan, *r, rng)
    x, y = spots.pop()                                                # a mark with no outline
    lone = printed[-1]
    plan.text(x, y, lone)
    for i, s in enumerate(("1. SLAB SHALL BE 8 IN.", "2. SEE S-301.")):
        plan.text(200, 1010 + 14 * i, s)
    plan.text(700, 1040, '3/16" = 1\'-0"', size=10)
    plan.text(700, 1020, force.get("title", "2ND FLOOR FRAMING PLAN"), size=14)
    plan.slab()
    path = str(tmp_path / f"set{seed}.pdf")
    doc.save(path)
    doc.close()
    return {"path": path, "marks": marks, "cells": cells, "truth": truth, "layout": layout, "rotation": rotation,
            "style": style, "lone": marks[-1]}


def pages():
    return [{"page_id": "s", "page_number": 1, "sheet_number": "S-301", "sheet_title": "COLUMN SCHEDULE", "discipline": "S"},
            {"page_id": "p", "page_number": 2, "sheet_number": "S-102", "sheet_title": "2ND FLOOR FRAMING PLAN", "discipline": "S"},
            {"page_id": "x", "page_number": 3, "sheet_number": "A-300.00", "sheet_title": "SECTIONS", "discipline": "A"}]


def read(made):
    return CM.read_set(pages(), lambda p: open_page(made["path"], p["page_number"]))


def check(made):
    """The property every generated set must keep."""
    got = read(made)
    assert got is not None, "no schedule found"
    sc = got["schedule"]
    assert set(sc["marks"]) == set(made["marks"])
    for m in made["marks"]:
        for f, size in made["cells"][m].items():
            want = None if size is None else ("rect", float(min(size)), float(max(size)))
            assert sc["cells"][m].get(f"FLOOR_{f + 1}") == want, (m, f, sc["cells"][m])
    floor = got["floors"]["FLOOR_2"]
    # a mark that stands more often than once where nearly every mark names one place may be drawn twice: named with its place, not added
    again = Counter(n["mark"] for n in floor["named"] if n["kind"] == "apart" and "drawn twice" in n["why"])
    assert Counter(floor["by_mark"]) + again == made["truth"] and (not again or not CERT.floor_exact(floor)), (floor["by_mark"], dict(made["truth"]), floor["named"])
    for c in floor["columns"]:
        a, b = made["cells"][c["mark"]][1]
        assert c["size"] == f"{min(a, b)}X{max(a, b)}", c
    kinds = Counter(n["kind"] for n in floor["named"])
    # broken outlines; and the one with a single gap, which may be a joint at a beam, is asked and not said to be broken
    assert kinds["dashed"] >= 3 and kinds["dashed"] + kinds["plain_marked"] + kinds["gap_outline"] >= 4, floor["named"]
    assert not any("A-300" in n["why"] for n in floor["named"]), floor["named"]
    for kind in ("dashed", "mark_not_in_schedule", "outline_without_mark", "mark_without_outline", "bubble"):
        assert kinds[kind] >= 1, (kind, floor["named"])
    # exactly the one mark the generator left without an outline: a bar count or a note number is not a mark
    lone = [n for n in floor["named"] if n["kind"] in ("mark_without_outline", "number_not_taken_as_mark")]
    assert [n["mark"] for n in lone] == [made["lone"]], lone
    return got


@pytest.mark.parametrize("seed", range(24))
def test_generated_sets(seed, tmp_path):
    check(make_set(seed, tmp_path))


@pytest.mark.parametrize("across", [True, False])
@pytest.mark.parametrize("lines", [True, False])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_every_schedule_layout_reads_on_every_rotation(across, lines, rotation, tmp_path):
    check(make_set(100, tmp_path, layout=(across, lines), rotation=rotation))


def test_a_typical_plan_counts_once_per_named_floor_and_not_by_sheet_number(tmp_path):
    made = make_set(5, tmp_path, style="C", title="2ND-4TH FLOOR FRAMING PLAN")
    rows = pages()
    rows[1] = dict(rows[1], sheet_number="S-999", sheet_title="2ND-4TH FLOOR FRAMING PLAN")
    got = CM.read_set(rows, lambda p: open_page(made["path"], p["page_number"]))
    assert sorted(got["floors"]) == ["FLOOR_2", "FLOOR_3", "FLOOR_4"]
    assert all(Counter(f["by_mark"]) == made["truth"] for f in got["floors"].values())


@pytest.mark.parametrize("grey", [(0, 0, 0), (0.5, 0.5, 0.5)])
def test_the_architects_solid_fills_are_compared_by_mark_and_the_structural_plan_decides(tmp_path, grey):
    made = make_set(5, tmp_path, style="C", rotation=0)
    doc = fitz.open(made["path"])
    a = Sheet(doc, 0, False)
    a.text(700, 1040, '3/16" = 1\'-0"', size=10)
    shown = dict(made["truth"])
    gone = sorted(shown)[0]
    shown[gone] -= 1                                                     # the architect leaves one out
    spot = iter((250 + 130 * i, 250 + 160 * j) for j in range(4) for i in range(9))
    for m, n in shown.items():
        for _ in range(n):
            x, y = next(spot)
            r = outline(a, x, y, made["cells"][m][1], False)
            a.rect(*r)                                                   # outline, and the fill as two triangles
            sh = a.page.new_shape()
            for tri in (((r[0], r[1]), (r[2], r[1]), (r[2], r[3])), ((r[0], r[1]), (r[2], r[3]), (r[0], r[3]))):
                sh.draw_polyline([a._p(*q) for q in tri + (tri[0],)])
            sh.finish(color=None, fill=grey, width=0)
            sh.commit()
            a.text(x, r[1] - 6, m)
    a.slab()
    a.circle(1400, 900, 9)                                               # an unfilled tag holding a mark
    a.text(1400, 900, gone)
    path = str(tmp_path / "with_a.pdf")
    doc.save(path)
    rows = pages() + [{"page_id": "a", "page_number": 3, "sheet_number": "A-101", "sheet_title": "2ND FLOOR PLAN", "discipline": "A"}]
    floor = CM.read_set(rows, lambda p: open_page(path, p["page_number"]))["floors"]["FLOOR_2"]
    assert Counter(floor["by_mark"]) == made["truth"]                    # structural decides the count
    arch = floor["architect"]
    assert arch["compared"] and not arch["agrees"]
    assert arch["differences"] == [f"{gone}: S-102 shows {made['truth'][gone]}, A-101 shows {shown[gone]}"], arch


def test_two_plans_of_one_floor_are_not_added_together(tmp_path):
    made = make_set(5, tmp_path)
    rows = pages() + [{"page_id": "q", "page_number": 2, "sheet_number": "S-103", "sheet_title": "2ND FLOOR FRAMING PLAN",
                       "discipline": "S"}]
    floor = CM.read_set(rows, lambda p: open_page(made["path"], p["page_number"]))["floors"]["FLOOR_2"]
    assert floor["count"] is None and floor["named"][0]["kind"] == "two_plans"


def test_a_set_without_a_column_schedule_is_left_alone(tmp_path):
    doc = fitz.open()
    sh = Sheet(doc, 0, False)
    sh.text(300, 300, "SHEAR WALL SCHEDULE")
    sh.rect(100, 100, 130, 115)
    path = str(tmp_path / "none.pdf")
    doc.save(path)
    assert CM.read_set([dict(pages()[0], sheet_title="SHEAR WALL SCHEDULE")], lambda p: open_page(path, 1)) is None
    els = [{"element": "wall", "polygon": [[0, 0], [1, 0], [1, 1]]}]
    assert CM.merge(els, None, pages()[0]) is els


def schedule_of(below, above):
    return {"marks": ["C1"], "levels": ["FLOOR_1", "FLOOR_2"], "cells": {"C1": {"FLOOR_1": below, "FLOOR_2": above}}, "gaps": []}


def col(drawn, shape="rect"):
    return {"mark": "C1", "shape": shape, "drawn_in": drawn}


def test_the_drawn_size_must_agree_within_an_inch():
    s = schedule_of(("rect", 12, 24), ("rect", 12, 24))
    assert CM.resolve(col([12.6, 23.4]), s, "FLOOR_2") == {"confirmed": True, "size": "12X24", "why": None}
    bad = CM.resolve(col([12, 27]), s, "FLOOR_2")
    assert not bad["confirmed"] and "contradiction" in bad["why"]


def test_two_sizes_under_and_over_are_a_named_gap_unless_the_drawing_settles_it():
    s = schedule_of(("rect", 12, 24), ("rect", 14, 24))
    r = CM.resolve(col(None), s, "FLOOR_2")
    assert r["confirmed"] and r["size"] is None and "size not settled" in r["why"]
    assert CM.resolve(col([14, 24]), s, "FLOOR_2")["size"] == "14X24"


def test_a_mark_the_schedule_does_not_have_on_that_floor_is_a_contradiction():
    s = {"marks": ["C1"], "levels": ["FLOOR_1", "FLOOR_2", "FLOOR_3"], "cells": {"C1": {"FLOOR_1": ("rect", 12, 24)}}, "gaps": []}
    assert not CM.resolve(col(None), s, "FLOOR_3")["confirmed"]


def test_a_column_that_ends_at_a_floor_is_not_counted_again_where_the_plans_show_rising_columns():
    s = {"marks": ["C1", "C2"], "levels": ["FLOOR_1", "FLOOR_2"], "gaps": [],
         "cells": {"C1": {"FLOOR_1": ("rect", 12, 24), "FLOOR_2": ("rect", 12, 24)}, "C2": {"FLOOR_1": ("rect", 12, 24)}}}
    dashed = {"kind": "dashed", "mark": "C2"}
    ending = dict(col(None), mark="C2")
    assert CM.rising_plans({"FLOOR_2": {"named": [dashed, dashed], "columns": [ending]}}, s)
    assert not CM.rising_plans({"FLOOR_2": {"named": [], "columns": [ending]}}, s)
    # drawn solid where the schedule has ended it: a named disagreement either way, never counted
    for rising in (True, False):
        got = CM.resolve(ending, s, "FLOOR_2", rising=rising)
        assert got["ends_here"] and not got["confirmed"]


@pytest.mark.parametrize("text,want", [("12X24", ("rect", 12, 24)), ('12"x24"', ("rect", 12, 24)), ('24" DIA.', ("round", 24)),
                                       ("Ø18", ("round", 18)), ("1'-0\" x 2'-0\"", ("rect", 12, 24)), ("12 X 24", ("rect", 12, 24)),
                                       ("6-#6", None), ("4 #7", None), ("#3@8\"", None), ("SEE PLAN", None), ("109", None)])
def test_sizes(text, want):
    assert CM.parse_size(text) == want


def test_an_unreadable_cell_is_a_named_gap(tmp_path):
    rng = random.Random(3)
    doc = fitz.open()
    sh = Sheet(doc, 0, False)
    cells = {"C1": {0: (12, 24), 1: None}, "C2": {0: (12, 24), 1: (12, 24)}, "C3": {0: (12, 24), 1: (12, 24)}}
    draw_schedule(sh, list(cells), cells, (True, False), rng)
    path = str(tmp_path / "gap.pdf")
    doc.save(path)
    got = CM.read_schedule(open_page(path, 1))
    assert got["cells"]["C1"].get("FLOOR_2", "absent") == "absent" or got["cells"]["C1"]["FLOOR_2"] is None
    assert any(g["mark"] == "C1" and g["level"] == "FLOOR_2" for g in got["gaps"]), got["gaps"]


# ── mutants: each rule, broken, must be caught by the property ──────────────
def _mutants():
    def no_dash(mp):
        mp.setattr(CM, "_dashed_rects", lambda page: [])
        real = CM._segment_box
        mp.setattr(CM, "_segment_box", lambda *a: (lambda b: b and dict(b, dashed=False))(real(*a)))

    def bars_are_marks(mp):
        mp.setitem(globals(), "open_page", _without_hash(open_page))

    def bubbles_are_columns(mp):
        real = CM.resolve
        mp.setattr(CM, "_leader_out", lambda *a: False)
        mp.setattr(CM, "_has_round", lambda *a: True)
        mp.setattr(CM, "resolve", lambda c, s, lv, r=False: {"confirmed": True, "size": "12X24", "why": None}
                   if c["shape"] == "round" else real(c, s, lv, r))

    def every_outline_counts(mp):
        real = CM.floor_result

        def f(*a):
            r = real(*a)
            r["by_mark"] = dict(r["by_mark"], extra=sum(1 for n in r["named"] if n["kind"] == "outline_without_mark"))
            return r
        mp.setattr(CM, "floor_result", f)

    def silent(mp):
        real = CM.floor_result
        mp.setattr(CM, "floor_result", lambda *a: dict(real(*a), named=[]))

    def beside_ignored(mp):
        mp.setattr(CM, "BESIDE_H", -1.0)

    def no_alias(mp):
        real = CM.plan_word_marks

        def f(page, marks, refs=frozenset()):
            ours, other, alias = real(page, marks, refs)
            return ([w for w in ours if w["printed"].upper() == w["mark"]],
                    other + [w for w in ours if w["printed"].upper() != w["mark"]], alias)
        mp.setattr(CM, "plan_word_marks", f)

    return {"no_dash": (no_dash, {"beside": False}), "bars_are_marks": (bars_are_marks, {"style": "bare"}),
            "bubbles": (bubbles_are_columns, {}), "outlines": (every_outline_counts, {}), "silent": (silent, {}),
            "beside": (beside_ignored, {"beside": True}), "no_alias": (no_alias, {"style": "alias"})}


def _without_hash(real):
    """Pages whose words have lost the "#" and "@" that tell a number of bars from a mark: every rule that rests on them is broken."""
    def f(*a, **k):
        page = real(*a, **k)
        page._word_boxes = [(w[0].replace("#", "").replace("@", "") or "-", *w[1:]) for w in page.directed_word_boxes]
        return page
    return f


@pytest.mark.parametrize("name", sorted(_mutants()))
def test_a_broken_rule_is_caught(name, tmp_path, monkeypatch):
    mutate, force = _mutants()[name]
    made = [make_set(s, tmp_path, **force) for s in range(6)]
    mutate(monkeypatch)
    caught = 0
    for m in made:
        try:
            check(m)
        except AssertionError:
            caught += 1
    assert caught, f"the mutant {name} passed every set"
