"""ONE SET OF COLUMN ENTITIES PER FLOOR (ruling 2026-12-22, review of 370d3691: P1-4, P1-5, P1-7, P2s; P1-6 architect half).
lib.plan_column_proof.decide / structure_by_page, lib.plan_column_questions, lib.plan_takeoff_trades. Synthetic rows only.

  Every measured column and every outline the structural reader skipped is resolved to an ENTITY by overlap before
  anything is counted or asked:
    an outline that overlaps a measured column IS that column: never asked, never counted again;
    outlines that overlap each other are ONE entity and ONE question;
    an L-shape's parts with the same outline_group are ONE column, with the perimeter of the joined outline.
  The only size exclusion is a long side over 60 in (no "twice the largest column" limit); "neither a column nor a wall"
  is not a reason to leave an outline out when it is within 60 in. Whatever is left out by size, or lies outside the
  drawing's box, is NAMED on the floor with its size and place: nothing vanishes.
  Every structural sheet registered to a floor must have its skipped list stored, or the floor is refused. A floor that
  cannot finish through questions says so (e.g. "this structural sheet prints no single scale") and asks nothing.
  The Structure and Concrete trades print the column count from the same entities: a floor one refuses, the other does.
  A round or many-sided concrete body the architect paints reaches decide() as a column (a match or a contradiction),
  never a silent leftover.
Run alone: python -m pytest tests/test_column_entities.py
"""
from __future__ import annotations

import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_walls_from_paint as T  # noqa: E402
from test_column_proof import (PAGE, P3, BOX, answer, build, col_row, contradictions, count_lines, whole_counts, pieces,  # noqa: E402
                               refused_counts, s_col, skip, track_of)
from test_walls_paint_columns import body  # noqa: E402
from test_walls_paint_concrete_layers import more_columns  # noqa: E402

from lib import plan_column_proof as CP  # noqa: E402
from lib import plan_column_questions as CQ  # noqa: E402
from lib import plan_takeoff_trades as TT  # noqa: E402
from lib import plan_walls_ink as ink  # noqa: E402

PPI = T.PPI
NOT_MEASURED = "Columns, size not measured"


def two():
    return [col_row(1000, 500), col_row(1300, 500, cid=1)], [s_col(1000, 500), s_col(1300, 500)]


def tr(*skips, sheet="S-201", page=PAGE):
    return track_of((page, list(skips), 0.0, 0.0, sheet))


def all_yes(rows, sr):
    a = {}
    for u in CQ.questions(rows, sr, {}):
        a.update(answer(u, CQ.YES))
    return a


def counts(r):
    return sorted((l.sheet, l.item, l.qty) for l in count_lines(r))


def not_counted(r):
    return [l for l in r.refused if l.item == CP.NOT_COUNTED_ITEM]


class AnOutlineOnAMeasuredColumnIsThatColumn(unittest.TestCase):
    def test_an_outline_drawn_round_a_measured_column_is_not_asked_and_not_counted_again(self):
        rows, S = two()
        sr = S + [tr(skip(1001, 500, (16.0, 28.0)))]
        self.assertEqual(CQ.questions(rows, sr, {}), [])
        r = build(wall_rows=rows, structure_rows=sr)
        self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 2.0)])
        self.assertEqual(refused_counts(r), [])

    def test_the_readers_jacket_round_a_measured_column_is_that_column(self):
        # the structural reader's own output for a 12 x 24 column inside a chamfered 16 x 28 jacket (review repro i1b)
        rows, S = two()
        ring = {"what": "concrete outline", "why": "not rectilinear in any one rotation", "at": [1001.0, 500.0],
                "box": [992.0, 484.2, 1010.0, 515.8], "size_in": [16.0, 28.1]}
        sr = S + [tr(ring)]
        self.assertEqual(CQ.questions(rows, sr, {}), [])
        self.assertEqual(counts(build(wall_rows=rows, structure_rows=sr)), [("A-102", 'Columns 12" x 24" concrete', 2.0)])


