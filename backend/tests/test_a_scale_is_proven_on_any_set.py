"""A drawing's scale, on any architect's set (2026-12-23, walls on any set, step 5).

What this guards, each from a reading that went wrong on the new sets:

  * layered sets A and B draw each dimension's ends as a FILLED SLASH: two parallel edges, 0.72 pt either
    side of the point the tick marks. The reader took the outermost crossing, so every dimension measured
    1.44 pt long: +1.2% on a typical plan dimension, inside the old 3% window, so a wrong scale verified.
    The end is where the extension line crosses, or the middle of the tick.
  * A window of 3% accepted a plot 2-3% off its note: up to 3 ft over 100 ft of wall. It is 0.5%.
  * Layered set A's plans print their scale only in the title block's SCALE field. It is accepted only on a sheet with
    ONE dimensioned plan, only when that plan's dimensions back it, and "AS NOTED" is no scale.
  * With no note at all, the dimensions alone prove a scale only when 20 agree with ONE standard scale within
    0.5%, print 5 values, run both ways on the sheet, put their middle within 0.5% of it, and no other standard
    scale holds a cluster of its own.

Every sheet here is GENERATED (tests/_generated_plan_set.py) with its truth: the scale it is drawn at. The
property: no viewport verifies at a scale more than 0.5% from the one its plan is drawn at, whatever the
terminator, layer, label or plot error.

WRITTEN TO FAIL BY ASSERTION ON A TREE WITHOUT THE CHANGE: each test reaches lib.plan_scale through `_ps()`,
which turns a missing name into an AssertionError.
"""

from __future__ import annotations

import importlib
import os
import random
import sys
import unittest
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from tests import _generated_plan_set as gen  # noqa: E402

QUARTER = 1.5
EIGHTH = 0.75
#: THE REQUIREMENT, not the module's constant: a verified scale is within half a percent of the one drawn
WANT_TOL = 0.005


def _ps(*names):
    try:
        mod = importlib.import_module("lib.plan_scale")
    except ImportError as e:
        raise AssertionError(f"lib.plan_scale is not importable: {e}")
    for n in names:
        assert hasattr(mod, n), f"lib.plan_scale has no {n}"
    return mod


def _measure(pg, word_text):
    ps = _ps("measure_dimension", "_segments", "_axis_pieces")
    S, lay = ps._segments(pg)
    pieces = {True: ps._axis_pieces(S, True), False: ps._axis_pieces(S, False)}
    box = next(b for b in pg.directed_word_boxes if b[0] == word_text)
    return ps.measure_dimension(box, S, lay, pieces)


# ── where a dimension's ends are ────────────────────────────────────────────

class TheEndIsWhereTheTerminatorMarks(unittest.TestCase):

    def _one(self, style, extension, horizontal=True, drawn=222.0, layer="A-Anno-Dims"):
        pg = gen.FakePage()
        gen.dimension(pg, layer, style, (400.0, 600.0), drawn, horizontal, "12'-4\"", extension)
        return _measure(pg, "12'-4\"")

    def test_a_filled_slash_with_an_extension_line_measures_exactly(self):
        # layered set B A-101: 12'-4" drawn 222.0 pt at 1/4"; read as 223.41 pt before
        for horizontal in (True, False):
            got, why = self._one("filled_slash", True, horizontal)
            self.assertIsNotNone(got, why)
            self.assertAlmostEqual(got, 222.0, delta=0.05, msg=f"horizontal={horizontal}")

    def test_a_filled_slash_alone_is_read_at_its_middle(self):
        for horizontal in (True, False):
            got, why = self._one("filled_slash", False, horizontal)
            self.assertIsNotNone(got, why)
            self.assertAlmostEqual(got, 222.0, delta=0.05, msg=f"horizontal={horizontal}")

    def test_a_single_slash_and_an_arrow_are_unchanged(self):
        for style in ("slash", "arrow"):
            for ext in (True, False):
                got, why = self._one(style, ext)
                self.assertIsNotNone(got, (style, ext, why))
                self.assertAlmostEqual(got, 222.0, delta=0.05, msg=(style, ext))

    def test_a_chain_reads_each_dimension_to_its_shared_tick(self):
        pg = gen.FakePage()
        gen.dimension(pg, "DIM", "filled_slash", (400.0, 600.0), 150.0, True, "8'-4\"", False)
        gen.dimension(pg, "DIM", "filled_slash", (550.0, 600.0), 90.0, True, "5'-0\"", False)
        for text, want in (("8'-4\"", 150.0), ("5'-0\"", 90.0)):
            got, why = _measure(pg, text)
            self.assertIsNotNone(got, why)
            self.assertAlmostEqual(got, want, delta=0.05, msg=text)


