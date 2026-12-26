"""The words of a page are read from its content stream with the drawn paths taken out. What is left has to draw the same text whatever program wrote
the file: most of them put a dictionary in the stream itself (`/Span <</MCID 0>> BDC`), and a dictionary that is no longer closed swallows every word
after it."""
import random

import pytest

from lib import plan_text as T
from lib.plan_page import PlanPage


def pdf(path, stream: bytes):
    """A one-page file with this content stream, uncompressed."""
    parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
             b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 400]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>/Properties<</MC0 6 0 R>>>>>>",
             b"<</Length %d>>\nstream\n%s\nendstream" % (len(stream), stream), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", b"<</Type/OCG/Name(A)>>"]
    out, at = b"%PDF-1.5\n", []
    for n, p in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, p)
    end = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(parts) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(parts) + 1, end)
    path.write_bytes(out)
    return str(path)


def words(path):
    return sorted(w[0] for w in PlanPage(path, 1).directed_words)


OPENINGS = [b"/OC <</Type/OCG/Name(A WALL)>> BDC", b"/Span <</MCID 0>> BDC", b"/Artifact <</Type /Pagination /BBox [1 2 3 4] >> BDC", b"/P <</MCID 0/ActualText<FEFF0041>>>BDC",
            b"/OC /MC0 BDC", b"/P <</A <</B 1>>>> BDC", b"/Span<</ActualText(a \\) >> 1 2 m)>>BDC"]


@pytest.mark.parametrize("opening", OPENINGS)
def test_the_words_after_a_dictionary_in_the_stream_are_read(opening, tmp_path):
    stream = opening + b"\n1 w 10 10 m 90 10 l 90 90 l h S\nBT /F1 12 Tf 50 300 Td (SCALE) Tj ET\n5 5 20 20 re f\nBT /F1 12 Tf 50 200 Td (P-201) Tj ET\nEMC\n"
    assert words(pdf(tmp_path / "a.pdf", stream)) == ["P-201", "SCALE"]


@pytest.mark.parametrize("kept", OPENINGS + [b"BT [(A)-3<0041>-20(B)] TJ ET", b"BT (1 2 m 3 4 l) Tj ET", b"<<0041>>", b"/F1 7.5 Tf 1 0 0 1 5 6 cm"])
def test_what_draws_no_path_is_left_exactly_as_it_was(kept):
    assert T.without_paths(kept) == kept


@pytest.mark.parametrize("seed", range(30))
def test_random_streams_read_the_same_words_as_the_whole_page(seed, tmp_path):
    r = random.Random(seed)
    out, want = [], []
    for n in range(r.randint(3, 25)):
        k = r.random()
        if k < 0.3:
            out.append(r.choice(OPENINGS))
            out.append(b"EMC")
        elif k < 0.7:
            out.append(r.choice([b"%d %d m %d %d l S", b"%d %d %d %d re f", b"%d %d m 1 2 %d %d 5 6 c h B"]) % tuple(r.randint(1, 300) for _ in range(4)))
        else:
            want.append(f"W{n}")
            out.append(b"BT /F1 9 Tf %d %d Td (W%d) Tj ET" % (r.randint(20, 500), 10 + n * 14, n))
    path = pdf(tmp_path / "a.pdf", r.choice([b"\n", b" ", b"\r\n"]).join(out))
    import pdfplumber
    with pdfplumber.open(path) as f:
        plain = sorted(w["text"] for w in f.pages[0].extract_words())
    assert words(path) == plain == sorted(want)
