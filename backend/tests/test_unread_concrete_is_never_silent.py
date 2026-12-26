"""Concrete the reader cannot read is never silent, and a circle never replaces the concrete it stands in (independent
review of the concrete reader). A riser or run that truly crosses concrete ends as a flag, within tolerance, or "not
checked" by name. All drawings are synthetic (the repo is public)."""
from __future__ import annotations

import io
import math
import random
import unittest
from datetime import datetime, timezone

from lib import plan_clash as C
from lib import plan_skips as PK
from lib import plan_structural_concrete as SC
from lib import plan_structure_vs_arch as VA
from tests.test_a_concrete_frame_is_read_from_its_own_geometry import PPI, FakePage, _d, rect_path, speckle
from tests.test_clash_concrete_rules import A3, PAGES, REG, SCALES, stack, struct
from tests.test_no_textured_outline_is_dropped_without_a_record import circle_path

S3 = {"page_id": "s3", "sheet_number": "S-202.00"}
PAIR_REG = dict(REG, dx=0.0, dy=0.0)
NOT_READ = "Concrete here the app could not read. Check on site."


def read(drawings):
    return SC.read_concrete(FakePage(drawings))


def rows_of(got):
    return [dict(struct(e["element"], e["polygon"], drawn_as=e["attrs"]["drawn_as"]), polygon_s=e["polygon"],
                 attrs=dict(e["attrs"]), s_sheet=dict(S3)) for e in got["elements"]]


def check(drawings, plumbing=()):
    """The whole path: the drawing is read, the pass hands the shapes not read, the clash check tests both."""
    got = read(drawings)
    rows = rows_of(got)
    skips = C.skipped_shapes({"t": {"rows": rows, "summary": {"pairs": [
        {"s": "S-202.00", "a": "A-103", "level": "FLOOR_3", "s_sheet": dict(S3), "a_sheet": dict(A3),
         "registration": PAIR_REG, "unread_areas": got["unread_areas"]}]}}})
    res = C.check_gated(rows, list(plumbing), PAGES, scales=SCALES, skips=skips)
    return got, res


def places(res):
    return [n for n in res["not_checked"] if n.get("what") == "concrete not read"]


def crossed(res):
    """Every unread area is listed (ruling 2026-12-23); these are the ones something crosses."""
    return [n for n in places(res) if n.get("crosses")]


def run_pipe(points, sheet="P-103"):
    segs = [[points[i][0], points[i][1], points[i + 1][0], points[i + 1][1], "sanitary"] for i in range(len(points) - 1)]
    return {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": sheet,
            "a_sheet": dict(A3), "segments": segs, "segments_p": [], "systems": {}, "registration": dict(REG)}


def lettering(x, y, letters=12):
    """A line of stroke lettering: hairline pieces of the pen concrete fill is drawn with, but made of other strokes."""
    out = []
    for k in range(letters):
        a = x + 4.0 * k
        out += [_d([("l", (a, y), (a, y + 2.8))], width=0.12), _d([("l", (a, y), (a + 2.2, y))], width=0.12),
                _d([("l", (a, y + 1.4), (a + 1.1, y + 2.0)), ("l", (a + 1.1, y + 2.0), (a + 2.2, y + 1.4))], width=0.12)]
    return out


def floor_plate(x0, y0, x1, y1):
    """The slab edge: one big outline that is not rectilinear in any rotation, in a pen the reader does not take."""
    pts = [(x0, y0), (x1, y0 + 9), (x1 - 60, y1), (x0 + 25, y1 - 40)]
    return [_d([("l", pts[i], pts[(i + 1) % 4]) for i in range(4)], width=0.3)]


def note_box(x, y, w=410.0, h=18.0):
    """A text mask: a rectangle drawn as two triangles, with lettering on it."""
    a, b, c, d = (x, y), (x + w, y), (x + w, y + h), (x, y + h)
    tri = lambda p: _d([("l", p[i], p[(i + 1) % 3]) for i in range(3)], width=0.3)
    return [tri((a, b, d)), tri((b, c, d))] + lettering(x + 8, y + 6, 24)


def stall(x, y):
    return [rect_path(x, y, x + 108 * PPI, y + 216 * PPI, width=0.3)]


