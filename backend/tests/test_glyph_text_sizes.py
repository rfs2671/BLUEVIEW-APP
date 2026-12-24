"""A size printed in a font the PDF's text layer cannot name is read back from the font's own Unicode cmap or standard glyph names,
and is "not read" otherwise: a glyph's shape is never used (operator 2026-12-22: a wrong character is worse than an unread one).

Synthetic one-page PDFs, written here: a Type0 / Identity-H TrueType font taken from three different families (DejaVu Sans, Serif
and Sans Mono, from matplotlib's data files), subset to the glyphs a size needs, in these conditions:
  text layer   a complete ToUnicode          (the ordinary export)
  font tables  no ToUnicode entry for a size, the font's Unicode cmap kept (the Baily case)
  shape only   no ToUnicode, no cmap, no glyph names: only the outlines          -> stays unread
  mac only     only a Macintosh Roman (1,0) cmap                                  -> stays unread
  odd names    no cmap, a post table naming glyphs with names no standard gives   -> stays unread
  two subsets  two fonts with one base name and different subset tags: the one with tables is never lent to the other
No font file is committed; the tests skip, saying why, when fontTools or matplotlib is not installed."""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "smoke_test")
os.environ.setdefault("JWT_SECRET", "smoke_test_secret")

try:
    from fontTools import subset
    from fontTools.ttLib import TTFont
    import matplotlib
    _FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    _HAVE = _FONT_DIR.is_dir()
except Exception:                                                       # pragma: no cover
    _HAVE = False

from lib import plan_glyph_text as G  # noqa: E402

FAMILIES = ["DejaVuSans.ttf", "DejaVuSerif.ttf", "DejaVuSansMono.ttf"]
STRINGS = ['12"x14"', '30"x18"', '8"x20"', "0123456789", '6"x6"', "10x12"]
LETTERS = "BAHRSE"          # glyphs that are not part of a size


def _font_bytes(family: str, variant: str):
    """(font file bytes, {char: gid}) subset to a size's glyphs and a few letters, with the tables the variant keeps."""
    f = TTFont(str(_FONT_DIR / family))
    opts = subset.Options()
    opts.layout_features = []
    opts.name_IDs = []
    opts.notdef_outline = True
    opts.glyph_names = variant in ("glyph names", "odd names")
    opts.hinting = False
    ss = subset.Subsetter(opts)
    ss.populate(text="0123456789x\"' " + LETTERS)
    ss.subset(f)
    # only the (3,1) format-4 table: the kind every CAD export writes, and the only one pdfminer reads without raising
    f["cmap"].tables = [t for t in f["cmap"].tables if (t.platformID, t.platEncID) == (3, 1) and t.format == 4]
    cmap = f.getBestCmap()
    gid = {chr(u): f.getGlyphID(n) for u, n in cmap.items()}
    if variant in ("shape only", "odd names", "glyph names"):
        del f["cmap"]
    if variant == "odd names":
        for tag in ("GDEF", "GSUB", "GPOS", "gasp", "FFTM"):
            if tag in f:
                del f[tag]
        order = f.getGlyphOrder()
        new = [".notdef"] + [f"zz{i}" for i in range(1, len(order))]
        f.setGlyphOrder(new)
        f["glyf"].glyphOrder = new
        f["glyf"].glyphs = {n: f["glyf"].glyphs[o] for n, o in zip(new, order)}
        f["hmtx"].metrics = {n: f["hmtx"].metrics[o] for n, o in zip(new, order)}
        f["post"].formatType = 2.0
        f["post"].extraNames = []
        f["post"].mapping = {}
    if variant == "mac only":
        from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
        t = CmapSubtable.newSubtable(0)
        t.platformID, t.platEncID, t.language = 1, 0, 0
        t.cmap = {ord(c): f.getGlyphName(g) for c, g in gid.items() if ord(c) < 256}
        f["cmap"].tables = [t]
    buf = io.BytesIO()
    f.save(buf)
    return buf.getvalue(), gid


