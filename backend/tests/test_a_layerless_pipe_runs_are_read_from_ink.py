"""PIPE RUNS ON A SHEET WITH NO LAYER NAMES ARE READ FROM THE INK (lane CLASH_PIPES, 2026-12-21).

Baily P-301 draws its horizontal pipe as heavy black lines labelled in real text
("CW (CLG.)", "S (CLG.)", "G (CLG.)"). No layer names, so none of it was stored and clash could
not check it. lib.plan_stacks_runs reads: the pen of the sheet's own pipe circles, dash-dot pieces
of one line as one run, the system from the label ONLY, and nothing that is a leader, a closed
outline (the detention tank), a symbol or a pipe that touches no labelled pipe.

Synthetic drawings only; reached through `_ps()`-style imports of the new module, so a tree
without it fails by import.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests.test_a_stack_is_the_pipe_its_tag_points_at import _line, _rect   # noqa: E402

BLACK, PEN = (0, 0, 0), 1.86


def _pen(a, b, width=PEN):
    d = _line(a, b, "")
    d.update(colour=BLACK, width=width, filled=False, layer="")
    return d


def _dashes(y, x0, x1, dash=54.0, gap=6.8):
    out, x = [], x0
    while x + dash <= x1:
        out.append(_pen((x, y), (x + dash, y)))
        x += dash + gap
    return out


def _symbols():
    return [{"x": 10.0, "y": 10.0, "r": 2.25, "layer": "~000000", "width": PEN}]


def _runs(drawings, words=()):
    from lib.plan_stacks_runs import pipe_runs
    return pipe_runs(drawings, list(words), _symbols(), 5000.0)


def _label(system, x, y):
    return [(system, x - 12, y), ("(CLG.)", x, y)]


class Runs(unittest.TestCase):

    def test_a_dash_dot_line_is_one_run_and_its_label_names_the_system(self):
        got = _runs(_dashes(100.0, 0, 400), _label("CW", 150, 94))
        (r,) = got["runs"]
        self.assertEqual(r["system"], "cold water")
        self.assertGreaterEqual(r["length_pt"], 300)
        self.assertEqual({l[2] for l in got["segs"]}, {"run:cold water#0"})

    def test_a_run_with_no_label_in_a_group_with_no_label_is_not_stored(self):
        got = _runs(_dashes(100.0, 0, 400))
        self.assertEqual(got["runs"], [])

    def test_a_branch_that_joins_a_labelled_run_is_stored_with_no_system(self):
        d = _dashes(100.0, 0, 400) + [_pen((200.0, 100.0), (200.0, 180.0))]
        got = _runs(d, _label("S", 150, 94))
        systems = sorted(str(r["system"]) for r in got["runs"])
        self.assertIn("None", systems)
        none = [r for r in got["runs"] if r["system"] is None][0]
        self.assertIn("no label on this run", none["system_why"])

    def test_a_bend_carries_the_system_through(self):
        d = [_pen((0.0, 100.0), (200.0, 100.0)), _pen((200.0, 100.0), (200.0, 300.0))]
        got = _runs(d, _label("G", 100, 94))
        (r,) = got["runs"]
        self.assertEqual(r["system"], "gas")
        self.assertEqual(r["pieces"], 2)

    def test_a_leader_pen_is_not_a_pipe(self):
        d = _dashes(100.0, 0, 400) + [_pen((0.0, 150.0), (300.0, 150.0), width=0.734)]
        got = _runs(d, _label("CW", 150, 94))
        self.assertEqual(len(got["runs"]), 1)

    def test_a_closed_outline_is_not_a_pipe(self):
        tank = [_pen((0, 0), (100, 0)), _pen((100, 0), (100, 100)), _pen((100, 100), (0, 100)),
                _pen((0, 100), (0, 0))]
        got = _runs(tank + _dashes(300.0, 0, 400), _label("CW", 150, 294))
        self.assertEqual(len(got["runs"]), 1)
        self.assertGreater(got["runs"][0]["bbox"][1], 250)

    def test_a_short_symbol_is_not_a_pipe(self):
        d = _dashes(100.0, 0, 400) + [_pen((250.0, 100.0), (250.0, 112.0))]
        got = _runs(d, _label("CW", 150, 94))
        self.assertTrue(all(r["length_pt"] >= 30 for r in got["runs"]))

    def test_two_labels_of_different_systems_on_one_run_leave_it_null(self):
        got = _runs(_dashes(100.0, 0, 800), _label("CW", 150, 94) + _label("S", 600, 94))
        (r,) = got["runs"]
        self.assertIsNone(r["system"])
        self.assertIn("one run", r["system_why"])

    def test_a_label_between_two_runs_names_neither(self):
        d = [_pen((0, 100), (400, 100)), _pen((0, 108.0), (400, 108.0))]
        got = _runs(d, _label("CW", 150, 104))
        self.assertTrue(all(r["system"] is None for r in got["runs"]))
        self.assertTrue(got["labels_unattached"])

    def test_a_label_between_two_runs_goes_to_the_one_not_already_another_system(self):
        d = [_pen((0, 100), (400, 100)), _pen((0, 108.0), (400, 108.0))]
        words = _label("CW", 150, 104.0) + _label("G", 300, 98.5)
        got = _runs(d, words)
        by = {tuple(r["bbox"][1::2]): r["system"] for r in got["runs"]}
        self.assertEqual(by[(100.0, 100.0)], "gas")
        self.assertEqual(by[(108.0, 108.0)], "cold water")

    def test_a_label_far_from_any_run_is_unattached(self):
        got = _runs(_dashes(100.0, 0, 400), _label("CW", 150, 300))
        self.assertEqual(got["runs"], [])
        self.assertTrue(got["labels_unattached"])

    def test_the_system_is_read_by_the_existing_row_formatter(self):
        from lib.plan_stacks import layer_system
        self.assertEqual(layer_system("run:cold water#3"), "cold water")
        self.assertIsNone(layer_system("run:#4"))
        self.assertIsNone(layer_system("A-WALL"))


class ThroughLocateAndTheRow(unittest.TestCase):

    def test_the_runs_reach_the_pipe_segments_row_in_both_frames(self):
        from tests.test_a_layerless_riser_is_followed_by_ink import _row_sheet, _note_words, TAG
        from tests.test_a_stack_is_the_pipe_its_tag_points_at import _ps
        PS = _ps("locate", "pipe_segment_row")
        page, _c = _row_sheet(words=_note_words(*TAG, ["CW UP", "S UP", "V RISE", "HW UP"]) + _label("ST", 150, 794),
                              lattice=False)
        page.drawings += _dashes(800.0, 0, 400)
        got = PS.locate(page)
        self.assertTrue(got["pipe_segments"])
        row = PS.pipe_segment_row("filed", {"sheet_number": "P-301.00"}, {"sheet_number": "A-101.00"},
                                  got["pipe_segments"], {"dx": 5.0, "dy": -3.0}, True, [],
                                  curves=got["pipe_curves"], runs=got["pipe_runs"])
        self.assertEqual(row["systems"], {"storm": len(got["pipe_segments"])})
        a = row["segments"][0]
        p_ = row["segments_p"][0]
        self.assertAlmostEqual(p_[0] - 5.0, a[0], places=1)
        self.assertEqual(a[4], "storm")
        self.assertEqual(row["runs"][0]["system"], "storm")


if __name__ == "__main__":
    unittest.main()
