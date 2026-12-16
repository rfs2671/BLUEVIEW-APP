"""trace_leaders is bounded: a dense drawing whose strokes carry no layer names
refuses its leader (with a plain reason) instead of walking every path through
the linework forever.

Production hang, 2026-12: a layerless drawing set's PLAN sheet held the glyph
pass's worker at one core for 7+ hours inside trace_leaders. Every stroke had
layer "", so the `layer` filter separated nothing, and the depth-first walk
(no visited set) enumerated every simple path through the lattice of strokes.

The cap is a COUNT of path extensions (LEADER_MAX_EXPANSIONS), never a clock,
so a sheet gives the same answer on every run.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import (   # noqa: E402
    R, _Page, _line, _sheet_with_one_stack, _tag)

BACKEND = str(Path(__file__).resolve().parents[1])
#: seconds the lattice may take. After the fix it takes well under one; on the
#: unbounded walk it does not finish at all.
GUARD_S = 30


def _lattice(layer, n=11, step=6.0, x0=430.0, y0=382.0):
    """An n x n lattice of strokes, the leader's first run joining its corner."""
    out = []
    for i in range(n):
        for j in range(n):
            x, y = x0 + i * step, y0 + j * step
            if i + 1 < n:
                out.append(_line((x, y), (x + step, y), layer))
            if j + 1 < n:
                out.append(_line((x, y), (x, y + step), layer))
    cx, cy = 400.0, 400.0
    out.append(_line((cx + R + 1.0, cy), (x0, y0 + 18.0), layer))      # the tag's leader
    return out


def _dense_page(layer):
    return _Page(_tag(400, 400, layer=layer) + _lattice(layer))


# The same sheet, built in a child process, so a hang is a timeout and not a
# frozen test run.
_CHILD = textwrap.dedent("""
    import sys, json, time
    sys.path.insert(0, {backend!r})
    from tests.test_stacks_leader_search_is_bounded import _dense_page
    from lib import plan_stacks as PS
    t0 = time.time()
    got = PS.locate(_dense_page({layer!r}))
    (t,) = got["tags"]
    print(json.dumps({{"leaders": len(t["leaders"]), "refused": t.get("leader_refused"),
                       "seconds": time.time() - t0}}))
""")


def _run_child(layer):
    import json
    env = dict(os.environ, PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-c", _CHILD.format(backend=BACKEND, layer=layer)],
                       capture_output=True, text=True, timeout=GUARD_S, env=env, cwd=BACKEND)
    if r.returncode:
        raise AssertionError(r.stderr[-800:])
    return json.loads(r.stdout.strip().splitlines()[-1])


class DenseLayerlessSheet(unittest.TestCase):

    def test_a_dense_layerless_sheet_finishes_and_refuses_the_leader(self):
        try:
            got = _run_child("")
        except subprocess.TimeoutExpired:
            self.fail(f"trace_leaders did not finish in {GUARD_S}s on a dense layerless sheet")
        self.assertEqual(got["leaders"], 0)
        self.assertIn("runs into too many other lines to follow", got["refused"])
        self.assertIn("no layer names", got["refused"])
        self.assertLess(got["seconds"], GUARD_S)

    def test_the_same_lattice_on_a_named_layer_is_refused_without_the_layer_remark(self):
        try:
            got = _run_child("P-LEADER")
        except subprocess.TimeoutExpired:
            self.fail(f"trace_leaders did not finish in {GUARD_S}s on a dense sheet")
        self.assertEqual(got["leaders"], 0)
        self.assertIn("runs into too many other lines to follow", got["refused"])
        self.assertNotIn("no layer names", got["refused"])