def open_column(x, y, side_in=18.0, n=20):
    """A column drawn as four separate strokes: texture, no closed outline."""
    w = side_in * PPI
    c = [(x, y), (x + w, y), (x + w, y + w), (x, y + w)]
    return [_d([("l", c[i], c[(i + 1) % 4])]) for i in range(4)] + speckle(x + 1, y + 1, x + w - 1, y + w - 1, n)


def wall(x, y, long_in=120.0, thick_in=12.0, n=200):
    return [rect_path(x, y, x + long_in * PPI, y + thick_in * PPI)] + speckle(x, y, x + long_in * PPI, y + thick_in * PPI, n)


class ACircleNeverReplacesTheConcrete(unittest.TestCase):
    def test_a_wall_with_a_circle_inside_stays_the_wall_and_the_riser_is_flagged(self):
        d = wall(400, 400) + [circle_path(6, c=(400 + 60 * PPI, 400 + 6 * PPI))]
        got, res = check(d, [stack(420, 406.7, 2.0)])
        self.assertEqual([e["element"] for e in got["elements"]], ["shear_wall"])
        k = [k for k in got["skipped"] if k["why"] == "circle inside a column or wall"]
        self.assertEqual(len(k), 1, got["skipped"])
        self.assertEqual(k[0]["size_in"], [6.0, 6.0])
        self.assertEqual(len(res["flags"]), 1)

    def test_a_riser_at_the_circle_in_a_wall_is_flagged(self):
        d = wall(400, 400) + [circle_path(6, c=(400 + 60 * PPI, 400 + 6 * PPI))]
        _got, res = check(d, [stack(400 + 60 * PPI, 400 + 6 * PPI, 2.0)])
        self.assertEqual(len(res["flags"]), 1)

    def test_a_square_outline_with_a_circle_centred_in_it_keeps_both_shapes(self):
        # ruling 2026-12-23: a pedestal or drop panel round a column cannot be told from a column with a circle on it
        c = (500.0, 500.0)
        d = [rect_path(c[0] - 12 * PPI, c[1] - 12 * PPI, c[0] + 12 * PPI, c[1] + 12 * PPI), circle_path(8, c=c)]
        got = read(d + speckle(c[0] - 12 * PPI, c[1] - 12 * PPI, c[0] + 12 * PPI, c[1] + 12 * PPI, 200))
        self.assertEqual([(e["element"], e["attrs"].get("shape"), e["attrs"]["length_in"]) for e in got["elements"]],
                         [("column", "round", got["elements"][0]["attrs"]["diameter_in"])])
        self.assertEqual(len(got["around_areas"]), 1)

    def test_of_two_concentric_circles_the_outer_one_is_the_column(self):
        d = [circle_path(24), circle_path(16)] + speckle(486, 486, 514, 514, 200)
        got, res = check(d, [stack(500 + 11 * PPI, 500, 1.0)])
        self.assertEqual([e["attrs"]["diameter_in"] for e in got["elements"]], [24.0])
        self.assertEqual(len(res["flags"]) + len(res["within_tolerance"]), 1)

    def test_a_circle_inside_an_outline_too_big_to_be_a_member_is_still_a_column(self):
        d = [rect_path(300, 300, 300 + 300 * PPI, 300 + 300 * PPI), circle_path(24, c=(450, 450))] + speckle(441, 441, 459, 459, 40)
        got = read(d)
        self.assertEqual([e["attrs"].get("shape") for e in got["elements"]], ["round"])


class WhatAccountsForTexture(unittest.TestCase):
    def test_a_column_of_open_strokes_inside_a_long_frame_is_recorded(self):
        frame = [rect_path(300, 300, 300 + 600 * PPI, 300 + 48 * PPI)]
        got = read(frame + open_column(500, 305))
        self.assertTrue([k for k in got["skipped"] if k["why"] == "concrete texture with no closed outline"], got["skipped"])

    def test_one_inside_a_textured_slab_outline_is_recorded(self):
        big = [rect_path(300, 300, 300 + 300 * PPI, 300 + 300 * PPI)]
        got = read(big + speckle(300, 300, 300 + 300 * PPI, 300 + 300 * PPI, 900))
        self.assertTrue([k for k in got["skipped"] if k["why"] == "concrete texture with no closed outline"], got["skipped"])

    def test_a_beam_accounts_for_no_texture(self):
        import numpy as np
        ink = {"speckle": np.array([(200 + i, 100 + i % 5) for i in range(12)], float)}
        beam = {"element": "beam", "polygon": [[100, 95], [400, 95], [400, 108], [100, 108]]}
        self.assertEqual(len(SC._texture_left(ink, PPI, 2000, [beam], [])), 1)


