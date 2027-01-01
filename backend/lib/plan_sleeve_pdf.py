"""A SMALL PDF WRITER for the sleeve sheets: vector lines, circles and text on pages of any size, nothing else.

Points, x right, y DOWN from the page's top left corner (the frame every plan reader here uses). Text is Helvetica, which every PDF reader has, so no
font travels in the file; what a western font cannot print becomes "?". The same input always gives the same bytes.

Pure Python and zlib. Pictures of a sheet are made from the PDF itself (lib.plan_sleeve_sheet.picture), so what is seen is what is downloaded."""
from __future__ import annotations

import math
import zlib
from functools import lru_cache
from typing import Any, List, Optional, Sequence, Tuple

Color = Tuple[float, float, float]
#: widths of the printed characters 32..255 of the two fonts (thousandths of the size), as published with the fonts
_WIDTHS = {
    "F1": [int(v) for v in """
    278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278
    500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500
    278 556 500 722 500 500 500 334 260 334 584 761 556 350 222 556 333 1000 556 556 333 1000 667 333 1000 350 611 350 350 222 222 333 333 350 556 1000 333 1000 500 333 944
    350 500 667 278 333 556 556 556 556 260 556 333 737 370 556 584 333 737 333 400 584 333 333 333 556 537 278 333 333 365 556 834 834 834 611 667 667 667 667 667 667 1000
    722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889 500 556 556 556 556 278 278 278 278 556
    556 556 556 556 556 556 584 611 556 556 556 556 500 556 500""".split()],
    "F2": [int(v) for v in """
    278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278
    556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556
    333 611 556 778 556 556 500 389 280 389 584 761 556 350 278 556 500 1000 556 556 333 1000 667 333 1000 350 611 350 350 278 278 500 500 350 556 1000 333 1000 556 333 944
    350 500 667 278 333 556 556 556 556 280 556 333 737 370 556 584 333 737 333 400 584 333 333 333 611 556 278 333 333 365 556 834 834 834 611 722 722 722 722 722 722 1000
    722 667 667 667 667 278 278 278 278 722 722 778 778 778 778 778 584 778 722 722 722 722 667 667 611 556 556 556 556 556 556 889 556 556 556 556 556 278 278 278 278 611
    611 611 611 611 611 611 584 611 611 611 611 611 556 611 556""".split()],
}
#: signs the font has under another code
_SAY = str.maketrans({"\u2212": "-", "\u2192": "to", "\u2033": '"', "\u2032": "'", "\u00a0": " ", "\u2300": "\u00f8", "\u2264": "<=", "\u2265": ">="})


def encoded(text: Any) -> bytes:
    return str(text if text is not None else "").translate(_SAY).replace("\n", " ").encode("cp1252", "replace")


@lru_cache(maxsize=20000)
def _units(text: str, bold: bool) -> int:
    w = _WIDTHS["F2" if bold else "F1"]
    return sum(w[c - 32] for c in encoded(text) if c >= 32)


def width(text: Any, size: float, bold: bool = False) -> float:
    return _units(str(text if text is not None else ""), bool(bold)) * size / 1000.0


def wrap(text: Any, size: float, room: float, bold: bool = False) -> List[str]:
    """The text in lines no wider than `room`; a word longer than a line is cut."""
    out: List[str] = []
    line = ""
    for word in str(text or "").split():
        while width(word, size, bold) > room and len(word) > 1:
            n = next((k for k in range(len(word) - 1, 1, -1) if width(word[:k], size, bold) <= room), 1)
            if line:
                out.append(line)
                line = ""
            out.append(word[:n])
            word = word[n:]
        trial = f"{line} {word}" if line else word
        if line and width(trial, size, bold) > room:
            out.append(line)
            line = word
        else:
            line = trial
    return out + [line] if line else out


