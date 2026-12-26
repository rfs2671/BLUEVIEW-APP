"""WHAT LIES UNDER THE SLEEVES: the lines of the project's own sheets, kept by the reading so that a drawing is made without opening a drawing again.

Two sorts, both drawn pale under the sleeves:
  frame  the framing plan's lines (slab edge, beams, walls, columns), without its lettering, bars and notes;
  rooms  the architect's plan as the plumbing sheet itself draws it in grey behind its pipes: walls, doors, fixtures. Its own work is black and stays out.
A sheet with no grey background gives no rooms; nothing is guessed for it.

Kept small: points to 1/20 of a page point, packed. Pure: a page's drawings in, plain data out."""
from __future__ import annotations

import re
import zlib
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

STEP = 20.0                      # parts of a point kept
FEWEST = 300                     # grey lines from which a sheet has a background
SMALL_PT = 2.0                   # a framing plan's drawing smaller than this is a dot of a hatch
_NOT_FRAME = re.compile(r"TEXT|ANNO|DIM|COORD|REBAR|STRESS|HATCH|TTLB|TITLE|GRID|NOTE|SYMB|TAG|DEFPOINT", re.I)


def _curve(it, n: int = 6) -> List[Tuple[float, float]]:
    p0, a, b, p3 = it[1:5]
    out = []
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        out.append(tuple(u ** 3 * p0[k] + 3 * u * u * t * a[k] + 3 * u * t * t * b[k] + t ** 3 * p3[k] for k in (0, 1)))
    return out


def _runs(drawings: Sequence[dict]) -> List[List[Tuple[float, float]]]:
    """The drawn lines as runs of points: segments that go on from one another are one run."""
    out: List[List[Tuple[float, float]]] = []
    for d in drawings:
        run: List[Tuple[float, float]] = []
        for it in d.get("items") or ():
            if it[0] == "l":
                a, more = it[1], [tuple(it[2][:2])]
            elif it[0] == "c" and len(it) >= 5:
                a, more = it[1], _curve(it)
            else:
                continue
            if run and abs(run[-1][0] - a[0]) < 0.06 and abs(run[-1][1] - a[1]) < 0.06:
                run += more
            else:
                if len(run) > 1:
                    out.append(run)
                run = [tuple(a[:2])] + more
        if len(run) > 1:
            out.append(run)
    return out


def _grey(c: Any) -> bool:
    if not c or len(c) < 3:
        return False
    v = [float(x) for x in c[:3]]
    return max(v) - min(v) <= 12 and 90 <= sum(v) / 3 <= 215


#: a filled letter is drawn round its outline: an I has few sides and an S many, and a word is kept whole or it is nonsense
LETTER_ITEMS = 1000


def _letter_size(d: dict) -> bool:
    r = d.get("rect")
    return bool(r) and max(r[2] - r[0], r[3] - r[1]) < LETTER_PT


def rooms(drawings: Sequence[dict]) -> Optional[bytes]:
    """The grey background of a plumbing sheet; None when it has none."""
    got = [d for d in drawings if _grey(d.get("colour")) and not (d.get("filled") and len(d.get("items") or ()) > (LETTER_ITEMS if _letter_size(d) else 8))]
    runs = _runs(got)
    return pack(runs) if sum(len(r) - 1 for r in runs) >= FEWEST else None


def frame(drawings: Sequence[dict]) -> Optional[bytes]:
    """A framing plan's lines without letters, bars and hatches."""
    got = []
    for d in drawings:
        r = d.get("rect")
        if d.get("filled") or not r or max(r[2] - r[0], r[3] - r[1]) < SMALL_PT or _NOT_FRAME.search(str(d.get("layer") or "").split("|")[-1]):
            continue
        got.append(d)
    runs = _without_letters(_runs(got))
    return pack(runs) if runs else None


LETTER_PT = 15.0                 # strokes that touch one another and stay in a box this size are a letter or a mark, not a part of the frame


