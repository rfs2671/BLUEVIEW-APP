"""Pages the app could not read are said, truthfully: how many of how many, which ones, and "ask for the original PDF"
only when most pages are pictures. A CAD sheet with its lettering drawn as lines is not a scan."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bson import ObjectId  # noqa: E402

import test_wall_confirm_routes as W  # noqa: E402
import test_plan_index_v3 as V  # noqa: E402

server = V.server


def _pdf(content: bytes, image: bool) -> str:
    """A one-page 1000 x 800 PDF: `content` drawn on it, and a 2x2 grey image it may place as /Im."""
    res = b"<< /XObject << /Im 5 0 R >> >>" if image else b"<< >>"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1000 800] /Contents 4 0 R /Resources " + res + b" >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8 /Length 4 >>"
            b"\nstream\n\x80\x80\x80\x80\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.write(fd, out)
    os.close(fd)
    return path


def _lines(n):
    return b" ".join(b"%d 10 m %d 700 l S" % (i, i) for i in range(10, 10 + n))


FULL = b"q 1000 0 0 800 0 0 cm /Im Do Q"
SCAN = lambda: _pdf(FULL, True)
SCAN_WITH_A_BORDER = lambda: _pdf(FULL + b" " + _lines(4), True)
LETTERING_AS_LINES = lambda: _pdf(_lines(400), False)
DRAWN_OVER_A_PICTURE = lambda: _pdf(FULL + b" " + _lines(400), True)
A_SMALL_LOGO = lambda: _pdf(b"q 100 0 0 80 0 0 cm /Im Do Q", True)


class APageIsAScanOnlyWhenItIsAPicture(unittest.TestCase):
    def test_the_rule(self):
        from lib import plan_page_kind as K
        for make, want in ((SCAN, True), (SCAN_WITH_A_BORDER, True), (LETTERING_AS_LINES, False),
                           (DRAWN_OVER_A_PICTURE, False), (A_SMALL_LOGO, False)):
            path = make()
            try:
                self.assertIs(K.is_picture(path, 1), want)
            finally:
                os.unlink(path)

    def test_an_unreadable_file_says_nothing(self):
        from lib import plan_page_kind as K
        self.assertIsNone(K.is_picture("no such file.pdf", 1))


def _strips(boxes, extra=b""):
    return _pdf(b" ".join(b"q %d 0 0 %d %d %d cm /Im Do Q" % (w, h, x, y) for x, y, w, h in boxes) + b" " + extra, True)


class AScanSavedAsStrips(unittest.TestCase):
    """Strips count together: the area they cover, not the sum of their areas."""

    def _picture(self, path):
        from lib import plan_page_kind as K
        try:
            return K.is_picture(path, 1)
        finally:
            os.unlink(path)

    def test_four_strips_cover_the_page(self):
        self.assertIs(self._picture(_strips([(0, y, 1000, 200) for y in (0, 200, 400, 600)])), True)

    def test_the_same_strip_drawn_four_times_is_not_the_page(self):
        self.assertIs(self._picture(_strips([(0, 0, 1000, 200)] * 4)), False)

    def test_the_covered_area_of_random_strips(self):
        from lib import plan_page_kind as K
        rng = random.Random(20261223)
        for case in range(300):
            boxes = []
            for _ in range(rng.randrange(0, 9)):
                x, y = rng.randrange(-4, 36), rng.randrange(-4, 28)
                boxes.append((x, y, x + rng.randrange(1, 36), y + rng.randrange(1, 28)))
            cells = {(i, j) for x0, y0, x1, y1 in boxes for i in range(x0, x1) for j in range(y0, y1)}
            self.assertEqual(K.covered(boxes), len(cells), (case, boxes))

    def test_random_strip_pages(self):
        rng = random.Random(7)
        for case in range(40):
            boxes = []
            for _ in range(rng.randrange(1, 7)):
                x, y = rng.randrange(0, 10) * 100, rng.randrange(0, 8) * 100
                boxes.append((x, y, rng.randrange(1, 11 - x // 100) * 100, rng.randrange(1, 9 - y // 100) * 100))
            cells = {(i, j) for x, y, w, h in boxes for i in range(x // 100, (x + w) // 100) for j in range(y // 100, (y + h) // 100)}
            self.assertIs(self._picture(_strips(boxes)), len(cells) > 40, (case, boxes))


class TheIndexDecidesItOnce(unittest.TestCase):
    def _index(self, path, text=""):
        db = V._Db()

        class _Resp:
            status_code = 200

            def json(self):
                return {"choices": [{"message": {"content": '{"sheet_number": "A-101"}'}, "finish_reason": "stop"}]}

        class _Client:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def post(self, *a, **k):
                return _Resp()

        async def noop(*a, **k):
            return "key"

        async def emb(t):
            return [0.1]

        async def no_ocr(*a, **k):
            return "", None

        layout = dict(V.AVectorPageIsOneCallAndItsSpecPageIsStillChunked.LAYOUT, text=text) if text else None
        with mock.patch.object(server, "db", db), mock.patch.object(server, "ServerHttpClient", _Client), \
                mock.patch.object(server, "_upload_page_jpeg_to_r2", noop), \
                mock.patch.object(server, "_upload_page_thumb_to_r2", noop), \
                mock.patch.object(server, "_upload_page_base_to_r2", noop), \
                mock.patch.object(server, "_generate_embedding", emb), \
                mock.patch.object(server, "record_vision_call", noop), \
                mock.patch.object(server, "_ocr_page_text", no_ocr):
            V._run(server._index_single_page(
                project_id="p1", company_id="c1", file_id="f1", file_name="A.pdf", file_hash="h", page_number=1,
                discipline="A", page_text=text, page_image_bytes=b"jpeg", layout=layout, pdf_path=path))
        os.unlink(path)
        return db.document_page_index.rows[0]

    def test_a_scan(self):
        self.assertIs(self._index(SCAN())["page_is_picture"], True)

    def test_lettering_drawn_as_lines(self):
        row = self._index(LETTERING_AS_LINES())
        self.assertIs(row["page_is_picture"], False)
        self.assertNotEqual(row["text_source"], "vector")

    def test_a_page_with_text_is_not_asked(self):
        row = self._index(SCAN(), V.AVectorPageIsOneCallAndItsSpecPageIsStillChunked.LAYOUT["text"])
        self.assertEqual(row["text_source"], "vector")
        self.assertNotIn("page_is_picture", row)


def _project(pages, superseded=()):
    """pages: (text_source, page_is_picture or None for an old row, sheet number or None)."""
    h = W.Harness()
    fid = ObjectId()
    h.db.project_files.docs.append({"_id": fid, "project_id": str(W.PROJ), "company_id": W.CO, "name": "A.pdf", "is_deleted": False})
    for i, (source, picture, sheet) in enumerate(pages):
        row = {"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(fid), "file_name": "A.pdf", "page_number": i + 1,
               "text_source": source, "sheet_number": sheet, "superseded_by": "x" if i in superseded else None}
        if picture is not None:
            row["page_is_picture"] = picture
        h.db.document_page_index.docs.append(row)
    return h


def _ask(h, who="admin"):
    return W.run(h.send(who, "GET", "plan-scan-check"))


TEXT = ("vector", None, "A-100")


class WhatIsSaid(unittest.TestCase):
    def test_some_pages_are_listed_by_sheet_or_page_number(self):
        h = _project([TEXT, ("sparse", False, "P-101"), ("none", False, None), TEXT, TEXT])
        self.assertEqual(_ask(h).json(), {"pages": 5, "unread": 2, "ocr": 0, "ask_for_original": False,
                                          "where": [{"file": "A.pdf", "pages": ["P-101", "page 3"]}], "where_ocr": []})

    def test_a_page_read_from_its_picture_is_its_own_count(self):
        got = _ask(_project([TEXT, ("ocr", True, "P-101"), ("none", False, None), TEXT])).json()
        self.assertEqual((got["unread"], got["ocr"]), (1, 1))
        self.assertEqual(got["where"], [{"file": "A.pdf", "pages": ["page 3"]}])
        self.assertEqual(got["where_ocr"], [{"file": "A.pdf", "pages": ["P-101"]}])

    def test_an_ocr_picture_page_counts_toward_the_original(self):
        got = _ask(_project([("ocr", True, None), ("ocr", True, None), TEXT])).json()
        self.assertEqual((got["unread"], got["ocr"], got["ask_for_original"]), (0, 2, True))

    def test_most_pictures_asks_for_the_original(self):
        h = _project([("ocr", True, None), ("none", True, None), TEXT])
        self.assertTrue(_ask(h).json()["ask_for_original"])

    def test_every_page_unread_lists_nothing(self):
        got = _ask(_project([("none", True, None), ("none", True, None)])).json()
        self.assertEqual((got["unread"], got["where"]), (2, []))
        got = _ask(_project([("ocr", True, None), ("ocr", True, None)])).json()
        self.assertEqual((got["ocr"], got["where_ocr"]), (2, []))

    def test_lettering_drawn_as_lines_is_never_a_scan(self):
        got = _ask(_project([("sparse", False, None), ("sparse", False, None), ("sparse", False, None)])).json()
        self.assertFalse(got["ask_for_original"])

    def test_an_old_row_is_counted_unread_and_never_called_a_picture(self):
        got = _ask(_project([("none", None, None), ("ocr", None, None), TEXT])).json()
        self.assertEqual((got["unread"], got["ocr"], got["ask_for_original"]), (1, 1, False))

    def test_nothing_read_yet_nothing_claimed(self):
        self.assertEqual(_ask(_project([])).json(), {"pages": 0, "unread": 0, "ocr": 0, "ask_for_original": False,
                                                     "where": [], "where_ocr": []})

    def test_an_old_replaced_page_and_a_deleted_file_are_not_counted(self):
        h = _project([("ocr", True, None), TEXT], superseded=(0,))
        h.db.document_page_index.docs.append({"_id": ObjectId(), "project_id": str(W.PROJ), "file_id": str(ObjectId()),
                                              "page_number": 1, "text_source": "ocr", "page_is_picture": True})
        got = _ask(h).json()
        self.assertEqual((got["pages"], got["unread"]), (1, 0))

    def test_a_pending_account_is_refused(self):
        self.assertEqual(_ask(_project([TEXT]), "pending_pm").status_code, 403)


if __name__ == "__main__":
    unittest.main()
