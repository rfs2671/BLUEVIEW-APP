"""THE WALL LEGEND OF A WHOLE SET (2026-12-23, walls on any set; lib.plan_wall_legend, lib.plan_takeoff_trades.wall_lines,
lib.plan_layer_questions.legend_units).

  * An entry is found anywhere in the set, keyed by tag: a tag left of a title that names a wall.
  * Its thickness comes from the printed overall dimension, or the layer sum when EVERY thickness in its text is a known
    kind - never from a guess (an unknown material, a "min", an alternative: no layer sum).
  * A stud with no width ("ROW OF METAL STUD @ 16" O.C.") is asked, never assumed; where the entry prints a width
    elsewhere, the question says so.
  * Two sheets defining one tag differently is a contradiction to ask - unless a heading limits one ("CELLAR WALL TYPES").
  * A legend and a drawn wall must agree within 1/2", or the walls are asked about and not counted as the type.
  * A wall no tag reaches counts under "type not shown", a line of the total.
  * "BOTTOM OF SLAB" at the top of a section makes it a full-height type.
  * PROPERTY (fuzzer): on random entry texts the layer sum is never a wrong number.
Generated lines only: no PDF. Every test reaches the module through `_wl()`, so a tree without it fails by assertion.
"""
from __future__ import annotations

import importlib
import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

LH = 11.0          # a text line's pitch


def _wl(*names):
    try:
        m = importlib.import_module("lib.plan_wall_legend")
    except ImportError as e:
        raise AssertionError(f"lib.plan_wall_legend is not importable: {e}")
    for n in names:
        assert hasattr(m, n), f"lib.plan_wall_legend has no {n}"
    return m


def L(text, x, y, w=None, h=9.0):
    return (text, (x, y, x + (w if w is not None else 3.6 * len(text)), y + h))


def entry(tag, title, x, y, body=(), side_dims=(), above=(), above_dims=()):
    """A legend entry: the tag at (x, y), its title right of it, its text under the title; a section to the RIGHT with
    `side_dims` (inches text, upright) or ABOVE the title with `above` callouts and `above_dims` rows [[texts...], ...]."""
    out = [L(tag, x, y + 2, w=8), L(title, x + 16, y)]
    for i, t in enumerate(body):
        out.append(L(t, x + 16, y + LH * (i + 1)))
    for i, d in enumerate(side_dims):
        out.append((d, (x + 310, y - 10 + 30 * i, x + 319, y + 12 + 30 * i)))
    for i, t in enumerate(above):
        out.append(L(t, x + 150, y - 200 + LH * i))
    for r, row in enumerate(above_dims):
        for c, d in enumerate(row):
            out.append(L(d, x + 40 + 45 * c, y - 260 + 14 * r, w=18))
    return out


class AnEntryIsATagBesideAWallTitle(unittest.TestCase):

    def test_the_overall_dimension_beside_the_section_is_its_thickness(self):
        wl = _wl("entries")
        es = wl.entries(entry("2", "EXTERIOR METAL STUD NON-BEARING WALL", 100, 100,
                              ["(1 HOUR RATED)", '4" EIFS STUCCO,', '6", 16 GAUGE STL STUDS @16" O.C.'],
                              side_dims=['11 1/4"']), "A-102", 37)
        self.assertEqual([(e.tag, e.thick_in, e.thick_from, e.rating) for e in es],
                         [("2", 11.25, "the printed overall dimension", 1)])

    def test_the_top_row_over_a_row_of_layer_dimensions_is_the_overall(self):
        wl = _wl("entries")
        es = wl.entries(entry("9", "INTERIOR PARTITION", 100, 400, ["(2 HOUR RATED)"],
                              above_dims=[['6"'], ['5/8"', '3 1/2"', '5/8"']]), "A-400", 45)
        self.assertEqual((es[0].thick_in, es[0].thick_from), (6.0, "the printed overall dimension"))

    def test_one_row_of_layer_dimensions_adds_up(self):
        wl = _wl("entries")
        es = wl.entries(entry("1", "EXTERIOR CONCRETE WALL", 100, 400, [], above_dims=[['4"', "1'-0\""]]), "A-400", 45)
        self.assertEqual((es[0].thick_in, es[0].thick_from), (16.0, "the sum of the printed layer dimensions"))

    def test_a_detail_or_a_door_is_not_an_entry(self):
        wl = _wl("entries")
        lines = entry("7A", "SLAB EDGE DETAIL", 100, 100) + entry("6", "SLAB ON GRADE DETAIL", 100, 300) + \
            entry("D1", "DOOR TYPE", 100, 500)
        self.assertEqual(wl.entries(lines, "A-300", 14), [])

    def test_a_height_in_an_upright_section_is_no_thickness(self):
        wl = _wl("entries")
        lines = entry("2A", "INTERIOR PARTITION FOR PUBLIC STAIRWELL", 100, 400, ['1 LAYER OF 5/8" GYPSUM BOARD EACH SIDE OF 3 5/8" METAL STUDS'])
        lines.append(('18"', (180, 200, 189, 222)))                      # taller than wide: a height
        e = wl.entries(lines, "A-300", 14)[0]
        self.assertEqual((e.thick_in, e.thick_from), (4.875, "the layers its text lists"))

    def test_bottom_of_slab_at_the_top_makes_it_full_height(self):
        wl = _wl("entries")
        e = wl.entries(entry("1", "NON-BEARING PARTITION", 100, 400, ['1 LAYER OF 5/8" GYP. BD. EACH SIDE OF 2 1/2" METAL STUD'],
                             above=["BOTTOM OF SLAB", "METAL RUNNER"]), "A-300", 14)[0]
        self.assertTrue(e.full_height)