def _without_letters(runs: Sequence[Sequence[Tuple[float, float]]]) -> List[Sequence[Tuple[float, float]]]:
    """The lines without small things that stand alone: some offices draw their letters as strokes on the layers of the frame."""
    parent = list(range(len(runs)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    at: Dict[Tuple[int, int], int] = {}
    for i, r in enumerate(runs):
        for p in (r[0], r[-1]):
            k = (round(p[0] * 2), round(p[1] * 2))
            if k in at:
                parent[find(i)] = find(at[k])
            else:
                at[k] = i
    box: Dict[int, List[float]] = {}
    for i, r in enumerate(runs):
        xs, ys = [p[0] for p in r], [p[1] for p in r]
        b = box.setdefault(find(i), [min(xs), min(ys), max(xs), max(ys)])
        b[:] = [min(b[0], *xs), min(b[1], *ys), max(b[2], *xs), max(b[3], *ys)]
    return [r for i, r in enumerate(runs) if max(box[find(i)][2] - box[find(i)][0], box[find(i)][3] - box[find(i)][1]) >= LETTER_PT]


def pack(runs: Sequence[Sequence[Tuple[float, float]]]) -> bytes:
    """Runs of points as bytes: how many points each has, then all points, to 1/20 pt."""
    keep = []
    for r in runs:
        q = np.clip(np.round(np.asarray(r, float) * STEP), 0, 65535).astype("<u2")
        same = np.concatenate([[True], (np.diff(q.astype(int), axis=0) != 0).any(axis=1)])
        q = q[same]
        if len(q) > 1:
            keep.append(q)
    n = np.array([len(q) for q in keep], "<u4")
    pts = np.concatenate(keep) if keep else np.zeros((0, 2), "<u2")
    return zlib.compress(np.array([len(n)], "<u4").tobytes() + n.tobytes() + pts.tobytes(), 6)


def unpack(data: bytes) -> Tuple[np.ndarray, np.ndarray]:
    """(all points, page points n x 2; where each run ends)"""
    raw = zlib.decompress(data)
    k = int(np.frombuffer(raw, "<u4", 1)[0])
    n = np.frombuffer(raw, "<u4", k, 4)
    pts = np.frombuffer(raw, "<u2", offset=4 + 4 * k).reshape(-1, 2).astype(float) / STEP
    return pts, np.cumsum(n)


def placed(data: bytes, reg: Optional[Dict[str, Any]], shift=(0.0, 0.0)) -> List[np.ndarray]:
    """The runs on the drawing's sheet: through the sheet's line-up (as lib.plan_stacks.to_arch), then moved by `shift`."""
    from lib.plan_align import quarter
    from lib.plan_lineup import scale_of
    pts, ends = unpack(data)
    r = reg or {}
    pts = quarter(pts, int(r.get("rotation") or 0)) * scale_of(r) - np.array([float(r.get("dx") or 0.0), float(r.get("dy") or 0.0)]) + np.array(shift)
    return [q for q in np.split(pts, ends[:-1]) if len(q) > 1]


def read(plumbing_pages: Sequence[dict], framing_pages: Sequence[dict], open_page, progress=None) -> Dict[str, bytes]:
    """{page id: packed lines} of every sheet the floors stand on. A page that will not open is left out."""
    out: Dict[str, bytes] = {}
    todo = [(rooms, p) for p in plumbing_pages] + [(frame, p) for p in framing_pages]
    for i, (what, ref) in enumerate(todo):
        try:
            pg = open_page(ref)
            try:
                got = what(pg.drawings)
            finally:
                pg.close()
            if got:
                out[str(ref["page_id"])] = got
        except Exception:
            pass
        if progress:
            progress(i + 1, len(todo), f"{ref.get('sheet_number') or 'sheet'} kept")
    return out


__all__ = ["rooms", "frame", "pack", "unpack", "placed", "read"]
