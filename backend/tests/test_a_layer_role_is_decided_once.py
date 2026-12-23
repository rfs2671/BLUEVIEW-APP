"""A LAYER'S ROLE IS DECIDED ONCE (ruled 2026-12-23, walls on any set; lib.plan_space_layers).

A layer is a wall, a door, glazing or a column by its own name - NCS (A-WALL, A-DOOR, A-GLAZ) or plainly, the whole name
one word of a closed vocabulary: WALL(S) / PARTITION(S), DOOR(S), WINDOW(S) / GLAZING, COLUMN(S) / COL(S). That one
decision is read by every rule: the wall count, the door jambs and the doorway joins, the room outlines, the structural
wall check and the openings that explain a gap. Layered set A names its layers plainly (PARTITION, DOORS, WINDOW): its
doorways were read as doors by one rule and as nothing by the next, so its framing gross left out every doorway header.

  * The same drawing reads the same whether its layers are named A-DOOR or DOORS.
  * A name that is not the whole word (DOOR TAGS, DOORS2, WINDOW-IDEN) is no role: the vocabulary is closed.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

import test_a_wall_broken_by_its_openings_is_one_wall as O  # noqa: E402

G = O.G

NAMES = {
    "A-WALL": "wall", "WALL": "wall", "WALLS": "wall", "PARTITION": "wall", "PARTITIONS": "wall", "X|PARTITION": "wall",
    "A-DOOR": "door", "DOOR": "door", "DOORS": "door", "X|DOORS": "door", "X$0$DOORS": "door",
    "A-GLAZ": "glaz", "WINDOW": "glaz", "WINDOWS": "glaz", "GLAZING": "glaz",
    "COLUMN": "column", "COLUMNS": "column", "COL": "column", "COLS": "column",
    "DOOR TAGS": None, "DOORS2": None, "WINDOW-IDEN": None, "A-DOOR-IDEN": None, "COLUMN GRID": None, "FIXT": None,
}


def a_doorway(door_layer):
    """A 6" wall broken by a 3'-0" doorway, the door drawn across it on `door_layer`, the wall tagged."""
    x0, g0, g1, x1 = 100.0, 300.0, 300.0 + 36 * O.Q, 600.0
    dd, w = O.tag_on("8", 200)
    return [O.piece(x0, g0), O.piece(g1, x1), O.door(g0, g1, layer=door_layer), dd], [w]


class ALayersRoleIsDecidedOnce(unittest.TestCase):

    def test_every_reader_names_a_layer_the_same(self):
        from lib.plan_space_layers import ncs_role_of, role_of
        from lib.plan_walls import opening_role
        got = {n: (role_of(n), ncs_role_of(n)) for n in NAMES}
        self.assertEqual(got, {n: (r, r) for n, r in NAMES.items()})
        self.assertEqual({n: opening_role(n) for n in NAMES},
                         {n: (r if r in ("door", "glaz") else None if r is None or r == "column" else r)
                          for n, r in NAMES.items()})

    def test_a_doorway_on_a_layer_named_doors_is_in_the_framing_gross(self):
        dr, words = a_doorway("DOORS")
        got = [(w["lf"], w["opening_lf"], w.get("type")) for w in O.walls(O.read(dr, words))]
        self.assertEqual(len(got), 1, got)
        self.assertAlmostEqual(got[0][1], 3.0, delta=0.05)

    def test_the_same_drawing_reads_the_same_under_either_name(self):
        strip = lambda res: [(w["axis"], w["lf"], w["opening_lf"], w["status"], w.get("type"), w["pieces"])
                             for w in O.walls(res)]
        a = strip(O.read(*a_doorway("A-DOOR")))
        b = strip(O.read(*a_doorway("DOORS")))
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
