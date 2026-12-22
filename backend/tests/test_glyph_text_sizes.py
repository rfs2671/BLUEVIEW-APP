"""A size printed in a font the PDF's text layer cannot name is read back from the font's own tables, or from the glyph's shape,
and is "not read" when neither is clear.

Synthetic one-page PDFs, written here: a Type0 / Identity-H TrueType font taken from three different families (DejaVu Sans, Serif
and Sans Mono, from matplotlib's data files), subset to the glyphs a size needs, in three conditions:
  text layer   a complete ToUnicode          (the ordinary export)
  font tables  no ToUnicode, the font's cmap kept (the Baily case: its ToUnicode listed 18 glyphs, none of a size)
  shape only   no ToUnicode, no cmap, no glyph names: only the outlines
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
    opts.glyph_names = False
    opts.hinting = False
    ss = subset.Subsetter(opts)
    ss.populate(text="0123456789x\"' " + LETTERS)
    ss.subset(f)
    # only the (3,1) format-4 table: the kind every CAD export writes, and the only one pdfminer reads without raising
    f["cmap"].tables = [t for t in f["cmap"].tables if (t.platformID, t.platEncID) == (3, 1) and t.format == 4]
    cmap = f.getBestCmap()
    gid = {chr(u): f.getGlyphID(n) for u, n in cmap.items()}
    if variant == "shape only":
        del f["cmap"]
    buf = io.BytesIO()
    f.save(buf)
    return buf.getvalue(), gid


def make_pdf(path: str, family: str, variant: str, strings=STRINGS, letters=True, line=False):
    font, gid = _font_bytes(family, variant)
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
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 300] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        4: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        5: (b"<< /Type /Font /Subtype /Type0 /BaseFont /SynthFont /Encoding /Identity-H /DescendantFonts [6 0 R]"
            + (b" /ToUnicode 9 0 R" if to_u else b"") + b" >>"),
        6: (b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /SynthFont /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) "
            b"/Supplement 0 >> /FontDescriptor 7 0 R /DW 600 /CIDToGIDMap /Identity >>"),
        7: b"<< /Type /FontDescriptor /FontName /SynthFont /Flags 4 /FontBBox [-200 -300 1200 1000] /ItalicAngle 0 "
           b"/Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 8 0 R >>",
        8: b"<< /Length %d /Length1 %d >>\nstream\n" % (len(font), len(font)) + font + b"\nendstream",
    }
    if to_u:
        objs[9] = b"<< /Length %d >>\nstream\n" % len(to_u) + to_u + b"\nendstream"
    out = b"%PDF-1.5\n"
    offs = {}
    for n in sorted(objs):
        offs[n] = len(out)
        out += b"%d 0 obj\n" % n + objs[n] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (max(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % offs[n] for n in range(1, max(objs) + 1))
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (max(objs) + 1, xref)
    Path(path).write_bytes(out)


def lines_of(pdf_path: str, *, shapes=False, fonts=None):
    """The text lines of page 1, read by pdfplumber after the glyph passes."""
    import pdfplumber
    from lib import plan_page as PP
    with pdfplumber.open(pdf_path) as pdf:
        pg = pdf.pages[0]
        stats = {}
        if shapes:
            G.decode_chars_by_font(pg)
            page = PP.open_page(pdf_path, 1)
            try:
                stats = G.decode_chars_by_shape(pg, lambda b: page.render(b, 600), fonts=fonts)
            finally:
                page.close()
            words = PP._word_boxes_by_direction(pg)
        else:
            words = PP._word_boxes_by_direction(pg)
        return sorted([(round(w[2]), w[0]) for w in words], key=lambda t: t[0]), stats


@unittest.skipUnless(_HAVE, "fontTools and matplotlib's font files are needed to build the synthetic fonts")
class SizesInUnnamedFonts(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def pdf(self, family, variant, **kw):
        p = str(Path(self.tmp.name) / f"{family}-{variant.replace(' ', '_')}.pdf")
        make_pdf(p, family, variant, **kw)
        return p

    def test_the_ordinary_export_reads_through_its_text_layer(self):
        for fam in FAMILIES:
            got, _ = lines_of(self.pdf(fam, "text layer"))
            self.assertEqual([t for _, t in got][:len(STRINGS)], STRINGS, fam)

    def test_a_font_with_no_text_layer_entry_is_read_from_its_own_tables(self):
        for fam in FAMILIES:
            p = self.pdf(fam, "font tables")
            import pdfplumber
            with pdfplumber.open(p) as pdf:
                self.assertTrue(any(c["text"].startswith("(cid:") for c in pdf.pages[0].chars), "the fixture must be unreadable to pdfminer")
            got, _ = lines_of(p)
            self.assertEqual([t for _, t in got][:len(STRINGS)], STRINGS, fam)
            self.assertEqual(got[len(STRINGS)][1], LETTERS, fam)       # letters are read the same way, exactly

    def test_a_font_with_only_outlines_is_read_from_the_glyph_shapes(self):
        if len(G.reference_fonts()) < 2:
            self.skipTest("only the bundled reference font is on this machine: no second reference font to read serif and mono shapes")
        for fam in FAMILIES:
            p = self.pdf(fam, "shape only")
            got, stats = lines_of(p, shapes=True)
            self.assertEqual([t for _, t in got][:len(STRINGS)], STRINGS, (fam, stats))

    def test_with_only_the_bundled_reference_font_nothing_is_read_wrong(self):
        from PIL import ImageFont
        import re
        only_bundled = [ImageFont.load_default(size=96)]
        want = "".join(STRINGS)
        for fam in FAMILIES:
            got, stats = lines_of(self.pdf(fam, "shape only"), shapes=True, fonts=only_bundled)
            text = "".join(t for _, t in got[:len(STRINGS)])
            toks = re.findall(r"\(cid:\d+\)|.", text)
            self.assertEqual(len(toks), len(want), fam)
            wrong = [(a, b) for a, b in zip(toks, re.findall(r".", want)) if not a.startswith("(cid:") and a != b]
            self.assertEqual(wrong, [], fam)                                  # unread is allowed; a wrong character is not
            self.assertGreaterEqual(sum(not t.startswith("(cid:") for t in toks), 0.6 * len(want), (fam, stats))

    def test_a_glyph_that_is_not_part_of_a_size_is_never_turned_into_one(self):
        for fam in FAMILIES:
            got, stats = lines_of(self.pdf(fam, "shape only"), shapes=True)
            letters = got[len(STRINGS)][1]
            import re
            self.assertEqual(re.sub(r"\(cid:\d+\)", "", letters), "", (fam, letters))      # every one is still unread

    def test_a_line_through_the_glyphs_does_not_change_what_is_read(self):
        if len(G.reference_fonts()) < 2:
            self.skipTest("only the bundled reference font is on this machine")
        for fam in FAMILIES:
            got, _ = lines_of(self.pdf(fam, "shape only", line=True), shapes=True)
            self.assertEqual([t for _, t in got][:len(STRINGS)], STRINGS, fam)

    def test_a_blob_is_not_a_digit(self):
        import numpy as np
        blob = np.zeros((60, 40), dtype=bool)
        blob[10:50, 5:35] = True
        self.assertIsNone(G.classify_glyph(blob)[0])
        self.assertIsNone(G.classify_glyph(np.zeros((60, 40), dtype=bool))[0])