# ── the window ─────────────────────────────────────────────────────────────

def _dims(implied, inches=None, horizontal=None):
    ps = _ps("Dimension")
    vals = (96.0, 120.0, 36.0, 48.0, 60.0, 72.0, 84.0, 108.0, 132.0, 144.0, 156.0, 168.0)
    out = []
    for i, v in enumerate(implied):
        n = inches[i] if inches is not None else vals[i % len(vals)]
        h = (i % 2 == 0) if horizontal is None else horizontal
        out.append(ps.Dimension(text=f"{int(n)}\"", inches=n, bbox=(0, 0, 1, 1), measured_pt=v * n, horizontal=h))
    return out


def _note(pt_per_in, text="note"):
    ps = _ps("ScaleNote")
    return ps.ScaleNote(text=text, bbox=(0, 0, 1, 1), pt_per_in=pt_per_in,
                        ratio=72 / pt_per_in if pt_per_in else None, nts=pt_per_in is None)


class TheWindowIsHalfAPercent(unittest.TestCase):

    def test_the_window_is_half_a_percent(self):
        ps = _ps("AGREE_TOL")
        self.assertAlmostEqual(ps.AGREE_TOL, 0.005)

    def test_a_plot_one_percent_off_its_note_is_refused(self):
        ps = _ps("verify", "AGREE_TOL")
        for off in (0.01, -0.01, 0.02, 0.029):
            ok, n, why = ps.verify(_note(QUARTER), _dims([QUARTER * (1 + off)] * 10))
            self.assertFalse(ok, f"{off:+.1%}: {why}")
            self.assertEqual(n, 0)

    def test_a_plot_on_its_note_verifies(self):
        ps = _ps("verify", "AGREE_TOL")
        ok, n, why = ps.verify(_note(QUARTER), _dims([QUARTER * 1.002] * 4 + [QUARTER * 0.997] * 2))
        self.assertTrue(ok, why)
        self.assertEqual(n, 6)

    def test_a_borrow_keeps_its_own_bound(self):
        ps = _ps("BORROW_BOUND_TOL", "RIVAL_TOL")
        self.assertAlmostEqual(ps.BORROW_BOUND_TOL, 0.03)
        self.assertAlmostEqual(ps.RIVAL_TOL, 0.03)


# ── no note: the dimensions alone ──────────────────────────────────────────