class NormalLeader(unittest.TestCase):

    def test_a_normal_leader_still_reaches_the_same_stack_and_is_not_refused(self):
        from lib import plan_stacks as PS
        page, pc = _sheet_with_one_stack()
        (t,) = PS.locate(page)["tags"]
        (ld,) = t["leaders"]
        self.assertAlmostEqual(ld["tip"][0], pc[0] - 2.25, places=2)
        self.assertAlmostEqual(ld["tip"][1], pc[1], places=2)
        self.assertAlmostEqual(ld["stack"]["x"], pc[0], places=1)
        self.assertIsNone(t.get("leader_refused"))
        self.assertLess(t["leader_expansions"], 20)

    def test_the_cap_is_far_above_what_a_real_leader_needs(self):
        from lib import plan_stacks as PS
        self.assertGreaterEqual(PS.LEADER_MAX_EXPANSIONS, 1000)


class TheRefusalIsAPlainRow(unittest.TestCase):

    def test_the_row_says_why_there_is_no_leader(self):
        # a child process again: on the unbounded walk this sheet never finishes
        code = textwrap.dedent("""
            import sys, json
            sys.path.insert(0, %r)
            from tests.test_stacks_leader_search_is_bounded import _dense_page
            from lib import plan_stacks as PS
            got = PS.locate(_dense_page("P-LEADER"))
            rows = PS.stack_rows("filed", {"sheet_number": "P-301.00"}, None, got["tags"],
                                 None, False, [], refused="no arch")
            print(json.dumps([{"status": r["status"], "reason": r["reason"]} for r in rows]))
        """) % BACKEND
        try:
            r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                               timeout=GUARD_S, env=dict(os.environ, PYTHONUTF8="1"), cwd=BACKEND)
        except subprocess.TimeoutExpired:
            self.fail(f"trace_leaders did not finish in {GUARD_S}s")
        import json
        (row,) = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(row["status"], "no_leader")
        self.assertEqual(row["reason"], "the leader line runs into too many other lines to follow")

    def test_a_lower_cap_refuses_a_small_sheet_and_the_count_is_the_cap(self):
        from lib import plan_stacks as PS
        old = PS.LEADER_MAX_EXPANSIONS
        PS.LEADER_MAX_EXPANSIONS = 0
        try:
            page, _pc = _sheet_with_one_stack()
            (t,) = PS.locate(page)["tags"]
        finally:
            PS.LEADER_MAX_EXPANSIONS = old
        self.assertEqual(t["leaders"], [])
        self.assertIn("too many other lines", t["leader_refused"])


class SegmentIndex(unittest.TestCase):

    def test_the_grid_returns_every_segment_the_scan_would_and_in_scan_order(self):
        from lib import plan_stacks as PS

        class S:
            pass
        rnd = random.Random(7)
        s = S()
        s.segs = [((rnd.uniform(0, 40), rnd.uniform(0, 40)), (rnd.uniform(0, 40), rnd.uniform(0, 40)), "")
                  for _ in range(400)]
        # endpoints exactly JOIN_PT away on and across a cell edge
        s.segs += [((1.2, 5.0), (9.0, 9.0), ""), ((1.2 + PS.JOIN_PT, 5.0), (30.0, 3.0), ""),
                   ((2.4 - 1e-9, 7.0), (3.0, 3.0), ""), ((2.4 + PS.JOIN_PT, 7.0), (3.0, 3.0), "")]
        grid = PS._seg_grid(s)
        for _ in range(300):
            e = (rnd.uniform(-1, 41), rnd.uniform(-1, 41))
            want = [j for j, (p, q, _l) in enumerate(s.segs) if PS._near(p, e) or PS._near(q, e)]
            got = PS._segs_near(grid, e)
            self.assertTrue(set(want) <= set(got))
            self.assertEqual(got, sorted(got))
        for e in ((1.2, 5.0), (2.4, 7.0), (1.2 + PS.JOIN_PT, 5.0)):
            want = [j for j, (p, q, _l) in enumerate(s.segs) if PS._near(p, e) or PS._near(q, e)]
            self.assertTrue(set(want) <= set(PS._segs_near(grid, e)))


if __name__ == "__main__":
    unittest.main()