class SettleSkips(unittest.TestCase):
    def test_each_skip_gets_one_class(self):
        col = {"element": "column", "polygon": [[100, 100], [130, 100], [130, 130], [100, 130]]}

        def k(x0, y0, x1, y1):
            return {"box": [x0, y0, x1, y1], "size_in": [(x1 - x0) / PPI, (y1 - y0) / PPI]}
        skips = [k(100, 100, 130, 130), k(105, 105, 115, 115), k(2100, 100, 2140, 140), k(300, 300, 400, 303),
                 k(300, 300, 600, 600), k(300, 300, 330, 330), {"box": None, "size_in": None}, k(60, 60, 400, 400)]
        got = [s["class"] for s in PK.settle_skips([col], skips, [0, 0, 2000, 1700])]
        self.assertEqual(got, ["same_as_member", "inside_member", "outside_drawing", "too_thin", "too_big", "unread",
                               "unread", "too_big"])          # a big shape round a column is not "the column"

    def test_a_beam_does_not_swallow_what_is_inside_it(self):
        beam = {"element": "beam", "polygon": [[100, 100], [500, 100], [500, 140], [100, 140]]}
        got = PK.settle_skips([beam], [{"box": [200, 105, 225, 130], "size_in": [22.0, 22.0]}], None)
        self.assertEqual(got[0]["class"], "unread")