class OverlappingOutlinesAreOneQuestion(unittest.TestCase):
    def test_one_column_drawn_as_an_outer_and_an_inner_outline_is_one_question_and_one_column(self):
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1)]
        S = [s_col(1000, 500)]
        for why2, dx in (("not rectilinear in any one rotation", 0.8), ("could not be split into rectangles", 0.0)):
            with self.subTest(why2=why2):
                sr = S + [tr(skip(1300, 500, (24.0, 24.0)), skip(1300 + dx, 500, (22.0, 22.0), why=why2))]
                qs = CQ.questions(rows, sr, {})
                self.assertEqual(len(qs), 1, [u["id"] for u in qs])
                r = build(wall_rows=rows, structure_rows=sr, column_answers=all_yes(rows, sr))
                self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 1.0), ("A-102", NOT_MEASURED, 1.0)])

    def test_two_outlines_under_a_point_apart_are_one_question_and_its_answer_settles_the_floor(self):
        rows, S = two()
        sr = S + [tr(skip(699.6, 800, (14.0, 14.0)), skip(700.4, 800, (14.0, 14.0)))]
        qs = CQ.questions(rows, sr, {})
        self.assertEqual(len(qs), 1)
        r = build(wall_rows=rows, structure_rows=sr, column_answers=answer(qs[0], CQ.YES))
        self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 2.0), ("A-102", NOT_MEASURED, 1.0)])

    def test_question_ids_are_unique(self):
        # two floors registered to ONE structural sheet, an outline at the same rounded place on each but of different
        # sizes (two looks: two questions) - the id built from the rounded place alone was shared (review P2)
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1), col_row(1000, 500, cid=2, page=P3),
                col_row(1300, 500, cid=3, page=P3)]
        S = [s_col(1000, 500), s_col(1300, 500), s_col(1000, 500, page=P3), s_col(1300, 500, page=P3)]
        sr = S + [track_of((PAGE, [skip(700.2, 800, (14.0, 14.0))], 0.0, 0.0, "S-201"),
                           (P3, [skip(700.4, 800, (30.0, 30.0))], 0.0, 0.0, "S-201"))]
        ids = [u["id"] for u in CQ.questions(rows, sr, {})]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(ids), len(set(ids)))


class AnAnswerIsBoundByOverlapNotByARoundedCoordinate(unittest.TestCase):
    def test_a_sub_point_shift_keeps_the_answer(self):
        rows, S = two()
        a = {}
        for x0, x1 in ((700.4, 700.6), (700.49, 700.51), (699.5, 700.3)):
            with self.subTest(x0=x0, x1=x1):
                u = CQ.questions(rows, S + [tr(skip(x0, 800))], {})[0]
                a = {"stored": CQ.make_answer("p", "c", u, CQ.YES, user_id="u", name="A Person", role="pm", now=None)}
                sr = S + [tr(skip(x1, 800))]
                u2 = CQ.questions(rows, sr, a)[0]
                self.assertEqual((u2["state"], u2["stale"]), (CQ.YES, False))
                r = build(wall_rows=rows, structure_rows=sr, column_answers=a)
                self.assertIn(("A-102", NOT_MEASURED, 1.0), counts(r))

    def test_an_answer_about_another_place_or_a_changed_outline_does_not_apply(self):
        rows, S = two()
        u = CQ.questions(rows, S + [tr(skip(700, 800))], {})[0]
        a = {"stored": CQ.make_answer("p", "c", u, CQ.YES, user_id="u", name="A Person", role="pm", now=None)}
        for moved in (skip(760, 800), skip(700, 800, size=(30.0, 30.0)), skip(700, 800, why="could not be split into rectangles")):
            with self.subTest(at=moved["at"], size=moved["size_in"], why=moved["why"]):
                sr = S + [tr(moved)]
                u2 = CQ.questions(rows, sr, a)[0]
                self.assertIsNone(u2["state"])
                self.assertEqual(whole_counts(build(wall_rows=rows, structure_rows=sr, column_answers=a)), [])


