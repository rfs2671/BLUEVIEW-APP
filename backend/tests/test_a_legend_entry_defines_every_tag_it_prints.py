"""A LEGEND ENTRY DEFINES EVERY TAG IT PRINTS (2026-12-24; lib.plan_wall_legend.variants).

One entry often draws two symbols and says "TAG #x) ..." for each: each tag is its own type, made of what both share and of
its own layers, with its own thickness. The printed overall is the one whose layers add up to it. A thickness that cannot be
read is said so, never given. A wall a tag's leader reaches is never called untagged, nor put in a "no tag" question.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_an_answer_stands_wall_by_wall as A  # noqa: E402
from lib import plan_layer_questions as lq  # noqa: E402
from lib import plan_takeoff_trades as tt  # noqa: E402
from lib import plan_wall_legend as L  # noqa: E402


def page(main, second, text, overall=None, title="INTERIOR CONCRETE WALL", x=100.0, y=300.0):
    """One entry as a sheet prints it: its symbol, a second one under it, the title, the text, the overall over it."""
    out = [(main, (x, y, x + 10, y + 12)), (title, (x + 18, y, x + 200, y + 12))]
    if second:
        out.append((second, (x, y + 24, x + 14, y + 36)))
    for i, t in enumerate(text):
        out.append((t, (x + 18, y + 14 + 12 * i, x + 240, y + 25 + 12 * i)))
    if overall:
        out.append((overall, (x + 90, y - 60, x + 130, y - 50)))
    return out


def by_tag(lines):
    return {e.tag: e for e in L.entries(lines, "A-900", 9)}


FURRED = ["(4 HOUR RATED)", 'TAG #8B) 1 LAYER OF 5/8" GYPSUM', 'BOARD ON THE INTERIOR,', '7/8" FURRING', "FOLLOWING BY:",
          'TAG #8) 10" POURED CONCRETE WALL (SEE', "STRUCTURAL PLANS FOR REINFORCEMENT),", '1 LAYER OF 5/8" GYPSUM BOARD ON THE INTERIOR.']


class EveryTagOfAnEntry(unittest.TestCase):

    def test_one_followed_by_the_other(self):
        es = by_tag(page("8", "8B", FURRED, '1\'-0 1/8"'))
        self.assertEqual(sorted(es), ["8", "8B"])
        self.assertAlmostEqual(es["8B"].thick_in, 12.125, places=3)          # the printed overall is its layers' sum
        self.assertAlmostEqual(es["8"].thick_in, 10.625, places=3)
        self.assertIn("printed overall", es["8B"].thick_from)
        self.assertIn("layers", es["8"].thick_from)
        self.assertEqual(L.materials_of(es["8"]), ["concrete", "gypsum"])
        self.assertEqual(L.materials_of(es["8B"]), ["concrete", "furring", "gypsum"])

    def test_the_overall_drawn_for_the_plain_one(self):
        es = by_tag(page("8", "8B", FURRED, '10 5/8"'))
        self.assertAlmostEqual(es["8"].thick_in, 10.625, places=3)
        self.assertAlmostEqual(es["8B"].thick_in, 12.125, places=3)

    def test_two_alternatives_over_a_shared_wall(self):
        text = ['TAG #5) 4" EPS OVER WATERPROOFING.', 'TAG #5C) 2" RIGID INSULATION.', "FOLLOWED BY:", '12" POURED CONCRETE WALL']
        es = by_tag(page("5", "5C", text, '1\'-4"', title="EXTERIOR CONCRETE WALL"))
        self.assertAlmostEqual(es["5"].thick_in, 16.0, places=3)
        self.assertAlmostEqual(es["5C"].thick_in, 14.0, places=3)

    def test_a_thickness_that_is_not_exact_is_not_given(self):
        text = ['TAG #5) 4" EPS OVER WATERPROOFING.', 'TAG #5C) 4" min SPRAY FOAM.', "FOLLOWED BY:", '12" POURED CONCRETE WALL']
        es = by_tag(page("5", "5C", text, '1\'-4"', title="EXTERIOR CONCRETE WALL"))
        self.assertAlmostEqual(es["5"].thick_in, 16.0, places=3)
        self.assertIsNone(es["5C"].thick_in)
        self.assertTrue(es["5C"].layer_why)
        # ... and it does not take the bound on a wall's thickness away from the set
        self.assertEqual(L.thickest_in(list(es.values()))[0], 16.0)

    def test_a_tag_only_the_text_names(self):
        self.assertEqual(sorted(by_tag(page("8", None, FURRED, '1\'-0 1/8"'))), ["8", "8B"])

    def test_a_second_symbol_the_text_does_not_tell_apart(self):
        es = by_tag(page("3", "3A", ['1 LAYER OF 5/8" GYPSUM BOARD EACH SIDE OF', '3 5/8" METAL STUDS'], '4 7/8"', title="INTERIOR PARTITION"))
        self.assertEqual({t: e.thick_in for t, e in es.items()}, {"3": 4.875, "3A": 4.875})

    def test_another_entrys_tag_is_never_taken(self):
        # a "7" of another entry's own beside the text, or a tag that is no variant of this one
        es = by_tag(page("3", "7", ['1 LAYER OF 5/8" GYPSUM BOARD EACH SIDE OF', '3 5/8" METAL STUDS'], '4 7/8"', title="INTERIOR PARTITION"))
        self.assertEqual(sorted(es), ["3"])


class ATitleIsOnlyTheTitle(unittest.TestCase):

    def test_the_end_of_another_sentence_and_loose_commas_are_no_part_of_it(self):
        self.assertEqual(L.clean_title("AS PER S.12.) INTERIOR PARTITION/ STAIR PARTITION,"), "INTERIOR PARTITION/ STAIR PARTITION")
        self.assertEqual(L.clean_title("INTERIOR WALL (2 HOUR RATED),, FURRED"), "INTERIOR WALL (2 HOUR RATED), FURRED")


class ATaggedWallIsNeverCalledUntagged(unittest.TestCase):

    def test_a_wall_of_a_tag_the_legend_lacks(self):
        rows = A.rows_of([A.wall(1, unknown_tags=["2C"], why="tagged 2C, which the legend does not define (it defines 2)"), A.wall(2)])
        u = A.ask(rows)[0]
        self.assertEqual(u["covers"], [lq.wall_sig(rows[1])])
        res = tt.wall_lines(rows, [], {}, layer_answers={})
        got = {l.item: l for l in res.lines if l.basis.startswith("Gross")}
        self.assertAlmostEqual(got["Walls, type not shown"].qty, 20.0)
        other = [l for l in got.values() if "2C" in l.item + l.detail + l.evidence]
        self.assertEqual([l.qty for l in other], [20.0])
        self.assertNotIn("no wall-type tag reaches", other[0].detail + other[0].evidence)

    def test_a_wall_typed_by_a_variant_with_no_thickness_says_so(self):
        text = ['TAG #5) 4" EPS OVER WATERPROOFING.', 'TAG #5C) 4" min SPRAY FOAM.', "FOLLOWED BY:", '12" POURED CONCRETE WALL']
        leg = [(e, {"page_id": "l", "sheet_number": "A-900", "page_number": 9})
               for e in L.entries(page("5", "5C", text, '1\'-4"', title="EXTERIOR CONCRETE WALL"), "A-900", 9)]
        rows = A.rows_of([A.wall(1, "typed", "5C", thick=16.0, tags=("5C",))], leg)
        res = tt.wall_lines(rows, [], {}, layer_answers={})
        l = next(l for l in res.lines if l.item == "Wall type 5C" and l.basis.startswith("Gross"))
        self.assertIn("no exact thickness", l.note)


if __name__ == "__main__":
    unittest.main()
