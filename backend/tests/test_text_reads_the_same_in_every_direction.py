"""A line of lettering reads the same whichever way it runs, and a page reads the same wherever its box starts.

Drawn pages only. The letter's SIZE was the height of its box on the page: on a line that runs up the sheet that is its
step along the line, a 12" was read 1/2", and a bar spacing was wrong with nothing said. A page whose box starts away
from 0,0 gave every place that far off the sheet."""
from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_text as pt, sheet_index  # noqa: E402

PROPORTIONAL, EVEN = 0, 1
_WIDE = {'"': .355, "'": .191, "-": .333, ".": .278, " ": .278, "@": 1.015}


def make_pdf(ops, box=(0, 0, 800, 600), rotate=0):
    s = "\n".join(ops)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [{' '.join(map(str, box))}] /Rotate {rotate} /Contents 4 0 R "
            f"/Resources << /Font << /F0 5 0 R /F1 6 0 R >> >> >>",
            f"<< /Length {len(s)} >>\nstream\n{s}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    return (out + f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(b"%010d 00000 n \n" % a for a in at)
            + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode())


def lettered(font, deg, pieces, x, y, size=10.0):
    """One line from (x, y) running `deg` degrees up from level. A piece is words, a stacked fraction (n, d, share of the
    size), or words of another size standing on the same line (words, share)."""
    co, si = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    ops, u = [], 0.0

    def width(t, z):
        return z * sum(.6 if font == EVEN else _WIDE.get(c, .556 if c.isdigit() else .7) for c in t)

    def put(t, u, v, z):
        ops.append(f"BT /F{font} {z} Tf {co:.8f} {si:.8f} {-si:.8f} {co:.8f} {x + u * co - v * si:.3f} {y + u * si + v * co:.3f} Tm "
                   f"({t}) Tj ET")
    for p in pieces:
        if isinstance(p, str):
            put(p, u, 0, size)
            u += width(p, size)
        elif len(p) == 2:
            put(p[0], u, 0, size * p[1])
            u += width(p[0], size * p[1])
        else:
            n, d, share = p
            z = size * share
            put(n, u, .36 * size, z)
            put(d, u, -(.36 if share == 1 else .1) * size, z)
            u += max(width(n, z), width(d, z))
    return ops


def read(font, deg, lines, **page):
    r = math.radians(deg)
    ops = []
    for i, p in enumerate(lines):
        k = 50 * (i - (len(lines) - 1) / 2)
        ops += lettered(font, deg, p, 400 + math.sin(r) * k - 40 * math.cos(r), 300 - math.cos(r) * k - 40 * math.sin(r))
    L = pt.page_layouts(make_pdf(ops, **page), with_tables=False)[0]
    return [t for b in L["blocks"] for t in b["lines"]]


WHOLE = [['12" O.C.'], ['14" WIDE'], ['18" MIN.'], ['#5@12" T'], ['#4 @ 12" O.C.'], ["12'-2\" COURT"]]
FRACTIONS = [(["6", ("1", "2", .5), '" GWB'], '6 1/2" GWB'), (["11", ("7", "8", .5), '" TJI'], '11 7/8" TJI'),
             (["6", ("1", "2", 1), '" GWB'], '6 1/2" GWB'), (["11", ("7", "8", 1), '" TJI'], '11 7/8" TJI')]


class EveryDirection(unittest.TestCase):
    def test_a_whole_figure_is_never_made_a_fraction(self):
        for font in (PROPORTIONAL, EVEN):
            for deg in (0, 90, 180, 270, 45, 135, -30):
                with self.subTest(font=font, deg=deg):
                    self.assertEqual(read(font, deg, WHOLE), [p[0] for p in WHOLE])

    def test_a_stacked_fraction_is_still_one(self):
        for font in (PROPORTIONAL, EVEN):
            for deg in (0, 90, 180, 270, 45, 135, -30):
                with self.subTest(font=font, deg=deg):
                    self.assertEqual(read(font, deg, [p for p, _ in FRACTIONS]), [t for _, t in FRACTIONS])

    def test_on_a_page_that_is_turned(self):
        for turn in (90, 180, 270):
            for deg in (0, 90, 180, 270):
                with self.subTest(turn=turn, deg=deg):
                    self.assertEqual(read(PROPORTIONAL, deg, WHOLE, rotate=turn), [p[0] for p in WHOLE])

    def test_the_height_is_the_height_of_the_lettering(self):
        import io
        import pdfplumber
        level = None
        for deg in (0, 90, 180, 270, 45, 20):
            with pdfplumber.open(io.BytesIO(make_pdf(lettered(PROPORTIONAL, deg, ["M1W2.'"], 400, 300)))) as pdf:
                got = [pt.lettering_height(c) for c in pdf.pages[0].chars]
            level = level or got
            for g in got:
                self.assertAlmostEqual(g, level[0], places=2)


