"""Concrete the reader cannot read is never silent, and a circle never replaces the concrete it stands in (independent
review of the concrete reader). A riser or run that truly crosses concrete ends as a flag, within tolerance, or "not
checked" by name. All drawings are synthetic (the repo is public)."""
from __future__ import annotations

import io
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
         "registration": PAIR_REG, "viewport": got["viewport"], "skipped": got["skipped"]}]}}})
    res = C.check_gated(rows, list(plumbing), PAGES, scales=SCALES, skips=skips)
    return got, res


def places(res):
    return [n for n in res["not_checked"] if n.get("what") == "concrete not read"]


def run_pipe(points, sheet="P-103"):
    segs = [[points[i][0], points[i][1], points[i + 1][0], points[i + 1][1], "sanitary"] for i in range(len(points) - 1)]
    return {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": sheet,
            "a_sheet": dict(A3), "segments": segs, "segments_p": [], "systems": {}, "registration": dict(REG)}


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

    def test_a_square_column_with_a_circle_inside_stays_the_column(self):
        c = (500.0, 500.0)
        d = [rect_path(c[0] - 12 * PPI, c[1] - 12 * PPI, c[0] + 12 * PPI, c[1] + 12 * PPI), circle_path(8, c=c)]
        got = read(d + speckle(c[0] - 12 * PPI, c[1] - 12 * PPI, c[0] + 12 * PPI, c[1] + 12 * PPI, 200))
        self.assertEqual([(e["element"], e["attrs"].get("shape"), e["attrs"]["length_in"]) for e in got["elements"]],
                         [("column", None, 24.0)])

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
        self.assertEqual(places(res), [])
        self.assertEqual(res["summary"]["unread_sheets"], [{"track": "t", "sheet": "S-202", "count": 1}])

    def test_a_sheet_with_unread_shapes_and_no_flags_never_reads_as_clean(self):
        _got, res = check(open_column(400, 400), [stack(900, 900, 2.0)])
        rows = C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc))
        out = C.route_payload(rows)
        self.assertEqual(out["summary"]["unread_lines"], [{"track": "t", "text": "S-202: 1 concrete shape could not be read"}])
        self.assertIn("could not be read", " ".join(out["coverage"][0]["not_checked"]))
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(C.xlsx_bytes(out))).worksheets[0]
        top = [str(c.value) for row in ws.iter_rows(max_row=8) for c in row if c.value]
        self.assertTrue(any("S-202: 1 concrete shape could not be read" in v for v in top), top)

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
               "skipped": [{"box": [1, 1, 30, 30]}]}]}}}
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


class RoundColumnsAndParking(unittest.TestCase):
    def test_a_round_column_counts_in_the_parking_check_with_its_diameter(self):
        arch = {"ppi": PPI, "bodies": [], "stall_cells": [{"number": "1", "width_in": 108.0, "polygon": [],
                                                           "line_x": [100.0, 100.0 + 108 * PPI], "y": [100.0, 300.0]}]}
        got = read([circle_path(24, c=(100.0, 200.0))] + speckle(92, 192, 108, 208, 40))
        sp = VA.parking_spaces(arch, [VA.parking_outline(got["elements"][0]["polygon"], got["elements"][0]["attrs"])], PPI)
        self.assertEqual((sp[0]["arch_clear_in"], sp[0]["struct_clear_in"]), (108.0, 96.0))


if __name__ == "__main__":
    unittest.main()