class APlanSheetsKeyIsNotMisread(unittest.TestCase):
    # a reference set's floor plans print a wall-type key in the margin, beside the plan's own dimensions and with graphic tags

    def test_a_dimension_longer_than_any_wall_is_no_thickness(self):
        wl = _wl("entries", "MAX_THICK_IN")
        e = wl.entries(entry("P1B", "INTERIOR WALL PROPOSED", 100, 100, ["(2 HOURS RATED)"], side_dims=["8'-6\""]), "A-101", 14)[0]
        self.assertIsNone(e.thick_in)

    def test_one_tag_beside_two_titles_on_one_page_is_not_read(self):
        wl = _wl("entries")
        lines = entry("P1D", "INTERIOR WALL", 100, 100, ["(2 HOURS RATED)"]) + entry("P1D", "FURRING", 100, 300, ["(3 HOURS RATED)"]) \
            + entry("P1A", "FURRING PROPOSED", 100, 500, ["(2 HOURS RATED)"])
        self.assertEqual([e.tag for e in wl.entries(lines, "A-101", 14)], ["P1A"])

    def test_a_light_fixture_is_not_a_wall_type(self):
        wl = _wl("entries")
        self.assertEqual(wl.entries(entry("L2", "TALL INTEGRATED LED OUTDOOR WALL", 100, 100, ["SCONCE"]), "E-001", 34), [])

    def test_a_detail_of_where_a_wall_meets_something_is_not_a_wall_type(self):
        # layered set A AR p46: detail 1 "CONCRETE FLOOR / STUD WALL CONNECTION AT ..." beside a 11 3/4" dimension, not wall type 1
        wl = _wl("entries")
        self.assertEqual(wl.entries(entry("1", "CONCRETE FLOOR / STUD WALL CONNECTION AT SLAB EDGE", 100, 100, side_dims=['11 3/4"']),
                                    "A-501", 46), [])

    def test_no_question_about_a_tag_no_counted_wall_carries(self):
        wl = _wl("apply")
        from lib import plan_layer_questions as lq
        other = ("A-400", 45, entry("7", "EXTERIOR CONCRETE WALL", 100, 100, ["(3 HOUR RATED)"], side_dims=['8"']))
        mine = ("A-102", 37, entry("7", "INTERIOR PARTITION", 100, 100, ["(1 HOUR RATED)"], side_dims=['4 7/8"']))
        rows = wl.apply(_found(mine, other, LEG2), _wall_rows(6), track="filed")     # the walls carry tag 2, not 7
        self.assertEqual([u["kind"] for u in lq.units(rows)], [])