class NotReadReachesTheList(unittest.TestCase):
    def test_a_riser_in_an_unread_patch_is_listed_and_never_flagged(self):
        _got, res = check(open_column(400, 400), [stack(410, 410, 2.0)])
        self.assertEqual(res["flags"] + res["within_tolerance"], [])
        p = places(res)
        self.assertEqual(len(p), 1, res["not_checked"])
        self.assertEqual(p[0]["reason"], NOT_READ)
        self.assertEqual(p[0]["crop"]["page_id"], "a3")
        self.assertIn("SS-1", p[0]["crosses"][0])

    def test_a_run_through_an_unread_patch_is_listed(self):
        _got, res = check(open_column(400, 400), [run_pipe([(350, 410), (470, 410)])])
        self.assertEqual(len(places(res)), 1, res["not_checked"])
        self.assertEqual(res["flags"], [])

    def test_a_run_beside_it_is_not(self):
        _got, res = check(open_column(400, 400), [run_pipe([(350, 480), (470, 480)])])
        self.assertEqual(crossed(res), [])
        self.assertEqual(res["summary"]["unread_sheets"], [{"track": "t", "sheet": "S-202", "count": 1}])

    def test_a_floor_plate_a_stall_and_a_note_box_are_no_obstacle(self):
        learn = [rect_path(100, 100, 130, 140)] + speckle(100, 100, 130, 140, 30)
        d = learn + floor_plate(200, 200, 1400, 1300) + stall(600, 600) + note_box(300, 900) + lettering(900, 400)
        pipes = [stack(650, 650, 2.0), stack(400, 908, 2.0, tag="SS-2"), run_pipe([(250, 410), (1300, 410)]),
                 run_pipe([(150, 909), (900, 909)])]
        got, res = check(d, pipes)
        self.assertEqual(places(res), [])
        self.assertNotIn("unread_sheets", res["summary"])
        self.assertEqual(got["unread_areas"], [])

    def test_a_column_drawn_inside_the_floor_plate_is_still_listed(self):
        learn = [rect_path(100, 100, 130, 140)] + speckle(100, 100, 130, 140, 30)
        _got, res = check(learn + floor_plate(200, 200, 1400, 1300) + open_column(700, 700), [stack(710, 710, 2.0)])
        self.assertEqual(len(places(res)), 1, res["not_checked"])

    def test_a_dotted_line_is_not_fill_where_the_fill_is_dots_and_more(self):
        learn = [rect_path(100, 100, 130, 140)] + speckle(100, 100, 130, 140, 30) \
            + [_d([("l", (101.0 + i, 105.0), (101.6 + i, 105.0))], width=0.12) for i in range(20)] \
            + [_d([("l", (103.0 + i, 120.0), (103.0 + i, 120.0))], width=0.12) for i in range(20)]
        dots = lambda pts: [_d([("l", q, q)], width=0.12) for q in pts]   # zero-length: a dot
        _got, res = check(learn + dots([(600.0, 300.0 + 6 * i) for i in range(12)]), [stack(600, 330, 2.0)])
        self.assertEqual(places(res), [])
        _got, res = check(learn + dots([(600.0 + 6 * (i % 4), 300.0 + 6 * (i // 4)) for i in range(16)]),
                          [stack(609, 309, 2.0)])
        self.assertEqual(len(places(res)), 1)

    def test_the_area_is_the_texture_and_not_the_floor_inside_a_ring_of_it(self):
        ring = speckle(300, 300, 900, 306, 120) + speckle(300, 894, 900, 900, 120) + speckle(300, 300, 306, 900, 120) \
            + speckle(894, 300, 900, 900, 120)
        _got, res = check(ring, [stack(600, 600, 2.0)])
        self.assertEqual(crossed(res), [])
        _got, res = check(ring, [stack(600, 303, 2.0)])
        self.assertEqual(len(crossed(res)), 1)

    def test_a_sheet_with_unread_shapes_and_no_flags_never_reads_as_clean(self):
        _got, res = check(open_column(400, 400), [stack(900, 900, 2.0)])
        rows = C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc))
        out = C.route_payload(rows)
        self.assertEqual(out["summary"]["unread_lines"], [{"track": "t", "text": "S-202: 1 concrete area could not be read"}])
        self.assertIn("could not be read", " ".join(out["coverage"][0]["not_checked"]))
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(C.xlsx_bytes(out))).worksheets[0]
        top = [str(c.value) for row in ws.iter_rows(max_row=8) for c in row if c.value]
        self.assertTrue(any("S-202: 1 concrete area could not be read" in v for v in top), top)

    def test_the_listed_place_keeps_its_id_and_picture_on_the_way_out(self):
        _got, res = check(open_column(400, 400), [stack(410, 410, 2.0)])
        out = C.route_payload(C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc)))
        mine = [n for n in out["not_checked"] if n.get("crop")]
        self.assertEqual(len(mine), 1)
        self.assertTrue(mine[0]["id"])
        self.assertIn(NOT_READ, mine[0]["why"])

    def test_the_structure_pass_hands_the_shapes_on(self):
        from unittest import mock
        from lib import plan_structural as S
        out = {"t": {"rows": [], "summary": {"pairs": [{"s": "S-202", "a": "A-103", "level": "FLOOR_3",
               "s_sheet": dict(S3), "a_sheet": dict(A3), "registration": PAIR_REG, "elements": 0, "unassigned_tags": [],
               "unread_areas": [{"box": [1, 1, 30, 30], "cells": [[1, 1, 30, 30]], "pieces": 9}]}]}}}
        with mock.patch.object(S, "run_tracks", lambda tr, op: out):
            got = C.structure_pass([("t", [])], None, project_id="p", company_id=None)
        self.assertEqual(len(got["skips"]), 1)


