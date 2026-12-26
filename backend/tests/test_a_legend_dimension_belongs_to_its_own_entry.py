"""A WALL LEGEND'S DIMENSION BELONGS TO THE ENTRY IT IS DRAWN FOR (2026-12-24, lib.plan_wall_legend._sections).

A sheet draws every entry's section one way: beside the text, above the title or below it. With two rows of entries the
figures between the rows are the upper entry's on one sheet and the lower entry's on another. A type took the thickness
printed for the type above it (10 3/4" for a 6" partition), and 522 feet of correctly drawn walls were said not to agree
with the legend. Generated lines only: no PDF.
"""
from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("APP_BASE_URL", "https://app.levelog.com")

from lib import plan_wall_legend as wl  # noqa: E402

COL, ROW = 325.0, 810.0


def L(text, x, y, w=None, h=11.0):
    return (text, (x, y, x + (w if w is not None else 4.6 * len(text)), y + h))


def frac(v):
    w, r = int(v), v - int(v)
    n = {0.125: "1/8", 0.25: "1/4", 0.375: "3/8", 0.5: "1/2", 0.625: "5/8", 0.75: "3/4", 0.875: "7/8"}.get(r, "")
    return (f"{w} {n}" if w and n else n or str(w)) + '"'


def figure(v, x, y):
    """A printed figure, across the page. A lone fraction is drawn as many programs keep it: its raised numerator is a
    line of its own over the start of the denominator."""
    t = frac(v)
    if t[0] in "1357" and t[1:2] == "/":
        n, d = t.split("/")
        return [(n, (x, y - 3, x + 3.3, y + 4)), (d, (x, y, x + 6.4, y + 11))]
    # a whole inch stands taller than it is wide; a mixed number holds a stacked fraction
    return [(t, (x, y, x + (6.3 if len(t) <= 2 else 10.0 if len(t) <= 6 else 13.0), y + (7.0 if len(t) <= 2 else 13.0)))]


def sheet(rows, side, x0=75.0, top=600.0):
    """rows: [[(tag, title, stud, boards each side), ...] per row]. The section of an entry holds its boards and stud in
    one or two rows of figures and the overall in the row farthest from the section."""
    out, thick = [], {}
    for r, row in enumerate(rows):
        for c, (tag, title, stud, n) in enumerate(row):
            x, y = x0 + c * COL, top + r * ROW
            out += [L(tag, x, y + 10, w=16, h=16), L(title, x + 46, y), L("INTERIOR (2HR FIRE RATED)", x + 46, y + 11),
                    L("UL DESIGN NO. U4" + str(10 + c), x + 46, y + 24)]
            total = stud + 2 * n * 0.625
            thick[tag] = total
            base = y + 480 if side == "below" else y - 330
            ys = (base, base + 7, base + 15) if side == "below" else (base + 15, base + 8, base)
            out += figure(stud, x + 90, ys[0]) + figure(total, x + 90, ys[2])
            for k in range(n):
                out += figure(0.625, x + 68 - 7 * k, ys[1]) + figure(0.625, x + 111 + 7 * k, ys[1])
            sec = y + 200 if side == "below" else y - 250
            out += [L(f"{n} LAYERS GYPSUM BOARD", x + 150, sec), L(f'{frac(stud)} METAL STUD 16" O.C.', x + 150, sec + 90)]
    return out, thick


WALLS = [("W1", "WALL TYPE 1", 6.0, 1), ("W2", "WALL TYPE 2", 6.0, 3)]
PARTS = [("P1", "PARTITION TYPE 1", 3.5, 1), ("P2", "PARTITION TYPE 2", 3.5, 2)]


class ADimensionBelongsToItsOwnEntry(unittest.TestCase):

    def read(self, lines):
        return {e.tag: e.thick_in for e in wl.entries(lines, "A-500", 24)}

    def test_sections_drawn_below_their_titles(self):
        # the figures between the two rows are the upper entries'; P2 took W2's 9 3/4"
        lines, thick = sheet([WALLS, PARTS], "below", top=151.0)
        self.assertEqual(self.read(lines), thick)

    def test_sections_drawn_above_their_titles(self):
        lines, thick = sheet([WALLS, PARTS], "above")
        self.assertEqual(self.read(lines), thick)

    def test_a_sheet_that_does_not_prove_the_side_gives_no_thickness(self):
        # only the figures BETWEEN the two rows are printed: they may be either row's
        lines, thick = sheet([WALLS, PARTS], "below", top=151.0)
        lines = [l for l in lines if not (l[1][1] > 1000 and wl.dim_only(l[0]))]
        got = self.read(lines)
        self.assertIsNone(got["P1"])
        self.assertIsNone(got["P2"])

    def test_a_layer_is_never_the_walls_thickness(self):
        # a section whose overall is not printed, and one figure of 1 5/8": a layer, no wall is that thin
        lines = [L("P4", 75, 610, w=16, h=16), L("PARTITION TYPE 4", 121, 600), ('1 5/8"', (150, 300, 172, 311))]
        self.assertIsNone(self.read(lines)["P4"])

    def test_random_legends_never_give_a_wrong_thickness(self):
        rng = random.Random(24)
        read = 0
        for n in range(150):
            nr, nc = rng.randint(1, 3), rng.randint(1, 5)
            k = iter(range(1, 99))
            rows = [[(f"{rng.choice('PW')}{next(k)}", rng.choice(("WALL TYPE", "PARTITION TYPE")) + f" {r}{c}",
                      rng.choice((2.5, 3.625, 3.5, 6.0)), rng.randint(1, 3)) for c in range(nc)] for r in range(nr)]
            side = rng.choice(("above", "below"))
            lines, thick = sheet(rows, side, top=151.0 if side == "below" else 600.0)
            for tag, got in self.read(lines).items():
                if got is not None:
                    self.assertEqual(got, thick[tag], (n, side, tag, nr, nc))
                    read += 1
        self.assertGreater(read, 300)


if __name__ == "__main__":
    unittest.main()