class TheLayerSumIsAClosedVocabulary(unittest.TestCase):

    def test_known_layers_add_up_and_each_side_doubles_a_board(self):
        wl = _wl("layer_sum")
        self.assertEqual(wl.layer_sum(['2 LAYERS OF 5/8" TYPE "X" GYPSUM BOARD EACH SIDE OF 3 1/2" GAUGE 20 STL STUDS @16" O.C.'])[0], 6.0)
        self.assertEqual(wl.layer_sum(['4" EIFS STUCCO (EPS, R-15.4 continuous),', '1 LAYER OF 5/8" DENSGLASS,',
                                       '6", 16 GAUGE STL STUDS @16" O.C. WITH R-11 CAVITY INSULATION,',
                                       '1 LAYER OF 5/8" TYPE "X" GYPSUM BOARD'])[0], 11.25)
        self.assertEqual(wl.layer_sum(['12" POURED CONCRETE WALL', '7/8" RESILIENT CHANNEL @16" O.C.', '1 LAYER OF 5/8" GYPSUM BOARD'])[0], 13.5)

    def test_an_unknown_kind_a_minimum_or_an_alternative_gives_no_sum(self):
        wl = _wl("layer_sum")
        for text in (['3" SOUND ATTENUATION BLANKET', '1 LAYER OF 5/8" GYPSUM BOARD'],
                     ['4" min, R-17.6 SPRAY FOAM INSULATION', '12" POURED CONCRETE WALL'],
                     ['TAG #1) 4" EPS', 'TAG #1A) 4" EPS', '12" POURED CONCRETE WALL'],
                     ['5/8" FIBERGLASS-FACED PANELS BY XYZ', '3 1/2" STL STUDS']):
            self.assertIsNone(wl.layer_sum(text)[0], text)

    def test_a_stud_with_no_width_gives_no_sum_and_is_named(self):
        wl = _wl("layer_sum", "no_width_stud")
        s, why, nowidth, _w = wl.layer_sum(['1 LAYER 5/8" GYP. BD. EACH SIDE', 'ROW OF METAL STUD @ 16" O.C.'])
        self.assertIsNone(s)
        self.assertIn("ROW OF METAL STUD", nowidth)
        self.assertEqual(wl.no_width_stud(['4 1/4" SHAFT SPACE WITH STEEL BRACING TO STUDS @24" O.C.']), "")


class AStudWithNoWidthIsAsked(unittest.TestCase):

    def test_the_note_prints_the_width_its_section_leaves_out(self):
        # RULED 2026-12-23 (layered set B types 1 and 2): the note prints the stud, the section leaves only its width
        # out - the note's layer sum is the thickness, cited; nothing is asked (it was a stud_width question before)
        wl = _wl("entries", "index")
        es = wl.entries(entry("1", "NON FIRE RATED INTERIOR NON-BEARING PARTITION", 100, 400,
                              ["NOTE:", 'PARTITION TO BE AS FOLLOWS: 1 LAYER OF 5/8" G.W.B EACH SIDE OF 2 1/2" METAL STUD @ 16" O.C.'],
                              above=["BOTTOM OF SLAB", '1 LAYER 5/8" GYP. BD. EACH SIDE', 'ROW OF METAL STUD @ 16" O.C.']), "A-300", 14)
        e = es[0]
        self.assertEqual(e.thick_in, 3.75)
        self.assertIn('2 1/2"', e.thick_from)
        self.assertIn("ROW OF METAL STUD", e.thick_from)
        self.assertEqual(wl.index(es)["asks"], [])