def make_pdf(path: str, family: str, variant: str, strings=STRINGS, letters=True, line=False, second=None):
    """`second` = (variant, BaseFont name): a second font F2, whose strings are drawn after the first font's."""
    font, gid = _font_bytes(family, variant)
    base1 = "SynthFont" if second is None else "ABCDEF+SynthFont"
    ops = []
    y = 260
    for s in list(strings) + ([LETTERS] if letters else []):
        hexs = "".join(f"{gid[ch]:04X}" for ch in s)
        ops.append(f"BT /F1 16 Tf 30 {y} Td <{hexs}> Tj ET")
        if line:
            ops.append(f"0.2 0.2 0.8 RG 0.5 w 25 {y + 5} m 200 {y + 5} l S")
        y -= 30
    content = "\n".join(ops).encode()
    to_u = ""
    if variant in ("text layer", "font tables"):
        # "font tables" is the Baily case: a ToUnicode that names a few glyphs and not the digits of a size
        keep = list(gid.items()) if variant == "text layer" else [(c, g) for c, g in gid.items() if c in "BAH"]
        pairs = "\n".join(f"<{g:04X}> <{ord(ch):04X}>" for ch, g in keep)
        to_u = (f"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def "
                f"1 begincodespacerange <0000> <FFFF> endcodespacerange {len(list(keep))} beginbfchar\n{pairs}\nendbfchar "
                f"endcmap CMapName currentdict /CMap defineresource pop end end").encode()
    nfont = 1 if second is None else 2
    f2 = None
    if second is not None:
        font2, gid2 = _font_bytes(family, second[0])
        # F2 prints the same glyph ids as F1 (the same subset), but its own program has no cmap
        f2 = (font2, second[1])
        y2 = y
        ops2 = []
        for s_ in strings:
            hexs = "".join(f"{gid2[ch]:04X}" for ch in s_)
            ops2.append(f"BT /F2 16 Tf 220 {y2 + 30 * len(strings) + 30} Td <{hexs}> Tj ET")
            y2 -= 30
        content = content + b"\n" + "\n".join(ops2).encode()
    fonts_res = "/F1 5 0 R" + (" /F2 10 0 R" if f2 else "")
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 300] /Contents 4 0 R /Resources << /Font << " + fonts_res.encode() + b" >> >> >>",
        4: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        5: (b"<< /Type /Font /Subtype /Type0 /BaseFont /" + base1.encode() + b" /Encoding /Identity-H /DescendantFonts [6 0 R]"
            + (b" /ToUnicode 9 0 R" if to_u else b"") + b" >>"),
        6: (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /" + base1.encode() + b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
            b"/Supplement 0 >> /FontDescriptor 7 0 R /DW 600 /CIDToGIDMap /Identity >>"),
        7: b"<< /Type /FontDescriptor /FontName /" + base1.encode() + b" /Flags 4 /FontBBox [-200 -300 1200 1000] /ItalicAngle 0 "
           b"/Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 8 0 R >>",
        8: b"<< /Length %d /Length1 %d >>\nstream\n" % (len(font), len(font)) + font + b"\nendstream",
    }
    if to_u:
        objs[9] = b"<< /Length %d >>\nstream\n" % len(to_u) + to_u + b"\nendstream"
    if f2:
        b2 = f2[1].encode()
        objs[10] = b"<< /Type /Font /Subtype /Type0 /BaseFont /" + b2 + b" /Encoding /Identity-H /DescendantFonts [11 0 R] >>"
        objs[11] = (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /" + b2 + b" /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
                    b"/Supplement 0 >> /FontDescriptor 12 0 R /DW 600 /CIDToGIDMap /Identity >>")
        objs[12] = (b"<< /Type /FontDescriptor /FontName /" + b2 + b" /Flags 4 /FontBBox [-200 -300 1200 1000] /ItalicAngle 0 "
                    b"/Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 13 0 R >>")
        objs[13] = b"<< /Length %d /Length1 %d >>\nstream\n" % (len(f2[0]), len(f2[0])) + f2[0] + b"\nendstream"
    out = b"%PDF-1.5\n"
    offs = {}
    for n in sorted(objs):
        offs[n] = len(out)
        out += b"%d 0 obj\n" % n + objs[n] + b"\nendobj\n"
    xref = len(out)
    top = max(objs) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % top
    out += b"".join((b"%010d 00000 n \n" % offs[n]) if n in offs else b"0000000000 65535 f \n" for n in range(1, top))
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (top, xref)
    Path(path).write_bytes(out)