class TheOnlySizeExclusionIsALongSideOver60In(unittest.TestCase):
    def test_an_outline_twice_the_largest_proven_column_is_asked(self):
        rows = [col_row(1000, 500, (12.0, 12.0)), col_row(1300, 500, (12.0, 12.0), cid=1),
                col_row(700, 800, (12.0, 30.0), cid=2, stands=ink.STANDS_OUT)]
        S = [s_col(1000, 500, (12.0, 12.0)), s_col(1300, 500, (12.0, 12.0))]
        sr = S + [tr(skip(700, 800, (12.0, 30.0)))]
        self.assertEqual(len(CQ.questions(rows, sr, {})), 1)
        r = build(wall_rows=rows, structure_rows=sr)
        self.assertEqual(whole_counts(r), [])                      # "at least" until answered: never a "concrete piece"
        self.assertEqual(pieces(r), [])
        r = build(wall_rows=rows, structure_rows=sr, column_answers=all_yes(rows, sr))
        self.assertEqual(counts(r), [("A-102", 'Columns 12" x 12" concrete', 2.0), ("A-102", NOT_MEASURED, 1.0)])
        self.assertEqual(pieces(r), [])

    def test_neither_a_column_nor_a_wall_within_60_in_is_asked(self):
        rows, S = two()
        why = "16x54 in is neither a column (sides <= 48 in, aspect <= 4) nor a wall (aspect >= 4, thickness <= 30 in)"
        sr = S + [tr(skip(700, 800, (16.0, 54.0), why=why))]
        self.assertEqual(len(CQ.questions(rows, sr, {})), 1)
        self.assertEqual(whole_counts(build(wall_rows=rows, structure_rows=sr)), [])

    def test_an_outline_over_60_in_is_left_out_and_named_with_its_size(self):
        rows, S = two()
        for size in ((61.0, 10.0), (70.0, 70.0)):
            with self.subTest(size=size):
                sr = S + [tr(skip(700, 800, size))]
                self.assertEqual(CQ.questions(rows, sr, {}), [])
                r = build(wall_rows=rows, structure_rows=sr)
                self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 2.0)])
                nc = not_counted(r)
                self.assertEqual(len(nc), 1, [l.item for l in r.refused])
                self.assertIn(CP.size_words(size), nc[0].detail)
                self.assertIn("(700, 800)", nc[0].detail)
                self.assertIn("over 60", nc[0].detail)
        self.assertFalse(hasattr(CP, "LARGEST_COLUMN_TIMES"))

    def test_an_outline_outside_the_drawings_box_is_named(self):
        rows, S = two()
        sr = S + [tr(skip(1610, 500, (24.0, 24.0)))]
        r = build(wall_rows=rows, structure_rows=sr)
        self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 2.0)])
        nc = not_counted(r)
        self.assertEqual(len(nc), 1)
        self.assertIn("outside the drawing", nc[0].detail)
        self.assertIn("(1610, 500)", nc[0].detail)


class EveryStructuralSheetOfAFloorHasItsSkippedList(unittest.TestCase):
    def test_a_second_structural_sheet_without_its_skipped_list_refuses_the_floor(self):
        rows, S = two()
        t1, t2 = tr(sheet="S-201"), tr(sheet="S-202")
        t2["pairs"][0].pop("skipped")
        r = build(wall_rows=rows, structure_rows=S + [t1, t2])
        self.assertEqual(count_lines(r), [])
        self.assertTrue(any(CP.SKIPS_NOT_STORED in l.reason and "S-202" in l.reason for l in refused_counts(r)),
                        [l.reason for l in refused_counts(r)])

    def test_a_structural_sheet_with_columns_on_the_floor_and_no_pair_refuses_the_floor(self):
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1)]
        S = [s_col(1000, 500), s_col(1300, 500, sheet="S-202")]
        r = build(wall_rows=rows, structure_rows=S + [tr(sheet="S-201")])
        self.assertEqual(count_lines(r), [])
        self.assertTrue(any("S-202" in l.reason for l in refused_counts(r)), [l.reason for l in refused_counts(r)])