class TwoSheetsThatDisagree(unittest.TestCase):

    def test_a_tag_defined_two_ways_is_a_contradiction(self):
        wl = _wl("entries", "index", "legend_for")
        a = wl.entries(entry("13", "INTERIOR CONCRETE BEARING WALL", 100, 100, ["(4 HOUR RATED)"], side_dims=['11 1/2"']), "A-102", 37)
        b = wl.entries(entry("13", "INTERIOR METAL STUD CHASE WALL", 100, 100, ["(2 HOURS RATED)"], side_dims=['11 1/2"']), "A-400", 45)
        idx = wl.index(a + b)
        self.assertEqual([c["tag"] for c in idx["contradictions"]], ["13"])
        self.assertEqual(wl.legend_for(idx, "13", "SECOND FLOOR PLAN")[0], None)

    def test_the_same_definition_on_two_sheets_is_none(self):
        wl = _wl("entries", "index", "legend_for")
        a = wl.entries(entry("9", "INTERIOR PARTITION", 100, 100, ["(2 HOUR RATED)"], side_dims=['6"']), "A-102", 37)
        b = wl.entries(entry("9", "INTERIOR PARTITION", 100, 400, ["(2 HOUR RATED)"], above_dims=[['6"'], ['5/8"', '3 1/2"']]), "A-400", 45)
        idx = wl.index(a + b)
        self.assertEqual(idx["contradictions"], [])
        self.assertEqual(wl.legend_for(idx, "9")[0]["thick_in"], 6.0)

    def test_a_legend_limited_by_its_heading_governs_its_floors_only(self):
        wl = _wl("entries", "index", "legend_for")
        a = wl.entries(entry("3", "INTERIOR PARTITION", 100, 100, ["(1 HOUR RATED)"], side_dims=['4 7/8"']), "A-102", 37)
        cellar = [L("CELLAR WALL TYPES", 100, 60)] + entry("3", "INTERIOR CONCRETE WALL", 100, 100, ["(2 HOUR RATED)"], side_dims=['8"'])
        b = wl.entries(cellar, "A-099", 3)
        self.assertEqual(b[0].limit, "CELLAR")
        idx = wl.index(a + b)
        self.assertEqual(idx["contradictions"], [])
        self.assertEqual(wl.legend_for(idx, "3", "CELLAR FLOOR PLAN")[0]["thick_in"], 8.0)
        self.assertEqual(wl.legend_for(idx, "3", "SECOND FLOOR PLAN")[0]["thick_in"], 4.875)


# ── the walls and the takeoff ────────────────────────────────────────────────

def _found(*specs):
    wl = _wl("entries")
    out = []
    for sheet, page, lines in specs:
        pg = {"page_id": f"lp{page}", "file_id": "f1", "file_hash": "h1", "file_name": "AR.pdf", "page_number": page,
              "sheet_number": sheet, "sheet_title": "WALL LEGEND"}
        out += [(e, pg) for e in wl.entries(lines, sheet, page)]
    return out


def _wall_rows(t_in, tag="2", tagged=True):
    import test_a_wall_layer_is_named_or_asked as G
    if tagged:
        dr, ws = G.tagged("A-WALL", 100, 120, t_in, text=tag)
    else:
        dr, ws = [G.h_wall("A-WALL", 100, 100, 120, t_in)], []
    return G._rows(G.read(dr, ws))


def _takeoff(rows, answers=None):
    import test_a_wall_layer_is_named_or_asked as G
    return G._takeoff(rows, answers)


def _qty(res):
    return [(l.item, l.qty) for l in res.lines if l.qty is not None and l.basis.startswith("Gross LF (")]


LEG2 = ("A-102", 37, entry("2", "EXTERIOR METAL STUD NON-BEARING WALL", 100, 100, ["(1 HOUR RATED)"], side_dims=['6"']))


