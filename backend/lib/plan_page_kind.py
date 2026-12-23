"""Is a drawing page a picture (a scan)? Asked once, at index time, only of a page with no text of its own.

A scan is pictures over most of the page with almost nothing drawn on it: one image, or several strips that TOGETHER
cover it. A CAD sheet whose lettering is drawn as
lines has no text either and is not a scan."""
from __future__ import annotations

from typing import Iterable, Optional, Tuple

#: the images together must cover more than this share of the page
COVERS = 0.5
#: at most this many drawn lines, boxes and curves (a stamp or a border added to a scan)
ALMOST_NO_LINES = 20


def covered(boxes: Iterable[Tuple[float, float, float, float]]) -> float:
    """The area covered by boxes (x0, y0, x1, y1): their union, so an overlap counts once."""
    boxes = [b for b in boxes if b[2] > b[0] and b[3] > b[1]]
    xs = sorted({x for b in boxes for x in (b[0], b[2])})
    by_y = sorted(boxes, key=lambda b: b[1])
    area = 0.0
    for left, right in zip(xs, xs[1:]):
        height, reached = 0.0, None
        for x0, y0, x1, y1 in by_y:
            if x0 <= left and x1 >= right:
                if reached is None or y0 >= reached:
                    height, reached = height + y1 - y0, y1
                elif y1 > reached:
                    height, reached = height + y1 - reached, y1
        area += (right - left) * height
    return area


def is_picture(pdf_path: str, page_number: int) -> Optional[bool]:
    """True / False, or None when the page cannot be read: then nothing is claimed about it."""
    try:
        import pdfplumber

        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[page_number - 1]
            x0, top, x1, bottom = page.bbox
            area = (x1 - x0) * (bottom - top)
            shown = covered((max(im["x0"], x0), max(im["top"], top), min(im["x1"], x1), min(im["bottom"], bottom))
                            for im in page.images)
            if shown <= COVERS * area:
                return False
            return len(page.lines) + len(page.rects) + len(page.curves) <= ALMOST_NO_LINES
    except Exception:
        return None