class AFloorThatCannotFinishThroughQuestionsSaysSo(unittest.TestCase):
    def test_a_structural_sheet_with_no_single_scale_asks_nothing_and_says_why(self):
        rows = [col_row(1000, 500), col_row(1300, 500, cid=1)]
        why = "the sheet prints no single scale: sizes unknown"
        sr = [tr(skip(1000, 500, None, why=why), skip(1300, 500, None, why=why))]
        self.assertEqual(CQ.questions(rows, sr, {}), [])
        r = build(wall_rows=rows, structure_rows=sr)
        self.assertEqual(count_lines(r), [])
        rc = refused_counts(r)
        self.assertTrue(rc)
        self.assertTrue(all("this structural sheet prints no single scale" in l.reason for l in rc), [l.reason for l in rc])
        self.assertTrue(all("question" not in l.reason for l in rc), [l.reason for l in rc])

    def test_a_floor_refused_for_another_reason_asks_nothing(self):
        rows, S = two()
        S = [s_col(1000, 500, usable=False), s_col(1300, 500, usable=False)]
        sr = S + [tr(skip(700, 800))]
        self.assertEqual(CQ.questions(rows, sr, {}), [])


class AnLShapedColumnIsOneColumn(unittest.TestCase):
    def l_rows(self):
        # the structural reader's output for one L-shaped column 30 x 30 with 12 in legs: two parts, one outline_group
        P = PPI
        x, y = 700.0, 700.0
        parts = [([[x, y], [x + 12 * P, y], [x + 12 * P, y + 30 * P], [x, y + 30 * P]], "12x30", 1),
                 ([[x + 12 * P, y], [x + 30 * P, y], [x + 30 * P, y + 12 * P], [x + 12 * P, y + 12 * P]], "12x18", 2)]
        S = [s_col(1300, 500)]
        for q, sz, k in parts:
            s = s_col(0, 0)
            s["polygon_a"] = q
            s["attrs"] = {"material": "concrete", "drawn_as": "at_level", "size_in": sz, "outline_group": "717:717",
                          "outline_part": k, "outline_parts": 2}
            S.append(s)
        rows = [col_row(1300, 500)]
        rows.append(col_row(x + 6 * P, y + 15 * P, (12.0, 30.0), cid=5, deg=90.0, stands=ink.STANDS_OUT))
        rows.append(col_row(x + 21 * P, y + 6 * P, (12.0, 18.0), cid=6))
        return rows, S

    def test_its_parts_are_one_column_with_the_joined_perimeter(self):
        rows, S = self.l_rows()
        r = build(wall_rows=rows, structure_rows=S)
        cl = count_lines(r)
        self.assertEqual(sum(l.qty for l in cl), 2.0, [(l.item, l.qty) for l in cl])
        L = [l for l in cl if "L-shaped" in l.item]
        self.assertEqual([l.qty for l in L], [1.0], [l.item for l in cl])
        around = {l.item: l.qty for l in r.lines if l.basis == "Around (LF, formwork length)"}
        self.assertEqual(around[L[0].item], 10.0)
        self.assertEqual((pieces(r), contradictions(r)), ([], []))