class TheDimensionsAloneProveAScaleOnlyWhenEveryConditionHolds(unittest.TestCase):

    def _many(self, ppi, n=24, values=None, horizontal=None):
        vals = values or [36.0 + 12 * i for i in range(n)]
        return _dims([ppi] * n, inches=[vals[i % len(vals)] for i in range(n)], horizontal=horizontal)

    def test_twenty_four_dimensions_both_ways_prove_a_quarter(self):
        ps = _ps("dims_only_scale")
        ppi, n, why = ps.dims_only_scale(self._many(QUARTER))
        self.assertEqual(ppi, QUARTER, why)
        self.assertEqual(n, 24)

    def test_nineteen_are_not_enough(self):
        ps = _ps("dims_only_scale")
        ppi, _n, why = ps.dims_only_scale(self._many(QUARTER, n=19))
        self.assertIsNone(ppi)
        self.assertIn("20 needed", why)

    def test_four_values_are_not_enough(self):
        ps = _ps("dims_only_scale")
        ppi, _n, why = ps.dims_only_scale(self._many(QUARTER, n=24, values=[36.0, 48.0, 60.0, 72.0]))
        self.assertIsNone(ppi)
        self.assertIn("5 needed", why)

    def test_one_direction_is_not_enough(self):
        ps = _ps("dims_only_scale")
        ppi, _n, why = ps.dims_only_scale(self._many(QUARTER, horizontal=True))
        self.assertIsNone(ppi)
        self.assertIn("each way", why)

    def test_a_middle_off_the_scale_is_refused(self):
        # 22 dimensions 0.4% long and 30 more 1.5% long: the tail agrees, the middle does not
        ps = _ps("dims_only_scale")
        dims = self._many(QUARTER * 1.004, n=22) + self._many(QUARTER * 1.015, n=30)
        ppi, _n, why = ps.dims_only_scale(dims)
        self.assertIsNone(ppi)
        self.assertIn("middle", why)

    def test_a_second_scale_with_a_cluster_refuses(self):
        ps = _ps("dims_only_scale")
        dims = self._many(QUARTER) + self._many(EIGHTH, n=4)
        ppi, _n, why = ps.dims_only_scale(dims)
        self.assertIsNone(ppi)
        self.assertIn("as well", why)

    def test_an_off_standard_plot_proves_nothing(self):
        ps = _ps("dims_only_scale")
        ppi, _n, _why = ps.dims_only_scale(self._many(QUARTER * 1.02))
        self.assertIsNone(ppi)


# ── whole sheets ───────────────────────────────────────────────────────────

class _Sheets(unittest.TestCase):

    def read(self, case):
        ps = _ps("read_sheet", "dims_only_scale")
        return ps.read_sheet(case.page)

    def plan(self, sheet):
        ok = [v for v in sheet.viewports if v.dimensions]
        self.assertEqual(len(ok), 1, [(v.title, v.refusal, len(v.dimensions)) for v in sheet.viewports])
        return ok[0]


class TheTitleBlockScaleGovernsASinglePlanSheet(_Sheets):

    def test_a_title_block_quarter_backed_by_the_plan_verifies(self):
        case = gen.scale_sheet(random.Random(1), paper=Fraction(1, 4), plot_error=0.0, where="title block",
                               n_dims=12, style="filled_slash", extension=True)
        v = self.plan(self.read(case))
        self.assertTrue(v.verified, v.refusal)
        self.assertEqual(v.scale_from, "title block")
        self.assertAlmostEqual(v.pt_per_in, QUARTER)
        self.assertEqual(v.scale_text, "1/4\" = 1'-0\"")
        self.assertEqual(v.title, "", "the line above the SCALE field is the title block's, not the drawing's name")

    def test_a_title_block_note_the_plan_contradicts_is_refused(self):
        case = gen.scale_sheet(random.Random(2), paper=Fraction(1, 4), plot_error=0.015, where="title block",
                               n_dims=12, style="slash", extension=True)
        v = self.plan(self.read(case))
        self.assertFalse(v.verified)
        self.assertIsNone(v.pt_per_in)
        self.assertIn("title block", v.refusal)

    def test_as_noted_is_not_a_scale(self):
        case = gen.scale_sheet(random.Random(3), paper=Fraction(1, 4), plot_error=0.0, where="as noted",
                               n_dims=12, style="slash", extension=True)
        v = self.plan(self.read(case))
        self.assertFalse(v.verified, "12 dimensions are not enough to prove a scale with no note")
        self.assertIsNone(v.pt_per_in)

    def test_a_sheet_with_two_dimensioned_plans_does_not_take_the_title_block_scale(self):
        case = gen.scale_sheet(random.Random(4), paper=Fraction(1, 4), plot_error=0.0, where="title block",
                               n_dims=12, style="slash", extension=True)
        # a second plan, far right of the first, with its own dimensions at 1/8"
        pg = case.page
        pg.poly("A-WALL", [(1900, 1100), (2200, 1100), (2200, 1500), (1900, 1500)])
        for i, real in enumerate((120.0, 96.0, 144.0, 60.0)):
            gen.dimension(pg, "DIM", "slash", (1900.0 + 0 * i, 1080.0 - 26 * i), real * EIGHTH, True,
                          gen.printed(real), True)
        sheet = self.read(case)
        dimd = [v for v in sheet.viewports if v.dimensions]
        self.assertEqual(len(dimd), 2, [(v.title, v.refusal) for v in sheet.viewports])
        for v in dimd:
            self.assertNotEqual(v.scale_from, "title block", v.refusal)