class TheLegendAndTheDrawingMustAgree(unittest.TestCase):

    def test_a_wall_drawn_as_its_legend_says_is_counted_with_the_legend_beside_it(self):
        wl = _wl("apply")
        rows = wl.apply(_found(LEG2), _wall_rows(6), track="filed")
        w = next(r for r in rows if r["payload"]["kind"] == "wall")
        self.assertEqual(w["payload"]["legend"]["sheet"], "A-102")
        self.assertFalse(w["payload"].get("legend_mismatch"))
        self.assertEqual(_qty(_takeoff(rows)), [("Wall type 2", 10.0)])

    def test_a_wall_drawn_off_its_legend_is_asked_and_not_counted_until_answered(self):
        wl = _wl("apply")
        from lib import plan_layer_questions as lq
        rows = wl.apply(_found(LEG2), _wall_rows(10), track="filed")
        self.assertTrue(next(r for r in rows if r["payload"]["kind"] == "wall")["payload"]["legend_mismatch"])
        self.assertEqual(_qty(_takeoff(rows)), [])
        us = [u for u in lq.units(rows) if u["kind"] == "legend_mismatch"]
        self.assertEqual(len(us), 1)
        q = lq.person_question(us[0], {}, 1, 1)
        self.assertIn("Are these walls type 2?", q["question"])
        no = {us[0]["id"]: lq.make_answer("p", "c", us[0], "no", user_id="u", name="A", role="pm", now="x")}
        self.assertEqual(_qty(_takeoff(rows, no)), [("Walls, type not shown", 10.0)])
        yes = {us[0]["id"]: lq.make_answer("p", "c", us[0], "yes", user_id="u", name="A", role="pm", now="x")}
        self.assertEqual(_qty(_takeoff(rows, yes)), [("Wall type 2", 10.0)])

    def test_a_tag_two_sheets_define_differently_is_not_counted_until_answered(self):
        wl = _wl("apply")
        from lib import plan_layer_questions as lq
        other = ("A-400", 45, entry("2", "EXTERIOR METAL STUD WALL", 100, 100, ["(3 HOUR RATED)"], side_dims=['6"']))
        rows = wl.apply(_found(LEG2, other), _wall_rows(6), track="filed")
        self.assertEqual(_qty(_takeoff(rows)), [])
        u = next(u for u in lq.units(rows) if u["kind"] == "legend_conflict")
        a = {u["id"]: lq.make_answer("p", "c", u, "yes", user_id="u", name="A", role="pm", now="x")}
        self.assertEqual(_qty(_takeoff(rows, a)), [("Wall type 2", 10.0)])

    def test_a_type_whose_sheets_name_two_materials_is_on_the_disagree_line(self):
        # RULED 2026-12-23: layered set A's type 13 is a concrete bearing wall on one sheet and a metal stud chase wall
        # on the other. That is an open MATERIAL: its feet are on the "drawings disagree" line, under neither framing
        # nor concrete, until somebody answers
        wl = _wl("apply")
        from lib import plan_layer_questions as lq
        other = ("A-400", 45, entry("2", "EXTERIOR CONCRETE WALL", 100, 100, ["(3 HOUR RATED)"], side_dims=['6"']))
        rows = wl.apply(_found(LEG2, other), _wall_rows(6), track="filed")
        res = _takeoff(rows)
        self.assertEqual(_qty(res), [("Drawings disagree: wall type 2", 10.0)])
        ln = next(l for l in res.lines if l.item == "Drawings disagree: wall type 2")
        self.assertNotEqual(ln.status, "Verified")
        for said in ("A-102", "EXTERIOR METAL STUD NON-BEARING WALL", "A-400", "EXTERIOR CONCRETE WALL"):
            self.assertIn(said, ln.detail)
        self.assertFalse([l for l in list(res.lines) + list(res.refused) if l.item == "Wall type 2"])
        u = next(u for u in lq.units(rows) if u["kind"] == "legend_conflict")
        a = {u["id"]: lq.make_answer("p", "c", u, "yes", user_id="u", name="A", role="pm", now="x")}
        self.assertEqual(_qty(_takeoff(rows, a)), [("Wall type 2", 10.0)])

    def test_no_legend_in_the_set_leaves_the_rows_exactly_as_they_were(self):
        wl = _wl("apply")
        rows = _wall_rows(6)
        self.assertIs(wl.apply([], rows, track="filed"), rows)


class APlanWithNoLegendOfItsOwnIsBoundedByTheSets(unittest.TestCase):
    # layered sets A and B print their wall types on a sheet of their own: every floor plan was refused for want
    # of a legend on its sheet

    def _plan(self, **kw):
        import test_a_wall_layer_is_named_or_asked as G
        pw = G._mod("lib.plan_walls", "floor_walls")
        G._takes(pw.floor_walls, "set_legend")
        dr, ws = G.tagged("A-WALL", 100, 120, 6, text="2")
        return pw.floor_walls(G.Page(dr, ws), scale_sheet=G.Sheet(G.VP((0, 0, 2000, 1500))), **kw)

    def test_without_the_sets_legend_it_is_refused_as_before(self):
        self.assertEqual(self._plan()["refusal"], "no wall legend on this sheet to bound a wall's thickness")

    def test_with_it_the_walls_are_read_and_the_bound_says_where_it_came_from(self):
        wl = _wl("thickest_in")
        t = wl.thickest_in([e for e, _p in _found(LEG2)], "SECOND FLOOR PLAN")
        self.assertEqual(t, (6.0, "wall type 2 on A-102"))
        res = self._plan(set_legend=t)
        self.assertIsNone(res["refusal"])
        self.assertEqual([(w["type"], w["lf"]) for w in res["walls"]], [("2", 10.0)])
        self.assertIn("the set's legend (wall type 2 on A-102)", res["thickness_bound"])

    def test_a_type_with_no_thickness_gives_no_bound_and_the_refusal_names_it(self):
        # layered set B: types 3 and 5 print no thickness (alternatives "OR EQUAL"): the thickest wall is not known, and
        # a bound from the others would miss the thick walls without a word
        wl = _wl("thickest_in", "entries")
        es = [e for e, _p in _found(LEG2)] + wl.entries(entry("5", "CAST IN PLACE CONCRETE SHEAR WALL", 100, 100, ["OR EQUAL"]), "A-300", 14)
        t = wl.thickest_in(es, "")
        self.assertEqual(t, (None, "no thickness was read from the set's wall legend for wall type 5"))
        res = self._plan(set_legend=t)
        self.assertEqual(res["refusal"], "no wall legend on this sheet to bound a wall's thickness, and no thickness was "
                                         "read from the set's wall legend for wall type 5")

    def test_a_legend_limited_to_other_floors_gives_no_bound(self):
        wl = _wl("thickest_in", "entries")
        cellar = [L("CELLAR WALL TYPES", 100, 60)] + entry("3", "INTERIOR CONCRETE WALL", 100, 100, ["(2 HOUR RATED)"], side_dims=['8"'])
        es = wl.entries(cellar, "A-099", 3)
        self.assertIsNone(wl.thickest_in(es, "SECOND FLOOR PLAN"))
        self.assertEqual(wl.thickest_in(es, "CELLAR FLOOR PLAN")[0], 8.0)