class TheStructureAndConcreteTradesCountTheSameEntities(unittest.TestCase):
    def structure_count(self, r, status):
        src = r.lines if status == TT.VERIFIED else r.refused
        return [l for l in src if l.trade == TT.STRUCTURE and l.basis == "Count" and "olumn" in l.item]

    def test_a_confirmed_floor_prints_the_same_count_in_both(self):
        rows, S = two()
        r = build(wall_rows=rows, structure_rows=S + [tr(skip(1001, 500, (16.0, 28.0)))])
        self.assertEqual(sum(l.qty for l in self.structure_count(r, TT.VERIFIED)), sum(l.qty for l in count_lines(r)))
        self.assertEqual(sum(l.qty for l in count_lines(r)), 2.0)

    def test_a_floor_the_concrete_trade_refuses_is_refused_in_the_structure_trade(self):
        rows, S = two()
        r = build(wall_rows=rows, structure_rows=S + [tr(skip(700, 800))])               # not answered: "at least" in both
        self.assertEqual(whole_counts(r), [])
        self.assertEqual(sum(l.qty for l in self.structure_count(r, TT.VERIFIED)), sum(l.qty for l in count_lines(r)))
        self.assertTrue(all(l.note.startswith("at least") for l in self.structure_count(r, TT.VERIFIED)))
        for sr in (S + [tr(skip(1000, 500, None, why="the sheet prints no single scale"))],
                   [s_col(1000, 500), s_col(1300, 500), s_col(1450, 700), s_col(1450, 900)] + [tr()]):
            with self.subTest(n=len(sr)):
                r = build(wall_rows=rows, structure_rows=sr)
                self.assertEqual(count_lines(r), [])
                self.assertEqual(self.structure_count(r, TT.VERIFIED), [])
                self.assertTrue(self.structure_count(r, TT.REFUSED))

    def test_columns_of_a_floor_whose_architect_drawing_is_not_read_are_not_verified(self):
        _rows, S = two()
        r = build(wall_rows=[], structure_rows=S)
        self.assertEqual(self.structure_count(r, TT.VERIFIED), [])
        self.assertTrue(self.structure_count(r, TT.REFUSED))


class TheSameLookAtSeveralPlacesIsOneQuestion(unittest.TestCase):
    """Coordinator 2026-12-22 (Baily S-200's two material-sample circles): places of one page that look the same are ONE
    question with every picture, "Are these 2 columns?"; no rule recognizes what they are."""

    def test_two_places_that_look_the_same_are_one_question_and_a_yes_counts_both(self):
        rows, S = two()
        sr = S + [tr(skip(700, 800, (28.0, 20.0)), skip(760, 300, (28.5, 20.0)))]
        qs = CQ.questions(rows, sr, {})
        self.assertEqual(len(qs), 1)
        pq = CQ.person_question(qs[0], {}, 1, 1)
        self.assertEqual((pq["question"], pq["places"]), ("Are these 2 columns?", 2))
        r = build(wall_rows=rows, structure_rows=sr, column_answers=answer(qs[0], CQ.YES))
        self.assertIn(("A-102", NOT_MEASURED, 2.0), counts(r))
        r = build(wall_rows=rows, structure_rows=sr, column_answers=answer(qs[0], CQ.NO))
        self.assertEqual(counts(r), [("A-102", 'Columns 12" x 24" concrete', 2.0)])
        # the reader's order does not matter
        sr2 = S + [tr(skip(760, 300, (28.5, 20.0)), skip(700, 800, (28.0, 20.0)))]
        self.assertEqual([u["id"] for u in CQ.questions(rows, sr2, {})], [qs[0]["id"]])

    def test_different_sizes_reasons_or_an_unmeasured_size_are_asked_apart(self):
        rows, S = two()
        for other in (skip(760, 300, (40.0, 20.0)), skip(760, 300, (28.0, 20.0), why="could not be split into rectangles"),
                      skip(760, 300, None)):
            with self.subTest(size=other["size_in"], why=other["why"]):
                sr = S + [tr(skip(700, 800, (28.0, 20.0)), other)]
                self.assertEqual(len(CQ.questions(rows, sr, {})), 2)


class AStripThinnerThanAnyColumnIsNamedAsACount(unittest.TestCase):
    def test_under_6_in_on_the_short_side_is_not_asked_and_is_named_once_with_a_count(self):
        rows, S = two()
        sr = S + [tr(skip(700, 800, (4.0, 30.0)), skip(760, 300, (5.5, 12.0)), skip(800, 200, (6.0, 12.0)))]
        qs = CQ.questions(rows, sr, {})
        self.assertEqual(len(qs), 1)                             # only the 6 in one
        r = build(wall_rows=rows, structure_rows=sr)
        nc = not_counted(r)
        self.assertEqual(len(nc), 1)
        self.assertIn("2 outlines " + CP.NOT_COUNTED_THIN, nc[0].detail)