class Property(unittest.TestCase):
    def test_every_pipe_that_crosses_concrete_has_an_outcome(self):
        """Random members, circles inside them, frames round them and columns drawn as open strokes; the truth (where
        the concrete is) comes from the generator."""
        rng = random.Random(1137)
        for case in range(80):
            d, concrete = [], []
            if rng.random() < 0.7:                 # decoys, anywhere: none of them is concrete
                d += floor_plate(160, 160, 1800, 1300)
                for _ in range(rng.randint(1, 3)):
                    d += note_box(rng.uniform(200, 1200), rng.uniform(200, 1100))
                    d += lettering(rng.uniform(200, 1500), rng.uniform(200, 1100))
                    d += stall(rng.uniform(200, 1500), rng.uniform(200, 900))
            for i in range(3):
                for j in range(2):
                    x, y = 200 + i * 500 + rng.uniform(0, 40), 200 + j * 500 + rng.uniform(0, 40)
                    kind = rng.choice(["column", "wall", "round", "open", "open_in_frame", "none"])
                    if kind == "none":
                        continue
                    if kind == "wall":
                        w, h = rng.uniform(96, 200), rng.uniform(8, 16)
                        d += wall(x, y, w, h, 200)
                    elif kind == "round":
                        w = h = rng.uniform(14, 40)
                        c = (x + w * PPI / 2, y + h * PPI / 2)
                        d += [circle_path(w, c=c)] + speckle(c[0] - w * .35 * PPI, c[1] - w * .35 * PPI,
                                                             c[0] + w * .35 * PPI, c[1] + w * .35 * PPI, 40)
                    elif kind == "column":
                        w, h = rng.uniform(14, 36), rng.uniform(14, 36)
                        d += [rect_path(x, y, x + w * PPI, y + h * PPI)] + speckle(x, y, x + w * PPI, y + h * PPI, 40)
                    else:
                        w = h = rng.uniform(14, 36)
                        d += open_column(x, y, w, 30)
                        if kind == "open_in_frame":
                            d.append(rect_path(x - 30, y - 30, x + rng.uniform(100, 300) * PPI, y + rng.uniform(100, 300) * PPI))
                    if kind in ("column", "wall", "open") and rng.random() < 0.5:
                        dia = rng.uniform(4, min(w, h) * 0.8) if min(w, h) * 0.8 > 4 else 4
                        d.append(circle_path(dia, c=(x + w * PPI / 2, y + h * PPI / 2)))
                    concrete.append((kind, x, y, x + w * PPI, y + h * PPI))
            pipes, want = [], []
            for n, (kind, x0, y0, x1, y1) in enumerate(concrete):
                # the middle half of the shape: truly in the concrete (a circle's corners are not)
                px = x0 + (x1 - x0) * rng.uniform(0.3, 0.7)
                py = y0 + (y1 - y0) * rng.uniform(0.3, 0.7)
                pipes.append(stack(px, py, 1.0, tag=f"R{n}"))
                want.append((f"R{n}", kind))
                pipes.append(run_pipe([(px - 80, py), (px + 80, py)], sheet=f"P-{n}00"))
                want.append((f"(P-{n}00)", kind))
            if not concrete:
                continue
            _got, res = check(d, pipes)
            seen = set()
            for f in res["flags"] + res["within_tolerance"]:
                for e in f["entries"]:
                    seen.add(e.get("tag"))
                    seen.add(f"({e.get('plumbing_sheet')})")
            for p in places(res):
                for label in p["crosses"]:
                    seen.update(t for t, _k in want if t in label.split() or label.endswith(t) or f" {t} " in label)
            missing = [(t, k) for t, k in want if t not in seen]
            self.assertEqual(missing, [], (case, concrete))

    def test_decoys_alone_give_nothing(self):
        rng = random.Random(7)
        for case in range(60):
            d = [rect_path(100, 100, 130, 140)] + speckle(100, 100, 130, 140, 30) + floor_plate(160, 160, 1800, 1300)
            pipes = []
            for n in range(4):
                x, y = rng.uniform(250, 1200), rng.uniform(250, 1000)
                d += rng.choice([note_box(x, y), lettering(x, y, 30), stall(x, y)])
                pipes += [stack(x + 20, y + 7, 2.0, tag=f"R{n}"), run_pipe([(x - 40, y + 7), (x + 200, y + 7)], f"P-{n}00")]
            _got, res = check(d, pipes)
            self.assertEqual(places(res), [], case)


class RoundColumnsAndParking(unittest.TestCase):
    def test_a_round_column_counts_in_the_parking_check_with_its_diameter(self):
        arch = {"ppi": PPI, "bodies": [], "stall_cells": [{"number": "1", "width_in": 108.0, "polygon": [],
                                                           "line_x": [100.0, 100.0 + 108 * PPI], "y": [100.0, 300.0]}]}
        got = read([circle_path(24, c=(100.0, 200.0))] + speckle(92, 192, 108, 208, 40))
        sp = VA.parking_spaces(arch, [VA.parking_outline(got["elements"][0]["polygon"], got["elements"][0]["attrs"])], PPI)
        self.assertEqual((sp[0]["arch_clear_in"], sp[0]["struct_clear_in"]), (108.0, 96.0))


if __name__ == "__main__":
    unittest.main()