class AFractionMayOpenItsLine(unittest.TestCase):
    """3/4" with no whole inches before it was a 3, and then a 4": a false figure."""

    def test_it_is_read_whole(self):
        for share in (1, .5):
            for font in (PROPORTIONAL, EVEN):
                for deg in (0, 90, 180, 270, 45):
                    with self.subTest(share=share, font=font, deg=deg):
                        self.assertEqual(read(font, deg, [[("3", "4", share), '" PLYWOOD'], [("5", "16", share), '"']]),
                                         ['3/4" PLYWOOD', '5/16"'])

    def test_two_rows_of_figures_are_two_figures(self):
        for deg in (0, 90):
            for down in (11, 15):
                r = math.radians(deg)
                ops = lettered(PROPORTIONAL, deg, ["3"], 400, 300)
                ops += lettered(PROPORTIONAL, deg, ['4" PLYWOOD'], 400 + down * math.sin(r), 300 - down * math.cos(r))
                L = pt.page_layouts(make_pdf(ops), with_tables=False)[0]
                with self.subTest(deg=deg, down=down):
                    self.assertEqual(L["text"].split("\n"), ["3", '4" PLYWOOD'])


class AWallSectionKeepsItsBoards(unittest.TestCase):

    def test_a_fraction_taller_than_wide_is_a_figure_across_the_page(self):
        """Read whole, a 5/8" is one tall line: taken for a height, a wall of 5/8 + 3 1/2 + 5/8 was its stud alone."""
        from lib import plan_wall_legend as wl
        for tall in (13.1, 22.4):                       # a fraction's own shape; then a height printed up the sheet
            row = [('5/8"', (150, 200, 156.2, 200 + tall)), ('3 1/2"', (170, 200, 181, 200 + tall)),
                   ('5/8"', (195, 200, 201.2, 200 + tall))]
            title = [("9", (100, 402, 108, 411)), ("INTERIOR PARTITION", (116, 400, 180, 409))]
            with self.subTest(tall=tall):
                e = wl.entries(title + row, "A-400", 45)[0]
                self.assertEqual([round(d[0], 3) for d in e.dims], [0.625, 3.5, 0.625] if tall < 20 else [])
                self.assertEqual(e.thick_in, 4.75 if tall < 20 else None)


class AFractionIsProvenByWhereItsHalvesStand(unittest.TestCase):
    def test_small_digits_on_the_line_are_a_number(self):
        for deg in (0, 90):
            with self.subTest(deg=deg):
                self.assertEqual(read(PROPORTIONAL, deg, [["SPACED ", ("12", .6), '" APART']]), ['SPACED 12" APART'])

    def test_a_small_one_needs_no_inch_mark_to_be_seen(self):
        for deg in (0, 90, 180, 270):
            with self.subTest(deg=deg):
                self.assertEqual(read(PROPORTIONAL, deg, [["NOT LESS THAN ", ("3", "8", .5), " INCH"]]), ["NOT LESS THAN 3/8 INCH"])

    def test_digits_one_over_the_other_that_no_drawing_prints_as_a_fraction_get_no_slash(self):
        self.assertNotIn("/", " ".join(read(PROPORTIONAL, 90, [["NOTE ", ("9", "7", .5), " HERE"]])))


class APageStartsAtItsOwnCorner(unittest.TestCase):
    """The same sheet, its box at 0,0 and its box elsewhere: every place on it is the same."""
    RULES = [f"{x0} {y0} m {x1} {y1} l S" for x0, y0, x1, y1 in
             [(100, y, 340, y) for y in (100, 180, 260, 340)] + [(x, 100, x, 340) for x in (100, 160, 220, 280, 340)]]

    def _pages(self, rotate):
        ops = self.RULES + ["BT /F0 12 Tf 500 400 Td (SEE 3/A-402) Tj ET", "BT /F0 12 Tf 0 1 -1 0 600 200 Tm (FIRE WALL) Tj ET"]
        ox, oy = -1296, 864
        moved = ["1 0 0 1 %d %d cm" % (ox, oy)] + ops
        d = Path(tempfile.mkdtemp())
        (d / "at0.pdf").write_bytes(make_pdf(ops, rotate=rotate))
        (d / "off.pdf").write_bytes(make_pdf(moved, box=(ox, oy, ox + 800, oy + 600), rotate=rotate))
        return str(d / "at0.pdf"), str(d / "off.pdf")

    def test_the_layout(self):
        for rotate in (0, 90, 270):
            with self.subTest(rotate=rotate):
                a, b = (pt.page_layout_at(p, 1) for p in self._pages(rotate))
                self.assertEqual([x["text"] for x in a["blocks"]], [x["text"] for x in b["blocks"]])
                for key in ("blocks", "ocr_grids", "tables"):
                    self.assertEqual(len(a[key]), len(b[key]))
                    for x, y in zip(a[key], b[key]):
                        for p, q in zip(x["bbox"], y["bbox"]):
                            self.assertAlmostEqual(p, q, places=2, msg=key)
                self.assertTrue(a["ocr_grids"], "the drawn grid without words is not found")
                self.assertIsNone(a.get("origin"))
                self.assertTrue(b.get("origin"), "that the box starts elsewhere is still said")

    def test_the_words_and_callouts_of_the_sheet_viewer(self):
        for rotate in (0, 90, 270):
            with self.subTest(rotate=rotate):
                a, b = (sheet_index.build_page_index(p, 0) for p in self._pages(rotate))
                self.assertIn("SEE", [w["text"] for w in a["words"]])
                for key in ("words", "callouts"):
                    self.assertEqual(a[key], b[key])
                self.assertTrue(a["callouts"])

    def test_the_title_strip(self):
        for first, second in [self._pages(0)]:
            a, b = (pt.title_region(pt.page_layout_at(p, 1, with_tables=False)) for p in (first, second))
            self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