class AnOutlineOnAMeasuredWallIsThatWall(unittest.TestCase):
    def test_a_hatch_overlapping_a_concrete_wall_read_at_this_level_is_not_asked(self):
        rows, S = two()
        wall = s_col(700, 800, (24.0, 120.0), element="shear_wall")
        sr = S + [wall, tr(skip(700, 800, (40.0, 40.0)))]
        self.assertEqual(CQ.questions(rows, sr, {}), [])
        sr = S + [wall, tr(skip(900, 300, (40.0, 40.0)))]
        self.assertEqual(len(CQ.questions(rows, sr, {})), 1)


class TheReadersStoredLOutlineIsTheColumn(unittest.TestCase):
    """#1137 c27ac84d stores the joined outline of an L once, as attrs outline_polygon on one part, in the S frame."""

    def test_the_stored_outline_gives_the_perimeter_wherever_the_sheet_is_registered(self):
        rows, S = AnLShapedColumnIsOneColumn().l_rows()
        P = PPI
        x, y, dx, dy = 700.0, 700.0, 30.0, -20.0
        S[1]["attrs"]["outline_polygon"] = [[x + dx + a * P, y + dy + b * P]
                                            for a, b in ((0, 0), (30, 0), (30, 12), (12, 12), (12, 30), (0, 30))]
        r = build(wall_rows=rows, structure_rows=S)
        L = [l for l in count_lines(r) if "L-shaped" in l.item]
        self.assertEqual([l.qty for l in L], [1.0])
        around = {l.item: l.qty for l in r.lines if l.basis == "Around (LF, formwork length)"}
        self.assertEqual(around[L[0].item], 10.0)


def round_s(cx, cy, d_in=24.0, sheet="S-201", page=PAGE):
    """A round structural column as #1137 c27ac84d stores it: shape round, diameter, pi x D, a 32-point polygon, no size."""
    s = s_col(cx, cy, page=page, sheet=sheet)
    r = d_in / 2.0 * PPI
    s["polygon_a"] = [[cx + r * math.cos(2 * math.pi * k / 32), cy + r * math.sin(2 * math.pi * k / 32)] for k in range(32)]
    s["attrs"] = {"material": "concrete", "drawn_as": "at_level", "shape": "round", "diameter_in": d_in, "size_in": None,
                  "length_in": d_in, "thickness_in": d_in, "perimeter_in": round(math.pi * d_in, 1)}
    return s


def round_a(cx, cy, d_in=24.0, cid=4):
    r = col_row(cx, cy, (d_in, d_in), cid=cid)
    r["payload"]["shape"] = ink.SHAPE_ROUND
    r["payload"]["perimeter_in"] = round(math.pi * d_in, 2)
    return r


class ARoundStructuralColumn(unittest.TestCase):
    def test_matched_to_a_round_body_it_counts_at_its_diameter_with_pi_d_around_and_its_faces_refused_by_name(self):
        rows, S = two()
        r = build(wall_rows=rows + [round_a(700, 800)], structure_rows=S + [round_s(700, 800)])
        got = {l.item: l.qty for l in count_lines(r)}
        self.assertEqual(got.get('Columns 24" round concrete'), 1.0, got)
        around = {l.item: l.qty for l in r.lines if l.basis == "Around (LF, formwork length)"}
        self.assertAlmostEqual(around['Columns 24" round concrete'], round(math.pi * 24.0 / 12.0, 2), places=2)
        self.assertNotIn('Columns 24" round concrete',
                         [l.item for l in r.lines if l.basis == "Faces left exposed (LF)"])
        ref = [l for l in r.refused if l.item == 'Columns 24" round concrete' and l.basis == "Faces left exposed (LF)"]
        self.assertEqual(len(ref), 1)
        self.assertEqual(ref[0].reason, TT.ROUND_FACES_NOT_PROVEN)
        self.assertEqual(contradictions(r), [])

    def test_a_round_structural_column_where_the_architect_paints_a_square_is_drawn_differently(self):
        rows, S = two()
        sq = col_row(700, 800, (24.0, 24.0), cid=4)
        r = build(wall_rows=rows + [sq], structure_rows=S + [round_s(700, 800)])
        c = contradictions(r)
        self.assertEqual(len(c), 1, [l.reason for l in r.refused])
        self.assertIn('24" round column here', c[0].reason)
        self.assertNotIn('Columns 24" round concrete', {l.item for l in r.lines if l.basis == "Faces left exposed (LF)"})
        # and the other way: a square structural column the architect paints round
        r = build(wall_rows=rows + [round_a(700, 800)], structure_rows=S + [s_col(700, 800, (24.0, 24.0))])
        self.assertEqual(len(contradictions(r)), 1)