class MemberOutlinesArriveAsDrawn(unittest.TestCase):
    """The structural sheet's outline reaches the architect plan moved, and nothing else: no point lost or reordered."""

    def test_each_member_on_the_plan_is_its_sheet_outline_moved_by_the_registration(self):
        from lib import plan_structural as S
        t, W = 12 * PPI, 200 * PPI
        u = [(400, 400), (400 + W, 400), (400 + W, 700), (400 + W - t, 700), (400 + W - t, 400 + t), (400 + t, 400 + t),
             (400 + t, 700), (400, 700)]
        drawn = {"rect": [(900, 400), (927, 400), (927, 454), (900, 454)],
                 "turned": [(1100.0, 400.0), (1125.38, 409.24), (1108.28, 456.22), (1082.9, 446.98)],
                 "u": u}
        d = [circle_path(24, c=(1300, 430))] + speckle(1291, 421, 1309, 439, 30)
        d += [_d([("l", p[i], p[(i + 1) % len(p)]) for i in range(len(p))]) for p in drawn.values()]
        d += speckle(901, 401, 926, 453, 30) + speckle(1094, 420, 1112, 445, 30)
        d += speckle(400, 400, 400 + W, 400 + t, 40) + speckle(400, 400, 400 + t, 700, 30) + speckle(400 + W - t, 400, 400 + W, 700, 30)
        got = read(d)
        self.assertGreaterEqual(len(got["elements"]), 6)
        corners = [(round(x), round(y)) for p in drawn.values() for x, y in p]
        for e in got["elements"]:
            a = S.to_arch(e["polygon"], {"usable": True, "dx": -378.83, "dy": 145.84})
            self.assertEqual(len(a), len(e["polygon"]))
            for (ax, ay), (sx, sy) in zip(a, e["polygon"]):
                self.assertAlmostEqual(ax, sx + 378.83, delta=0.02)
                self.assertAlmostEqual(ay, sy - 145.84, delta=0.02)
            if e["attrs"].get("shape") == "round":
                continue
            # and the sheet outline is the drawn one: its corners are drawn corners (a limb of a U also meets the web)
            near = sum(1 for x, y in e["polygon"] if any(abs(x - cx) <= 1.5 or abs(y - cy) <= 1.5 for cx, cy in corners))
            self.assertEqual(near, len(e["polygon"]), e)

    def test_a_rectangle_drawn_as_two_triangles_is_two_triangles_not_a_lost_point(self):
        """A text mask: one path, two triangles that share a diagonal. The reader reports what is drawn."""
        a, b, c, e_ = (200.0, 200.0), (610.0, 200.0), (610.0, 218.0), (200.0, 218.0)
        path = _d([("l", a, e_), ("l", e_, b), ("l", b, a), ("l", e_, b), ("l", b, c), ("l", c, e_)], width=0.3)
        runs = SC._closed_runs(path)
        self.assertEqual([len(r["vertices"]) for r in runs], [3, 3])


def dash(cx, cy, deg, length=6.8, thick=1.14):
    """One dash: a dark filled sliver."""
    a = math.radians(deg)
    u, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    pts = [(cx + u[0] * s * length / 2 + n[0] * t * thick / 2, cy + u[1] * s * length / 2 + n[1] * t * thick / 2)
           for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    d = _d([("l", pts[i], pts[(i + 1) % 4]) for i in range(4)], width=0.0)
    d["filled"] = True
    return d


def dashed_line(x, y, deg, n=26, step=10.1):
    a = math.radians(deg)
    return [dash(x + math.cos(a) * step * k, y + math.sin(a) * step * k, deg) for k in range(n)]


class ASkewedDashedPairIsReadAtItsOwnAngle(unittest.TestCase):

    def test_a_pair_a_little_off_the_sheet_axis_is_not_dragged_onto_it(self):
        # the sheet has dashes at many angles between the pair's and the axis (a chain of neighbours, each within 0.8 deg)
        others = [dash(1500 + 12 * i, 200, deg) for i, deg in enumerate((88.7, 89.3, 90.0, 90.0, 90.0, 90.0, 90.0, 90.0))]
        for k in range(12):
            others += [dash(1500 + 12 * k, 400, 90.0)]
        deg = 88.1
        pair = dashed_line(457.0, 1282.0, deg) + dashed_line(484.0, 1282.0, deg)
        chains = [c for c in SC._chains(SC._dash_pieces(FakePage(others + pair))) if c["a"][0] < 600]
        self.assertEqual(len(chains), 2)
        for c in chains:
            self.assertAlmostEqual(c["theta"], deg, delta=0.15)
            want = 457.0 if c["a"][0] < 475 else 484.0
            for end in (c["a"], c["b"]):
                x = want + (end[1] - 1282.0) / math.tan(math.radians(deg))
                self.assertAlmostEqual(end[0], x, delta=0.3)