class AFullHeightTypeGoesToTheSlabQuestions(unittest.TestCase):

    def test_bottom_of_slab_types_are_handed_over_in_the_deck_questions_shape(self):
        wl = _wl("apply", "full_height_types")
        leg = ("A-300", 14, entry("1", "NON-BEARING PARTITION", 100, 400, ['1 LAYER OF 5/8" GYP. BD. EACH SIDE OF 2 1/2" METAL STUD'],
                                  above=["BOTTOM OF SLAB", "METAL RUNNER"]))
        rows = wl.apply(_found(leg), _wall_rows(4, tag="1"), track="filed")
        t = wl.full_height_types(rows)
        self.assertEqual([(x["tags"], x["sheet"], x["quote"]) for x in t], [(["1"], "A-300", "BOTTOM OF SLAB")])


class AWallNoTagReachesIsInTheTotal(unittest.TestCase):

    def test_its_length_is_a_type_not_shown_line(self):
        from lib import plan_takeoff_trades as tt
        res = _takeoff(_wall_rows(6, tagged=False))
        self.assertEqual(_qty(res), [("Walls, type not shown", 10.0)])
        tot = tt._wall_totals(res.lines, res.refused, {})
        self.assertIn(("Walls, type not shown", 10.0), [(t.item, t.qty) for t in tot])


WORDS = ['1 LAYER OF 5/8" GYPSUM BOARD', '2 LAYERS OF 1/2" GYPSUM BOARD', '3 5/8" METAL STUDS @16" O.C.',
         '6" STL STUDS @ 16" O.C.', '4" EIFS', '8" POURED CONCRETE', '7/8" RESILIENT CHANNEL', 'AIR / WATER BARRIER',
         '3" R-11 INSULATION IN WALL CAVITY']
TRUTH = [0.625, 1.0, 3.625, 6.0, 4.0, 8.0, 0.875, 0.0, 0.0]
NOISE = ['3" SPRAY FOAM', '2" MIN RIGID', '1" CORK', 'TAG #2) 4" EPS', '5/8" MAGIC PANEL', '2 1/2" ???', 'ROW OF METAL STUD @ 16" O.C.']


class NeverAWrongLayerSum(unittest.TestCase):
    N = 3000

    def test_random_entry_texts(self):
        wl = _wl("layer_sum")
        rng = random.Random(20261223)
        bad = []
        for n in range(self.N):
            k = rng.randint(1, 6)
            picks = [rng.randrange(len(WORDS)) for _ in range(k)]
            text = [WORDS[i] for i in picks]
            noisy = rng.random() < 0.4
            if noisy:
                text.insert(rng.randrange(len(text) + 1), rng.choice(NOISE))
            s = wl.layer_sum(text)[0]
            want = round(sum(TRUTH[i] for i in picks), 3)
            if s is not None and (noisy or abs(s - want) > 1e-6):
                bad.append((n, text, s, want))
        self.assertEqual(bad[:5], [], f"{len(bad)} of {self.N}")


if __name__ == "__main__":
    unittest.main()