class ARoundConcreteBodyReachesDecide(unittest.TestCase):
    def round_drawing(self, cx, cy, d_in=24.0, n=32):
        sq = body(cx - 8 * PPI, cy - 8 * PPI, 16.0, 0.0, 16.0, 0.0)
        pts = [(cx + d_in / 2 * PPI * math.cos(2 * math.pi * k / n), cy + d_in / 2 * PPI * math.sin(2 * math.pi * k / n))
               for k in range(n)]
        return [T.poly(T.GREY, pts)] + sq[1:]

    def test_the_architects_round_body_is_a_column_row_not_a_leftover(self):
        for n in (32, 8, 12):
            with self.subTest(n=n):
                r = T.read(T.plan_walls(self.round_drawing(1008.0, 308.0, 24.0, n) + more_columns()))
                near = [c for c in r["columns"] if c["rect"][0] < 1100]
                self.assertEqual(len(near), 1, (r["leftovers"], [c["rect"] for c in r["columns"]]))
                c = near[0]
                self.assertEqual(c["shape"], ink.SHAPE_ROUND)
                self.assertTrue(22.0 <= max(c["size_in"]) <= 24.5, c["size_in"])
                per = n * 24.0 * math.sin(math.pi / n)
                self.assertAlmostEqual(c["perimeter_in"], per, delta=0.6)
                self.assertEqual([l for l in r["leftovers"] if l["rect"][0] < 1100], [])

    def test_a_round_body_the_structural_plan_does_not_show_is_a_contradiction(self):
        rows, S = two()
        rnd = col_row(700, 800, (24.0, 24.0), cid=4)
        rnd["payload"]["shape"] = ink.SHAPE_ROUND
        rnd["payload"]["perimeter_in"] = round(math.pi * 24.0, 2)
        r = build(wall_rows=rows + [rnd], structure_rows=S)
        c = contradictions(r)
        self.assertEqual(len(c), 1, [l.reason for l in r.refused])
        self.assertIn("round", c[0].reason)
        self.assertEqual(pieces(r), [])

    def test_a_round_body_at_an_outline_the_structural_reader_skipped_is_that_outline(self):
        rows, S = two()
        rnd = col_row(700, 800, (24.0, 24.0), cid=4)
        rnd["payload"]["shape"] = ink.SHAPE_ROUND
        sr = S + [tr(skip(700, 800, (24.0, 24.0), why="a curved outline: not measured"))]
        qs = CQ.questions(rows + [rnd], sr, {})
        self.assertEqual(len(qs), 1)
        r = build(wall_rows=rows + [rnd], structure_rows=sr, column_answers=answer(qs[0], CQ.YES))
        self.assertIn(("A-102", NOT_MEASURED, 1.0), counts(r))
        self.assertEqual((pieces(r), contradictions(r)), ([], []))


# ── properties ─────────────────────────────────────────────────────────────

def mirror_rows(rows, W=2000.0):
    out = []
    for r in rows:
        r = {**r, "payload": dict(r["payload"])} if r.get("payload") else dict(r)
        p = r.get("payload")
        if p and p.get("quad"):
            p["quad"] = [[W - x, y] for x, y in p["quad"]]
            x0, y0, x1, y1 = p["rect"]
            p["rect"] = [W - x1, y0, W - x0, y1]
            p["viewport_box"] = [W - p["viewport_box"][2], p["viewport_box"][1], W - p["viewport_box"][0], p["viewport_box"][3]]
        if r.get("polygon_a"):
            r["polygon_a"] = [[W - x, y] for x, y in r["polygon_a"]]
        if r.get("record_type") == "structure_track":
            r = {**r, "pairs": [{**pp, "skipped": [{**e, "at": [W - e["at"][0], e["at"][1]],
                                                    "box": [W - e["box"][2], e["box"][1], W - e["box"][0], e["box"][3]]}
                                                   for e in (pp.get("skipped") or [])]} for pp in r["pairs"]]}
        out.append(r)
    return out