class TheDimensionsAloneOnAWholeSheet(_Sheets):

    def test_forty_dimensions_both_ways_with_no_note_prove_the_quarter(self):
        case = gen.scale_sheet(random.Random(5), paper=Fraction(1, 4), plot_error=0.0, where="none",
                               n_dims=40, style="filled_slash", extension=False)
        v = self.plan(self.read(case))
        self.assertTrue(v.verified, v.refusal)
        self.assertEqual(v.scale_from, "dimensions")
        self.assertAlmostEqual(v.pt_per_in, QUARTER)
        self.assertEqual(v.scale_text, "1/4\" = 1'-0\"")
        self.assertIsNone(v.note)


class NoViewportEverVerifiesAtTheWrongScale(_Sheets):
    """The property, over generated sheets: random scale, plot error, terminator, layer, label, count."""

    N = 120

    def test_never_a_wrong_verified_scale(self):
        ps = _ps("read_sheet")
        rng = random.Random(20261223)
        verified = 0
        for i in range(self.N):
            case = gen.scale_sheet(rng)
            sheet = ps.read_sheet(case.page)
            for v in sheet.viewports:
                if not (v.verified or v.borrowed):
                    continue
                verified += 1
                err = v.pt_per_in / case.drawn_pt_per_in - 1
                self.assertLessEqual(abs(err), WANT_TOL,
                                     f"case {i}: {case.where}, drawn at {case.drawn_pt_per_in:.4f}, verified "
                                     f"{v.pt_per_in:.4f} ({getattr(v, 'scale_from', 'title bar')}) on {case.n_dims} dimensions")
        # the property must have been exercised, not passed vacuously
        self.assertGreater(verified, 15, f"only {verified} viewports verified in {self.N} sheets")

    def test_every_refused_viewport_says_why(self):
        # RULED 2026-12-23: a view that loses its scale says why, never only a missing number
        ps = _ps("read_sheet")
        rng = random.Random(20261223)
        refused = 0
        for i in range(self.N // 2):
            case = gen.scale_sheet(rng)
            for v in ps.read_sheet(case.page).viewports:
                if v.verified or v.borrowed:
                    continue
                refused += 1
                self.assertIsNone(v.pt_per_in)
                self.assertTrue((v.refusal or "").strip(), f"case {i}: refused with no reason")
        self.assertGreater(refused, 15)


class TheSheetsThatFoundTheMiddleRule(_Sheets):
    """FIXED CASES, from the generated-set run that found MIDDLE_TOL (seed 99, sheets 210 and 2067): with the middle
    allowed 0.5% they verified 0.53% and 0.51% off the scale they are drawn at. The generator draws them the same way
    for as long as tests/_generated_plan_set.py is unchanged; a change there must re-find them."""

    SEED, CASES = 99, (210, 2067)

    def test_neither_verifies_off_its_drawn_scale(self):
        ps = _ps("read_sheet", "MIDDLE_TOL")
        rng = random.Random(self.SEED)
        found = {}
        for i in range(max(self.CASES) + 1):
            case = gen.scale_sheet(rng)
            if i in self.CASES:
                found[i] = case
        for i, case in found.items():
            off = case.note_pt_per_in / case.drawn_pt_per_in - 1 if case.note_pt_per_in else None
            self.assertIsNotNone(off, f"sheet {i} is no longer a labelled sheet: the generator changed")
            self.assertGreater(abs(off), WANT_TOL, f"sheet {i} is no longer drawn off its note: the generator changed")
            for v in ps.read_sheet(case.page).viewports:
                if v.verified:
                    self.assertLessEqual(abs(v.pt_per_in / case.drawn_pt_per_in - 1), WANT_TOL,
                                         f"sheet {i}: {case.where} verified {v.pt_per_in} drawn {case.drawn_pt_per_in}")


if __name__ == "__main__":
    unittest.main()