def _n(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Page:
    """One page: what is drawn, in order."""

    def __init__(self, w: float, h: float):
        self.w, self.h = float(w), float(h)
        self.ops: List[bytes] = []
        self._state: tuple = ()
        self.pictures: List[tuple] = []

    # ── ink ────────────────────────────────────────────────────────────────
    def _pen(self, color: Color, w: float, dash: Sequence[float]):
        s = (tuple(color), w, tuple(dash or ()))
        if s != self._state:
            self.ops.append((" ".join(_n(c) for c in color) + f" RG {_n(w)} w [" + " ".join(_n(d) for d in s[2]) + "] 0 d").encode())
            self._state = s

    def line(self, pts: Sequence[Sequence[float]], color: Color = (0, 0, 0), w: float = 0.5, dash: Sequence[float] = (), closed: bool = False):
        self._pen(color, w, dash)
        self.ops.append((" ".join(f"{_n(x)} {_n(self.h - y)} {'l' if i else 'm'}" for i, (x, y) in enumerate(pts)) + (" s" if closed else " S")).encode())

    def polygon(self, pts, fill: Optional[Color] = None, color: Optional[Color] = None, w: float = 0.5, dash: Sequence[float] = ()):
        if color is not None:
            self._pen(color, w, dash)
        path = " ".join(f"{_n(x)} {_n(self.h - y)} {'l' if i else 'm'}" for i, (x, y) in enumerate(pts)) + " h"
        if fill is not None:
            path = " ".join(_n(c) for c in fill) + " rg " + path
        self.ops.append((path + (" B" if fill is not None and color is not None else " f" if fill is not None else " S")).encode())

    def rect(self, x0, y0, x1, y1, fill=None, color=None, w=0.5, dash=()):
        self.polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill, color, w, dash)

    def circle(self, x, y, r, fill=None, color=None, w=0.5, dash=()):
        if color is not None:
            self._pen(color, w, dash)
        k, Y = 0.5522847 * r, self.h - y
        n = _n
        path = (f"{n(x + r)} {n(Y)} m {n(x + r)} {n(Y + k)} {n(x + k)} {n(Y + r)} {n(x)} {n(Y + r)} c {n(x - k)} {n(Y + r)} {n(x - r)} {n(Y + k)} {n(x - r)} {n(Y)} c "
                f"{n(x - r)} {n(Y - k)} {n(x - k)} {n(Y - r)} {n(x)} {n(Y - r)} c {n(x + k)} {n(Y - r)} {n(x + r)} {n(Y - k)} {n(x + r)} {n(Y)} c h")
        if fill is not None:
            path = " ".join(n(c) for c in fill) + " rg " + path
        self.ops.append((path + (" B" if fill is not None and color is not None else " f" if fill is not None else " S")).encode())

    def text(self, x, y, text, size=8.0, color: Color = (0, 0, 0), bold=False, angle=0.0, anchor="start"):
        """`y` is the letters' foot. `angle`: degrees, counter-clockwise as seen on the page. `anchor`: start | middle | end."""
        raw = encoded(text)
        if not raw.strip():
            return
        a = math.radians(angle)
        c, s = math.cos(a), math.sin(a)
        back = {"middle": 0.5, "end": 1.0}.get(anchor, 0.0) * width(text, size, bold)
        X, Y = x - back * c, self.h - (y + back * s)
        body = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
        head = " ".join(_n(v) for v in color) + f" rg BT /{'F2' if bold else 'F1'} {_n(size)} Tf {c:.4f} {s:.4f} {-s:.4f} {c:.4f} {_n(X)} {_n(Y)} Tm ("
        self.ops.append(head.encode() + body + b") Tj ET")

    # ── many lines at once (a plan laid under the sheet) ────────────────────
    def clip(self, x0, y0, x1, y1):
        self.ops.append(f"q {_n(x0)} {_n(self.h - y1)} {_n(x1 - x0)} {_n(y1 - y0)} re W n".encode())
        self._state = ()

    def unclip(self):
        self.ops.append(b"Q")
        self._state = ()

    def lines(self, runs: Sequence[Any], color: Color, w: float):
        """`runs`: point arrays (n x 2), page points."""
        self._pen(color, w, ())
        out = []
        for r in runs:
            q = r.tolist() if hasattr(r, "tolist") else r
            out.append(f"{q[0][0]:.1f} {self.h - q[0][1]:.1f} m " + " ".join(f"{x:.1f} {self.h - y:.1f} l" for x, y in q[1:]))
            if len(out) >= 400:
                self.ops.append(("\n".join(out) + " S").encode())
                out = []
        if out:
            self.ops.append(("\n".join(out) + " S").encode())


    def picture(self, grey: Any, x0: float, y0: float, x1: float, y1: float):
        """A grey picture (an array of rows of bytes) in a box of the page."""
        self.pictures.append(grey)
        self.ops.append(f"q {_n(x1 - x0)} 0 0 {_n(y1 - y0)} {_n(x0)} {_n(self.h - y1)} cm /P{len(self.pictures)} Do Q".encode())


def write(pages: Sequence[Page], title: str = "", subject: str = "") -> bytes:
    """The file."""
    objs: List[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    def said(t: str) -> bytes:
        return b"<" + (b"\xfe\xff" + str(t).encode("utf-16-be")).hex().upper().encode() + b">"
    n_pages = len(pages)
    add(b"<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /DisplayDocTitle true >> >>")
    kids = " ".join(f"{6 + 2 * i} 0 R" for i in range(n_pages))
    add(f"<< /Type /Pages /Kids [{kids}] /Count {n_pages} >>".encode())
    add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    add(b"<< /Title " + said(title) + b" /Subject " + said(subject) + b" /Producer " + said("LeveLog") + b" >>")
    first = 6 + 2 * n_pages                       # the pictures come after the pages
    pictures = [g for p in pages for g in p.pictures]
    for i, p in enumerate(pages):
        mine = " ".join(f"/P{k} {first + k - 1} 0 R" for k in range(1, len(p.pictures) + 1))
        first += len(p.pictures)
        add((f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_n(p.w)} {_n(p.h)}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> {f'/XObject << {mine} >> ' if mine else ''}>> "
             f"/Contents {7 + 2 * i} 0 R >>").encode())
        body = zlib.compress(b"1 J 1 j\n" + b"\n".join(p.ops), 6)
        add(f"<< /Length {len(body)} /Filter /FlateDecode >>\nstream\n".encode() + body + b"\nendstream")
    for g in pictures:
        body = zlib.compress(g.tobytes(), 6)
        add(f"<< /Type /XObject /Subtype /Image /Width {g.shape[1]} /Height {g.shape[0]} /ColorSpace /DeviceGray /BitsPerComponent 8 /Length {len(body)} /Filter /FlateDecode >>\nstream\n".encode() + body + b"\nendstream")
    out, at = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n"), []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{a:010d} 00000 n \n".encode() for a in at)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info 5 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return bytes(out)


__all__ = ["Page", "write", "width", "wrap", "encoded"]