def quantities(r):
    return sorted((l.trade, l.sheet, l.item, l.basis, l.qty) for l in r.lines if l.trade in (TT.CONCRETE, TT.STRUCTURE))


class PropertyEveryColumnEndsCountedOnceAskedOrNamed(unittest.TestCase):
    """Random floors: measured columns (each with its architect body), jackets round some of them, places drawn as two
    overlapping outlines, and piers of any size up to 70 in. Every one ends counted once, asked once, or named; a mirrored
    floor gives the same quantities."""

    def test_random_floors(self):
        rng = random.Random(20261222)
        for trial in range(60):
            with self.subTest(trial=trial):
                cells = [(500 + 90 * i, 100 + 90 * j) for i in range(12) for j in range(10)]
                rng.shuffle(cells)
                k = rng.randint(1, 6)
                rows, S, skips = [], [], []
                for n in range(k):
                    x, y = cells.pop()
                    a, b = rng.choice([(12.0, 12.0), (12.0, 24.0), (16.0, 30.0), (10.0, 26.0)])
                    rows.append(col_row(x, y, (a, b), cid=n))
                    S.append(s_col(x, y, (a, b)))
                    if rng.random() < 0.4:                    # a jacket round it
                        skips.append(skip(x + rng.uniform(-0.9, 0.9), y, (a + 4.0, b + 4.0)))
                asked, named = 0, 0
                for _ in range(rng.randint(0, 3)):            # one place drawn as two overlapping outlines
                    x, y = cells.pop()
                    s = rng.uniform(10.0, 40.0)
                    skips += [skip(x, y, (s, s)), skip(x + rng.uniform(-0.9, 0.9), y, (s - 2.0, s - 2.0),
                                                            why="could not be split into rectangles")]
                    asked += 1
                for _ in range(rng.randint(0, 3)):            # a pier of any size
                    x, y = cells.pop()
                    s = (rng.uniform(8.0, 70.0), rng.uniform(8.0, 30.0))
                    skips.append(skip(x, y, s))
                    if max(s) > CP.COLUMN_SIDE_MAX_IN:
                        named += 1
                    else:
                        asked += 1
                rng.shuffle(skips)
                sr = S + [tr(*skips)]
                qs = CQ.questions(rows, sr, {})
                # every place asked once (places that look the same are asked together: one question, every picture)
                self.assertEqual(sum(len(CQ.places_of(u)) for u in qs), asked)
                self.assertLessEqual(len(qs), asked)
                a = {}
                for u in qs:
                    a.update(answer(u, CQ.YES))
                r = build(wall_rows=rows, structure_rows=sr, column_answers=a)
                got = sum(l.qty for l in count_lines(r) if l.item != NOT_MEASURED)
                nm = sum(l.qty for l in count_lines(r) if l.item == NOT_MEASURED)
                self.assertEqual((got, nm), (float(k), float(asked)), [l.reason for l in r.refused][:3])
                nc = not_counted(r)
                self.assertEqual(sum(l.detail.count("an outline ") for l in nc), named, [l.detail for l in nc])
                self.assertEqual(pieces(r), [])
                # the same floor mirrored: the same quantities
                rm = mirror_rows(rows)
                srm = mirror_rows(sr)
                am = {}
                for u in CQ.questions(rm, srm, {}):
                    am.update(answer(u, CQ.YES))
                self.assertEqual(quantities(build(wall_rows=rm, structure_rows=srm, column_answers=am)), quantities(r))


if __name__ == "__main__":
    unittest.main()