def lines_of(pdf_path: str):
    """The text lines of page 1 (x, text) as the page reader returns them, after the glyph pass."""
    import pdfplumber
    from lib import plan_page as PP
    with pdfplumber.open(pdf_path) as pdf:
        pg = pdf.pages[0]
        words = PP._word_boxes_by_direction(pg)
        return sorted([(round(w[2]), w[0]) for w in words], key=lambda t: t[0]), {}


def _unread(text: str) -> bool:
    import re
    return bool(re.search(r"\(cid:\d+\)", text))


@unittest.skipUnless(_HAVE, "fontTools and matplotlib's font files are needed to build the synthetic fonts")
class SizesInUnnamedFonts(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def pdf(self, family, variant, **kw):
        p = str(Path(self.tmp.name) / f"{family}-{variant.replace(' ', '_')}.pdf")
        make_pdf(p, family, variant, **kw)
        return p

    def texts(self, p):
        return [t for _, t in lines_of(p)[0]]

    def test_the_ordinary_export_reads_through_its_text_layer(self):
        for fam in FAMILIES:
            self.assertEqual(self.texts(self.pdf(fam, "text layer"))[:len(STRINGS)], STRINGS, fam)

    def test_a_font_with_no_text_layer_entry_is_read_from_its_own_tables(self):
        import pdfplumber
        for fam in FAMILIES:
            p = self.pdf(fam, "font tables")
            with pdfplumber.open(p) as pdf:
                self.assertTrue(any(c["text"].startswith("(cid:") for c in pdf.pages[0].chars), "the fixture must be unreadable to pdfminer")
            got = self.texts(p)
            self.assertEqual(got[:len(STRINGS)], STRINGS, fam)
            self.assertEqual(got[len(STRINGS)], LETTERS, fam)

    def test_standard_glyph_names_are_read_when_there_is_no_cmap(self):
        for fam in FAMILIES:
            got = self.texts(self.pdf(fam, "glyph names"))
            self.assertEqual(got[:len(STRINGS)], STRINGS, fam)

    def test_a_font_with_only_outlines_stays_unread(self):
        for fam in FAMILIES:
            got = self.texts(self.pdf(fam, "shape only"))
            for t in got:
                self.assertTrue(_unread(t), (fam, t))
            import re
            self.assertEqual(re.sub(r"\(cid:\d+\)", "", "".join(got)), "", fam)       # no character guessed from the outline

    def test_glyph_names_nobody_standardised_stay_unread(self):
        for fam in FAMILIES:
            for t in self.texts(self.pdf(fam, "odd names")):
                self.assertTrue(_unread(t), (fam, t))

    def test_a_macintosh_roman_cmap_is_never_read(self):
        for fam in FAMILIES:
            for t in self.texts(self.pdf(fam, "mac only")):
                self.assertTrue(_unread(t), (fam, t))

    def test_the_tables_of_one_subset_are_not_lent_to_another_of_the_same_name(self):
        for fam in FAMILIES:
            p = self.pdf(fam, "font tables", strings=['12"x14"'], letters=False, second=("shape only", "GHIJKL+SynthFont"))
            got = self.texts(p)
            self.assertIn('12"x14"', got, fam)                                            # the font with tables is read
            other = [t for t in got if t != '12"x14"']
            self.assertTrue(other and all(_unread(t) for t in other), (fam, got))        # the other subset is not

    def test_two_fonts_with_one_full_name_keep_only_what_both_read_alike(self):
        for fam in FAMILIES:
            p = self.pdf(fam, "font tables", strings=['12"x14"'], letters=False, second=("shape only", "ABCDEF+SynthFont"))
            got = self.texts(p)
            other = [t for t in got if t != '12"x14"']
            self.assertFalse(any(not _unread(t) for t in other), (fam, got))
