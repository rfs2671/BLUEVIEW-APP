"""Is a drawing page a picture (a scan)? Asked once, at index time, only of a page with no text of its own.

A scan is one image over most of the page with almost nothing drawn on it. A CAD sheet whose lettering is drawn as
lines has no text either and is not a scan."""
from __future__ import annotations

from typing import Optional

#: one image must cover more than this share of the page
COVERS = 0.5
#: at most this many drawn lines, boxes and curves (a stamp or a border added to a scan)
ALMOST_NO_LINES = 20


def is_picture(pdf_path: str, page_number: int) -> Optional[bool]:
    """True / False, or None when the page cannot be read: then nothing is claimed about it."""
    try:
        import pdfplumber

        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[page_number - 1]
            x0, top, x1, bottom = page.bbox
            area = (x1 - x0) * (bottom - top)
            biggest = max((max(0.0, min(im["x1"], x1) - max(im["x0"], x0))
                           * max(0.0, min(im["bottom"], bottom) - max(im["top"], top)) for im in page.images), default=0.0)
            if biggest <= COVERS * area:
                return False
            return len(page.lines) + len(page.rects) + len(page.curves) <= ALMOST_NO_LINES
    except Exception:
        return None
