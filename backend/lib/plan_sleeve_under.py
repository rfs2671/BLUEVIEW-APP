"""WHAT LIES UNDER THE SLEEVES: the lines of the project's own sheets, kept by the reading so that a drawing is made without opening a drawing again.

Three sorts, all drawn pale under the sleeves:
  frame  the framing plan's lines (slab edge, beams, walls, columns), without its lettering, bars and notes;
  rooms  the architect's plan as the plumbing sheet itself draws it in grey behind its pipes: walls, doors, fixtures. Its own work is black and stays out.
  plan   the architect's own plan, for a floor whose walls no framing plan gave: its lines without lettering and hatches, or a picture of it when it is a scan.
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


# ── the architect's own plan ───────────────────────────────────────────────

_PICTURE, _DPI = b"GREY", 100
#: two lines this near (points) are one; a sheet's grey copy of the plan is moved this far each way, and must lie worse there than where its line-up puts it
_NEAR, _STEP, _BETTER = 2.0, 4.0, 1.1
#: of the greys of a scan: ink, also of a thin line
_DARK = 200


def plan(page) -> Optional[bytes]:
    """An architect's plan: its lines, thinned; a picture of a page that has none (a scan). None when it shows nothing."""
    data = frame(page.drawings)
    if data and len(unpack(data)[0]) >= FEWEST:
        return pack(_once(placed(data, None)))
    img = np.asarray(page.render((0.0, 0.0, page.width, page.height), _DPI).convert("L"), dtype=np.uint8)
    if (img < 200).mean() < 0.002:
        return None
    img = (img // 32) * 32 + 31                                                      # eight greys: it is a background
    return _PICTURE + np.array(img.shape[::-1], "<u4").tobytes() + np.array([page.width, page.height], "<f4").tobytes() + zlib.compress(img.tobytes(), 9)


def picture(data: bytes) -> Optional[Tuple[np.ndarray, Tuple[float, float]]]:
    """(the picture, the size of its page in points) of what `plan` kept of a scan; None for lines."""
    if data[:4] != _PICTURE:
        return None
    w, h = np.frombuffer(data, "<u4", 2, 4)
    size = np.frombuffer(data, "<f4", 2, 12)
    return np.frombuffer(zlib.decompress(data[20:]), np.uint8).reshape(int(h), int(w)), (float(size[0]), float(size[1]))


def _once(runs: Sequence[np.ndarray]) -> List[np.ndarray]:
    """Each line once, and points that lie on the way between their neighbours left out."""
    out, seen = [], set()
    for r in runs:
        keep = [r[0]]
        for a, b in zip(r[1:-1], r[2:]):
            p, q = a - keep[-1], b - keep[-1]
            n = float(np.hypot(*q))
            if n < 1e-6 or abs(float(p[0] * q[1] - p[1] * q[0])) / n > 0.12 or float(p @ q) < 0 or float(p @ p) > n * n:
                keep.append(a)
        q = np.array(keep + [r[-1]])
        k = min(tuple(np.round(q * 2).astype(int).ravel()), tuple(np.round(q[::-1] * 2).astype(int).ravel()))
        if k not in seen:
            seen.add(k)
            out.append(q)
    return out


def inside(runs: Sequence[np.ndarray], box: Sequence[float]) -> List[np.ndarray]:
    """The lines that touch a box; the rest of a page is not carried into a file that shows the box alone."""
    x0, y0, x1, y1 = box
    out = []
    for r in runs:
        a, b = np.minimum(r[:-1], r[1:]), np.maximum(r[:-1], r[1:])
        on = (a[:, 0] <= x1) & (b[:, 0] >= x0) & (a[:, 1] <= y1) & (b[:, 1] >= y0)
        if on.all():
            out.append(r)
            continue
        i = 0
        while i < len(on):
            j = i
            while j < len(on) and on[j]:
                j += 1
            if j > i:
                out.append(r[i:j + 1])
            i = j + 1
    return out


def _dots(runs: Sequence[np.ndarray], step: float) -> np.ndarray:
    a, b = np.concatenate([r[:-1] for r in runs]), np.concatenate([r[1:] for r in runs])
    n = np.ceil(np.hypot(*(b - a).T) / step).astype(int) + 1
    i = np.repeat(np.arange(len(a)), n)
    t = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)) / np.maximum(np.repeat(n, n) - 1, 1)
    return a[i] + (b - a)[i] * t[:, None]


def lies_true(copy: Sequence[np.ndarray], own: Sequence[np.ndarray]) -> bool:
    """Whether a sheet's grey copy of the architect's plan, laid on it by the sheet's line-up, lies on the architect's own lines: more of it does there than with the
    copy moved a little in any direction. How much does is no proof: the copy carries lettering and hatches that the plan's lines were kept without, so what is not so
    of the copy may still be so of the plan's own lines on the copy."""
    return bool(copy and own) and (_peaks(copy, own) or _peaks(own, copy))


def lies_true_on_picture(copy: Sequence[np.ndarray], pic: Tuple[np.ndarray, Tuple[float, float]]) -> bool:
    """The same of a scan of the architect's plan: more of the copy lies on what is dark in the picture than with the copy moved a little in any direction. A picture that is dark
    everywhere, or blank under the copy, proves nothing."""
    grey, (w, h) = pic
    if not copy:
        return False
    dark = grey < _DARK
    on = np.zeros((dark.shape[0] + 2, dark.shape[1] + 2), bool)                      # a dot of the picture round it too
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            on[dy:dy + dark.shape[0], dx:dx + dark.shape[1]] |= dark
    return _best(on, _dots(copy, 4.0), np.array([dark.shape[1] / w, dark.shape[0] / h]))


def _peaks(copy: Sequence[np.ndarray], own: Sequence[np.ndarray]) -> bool:
    p = np.floor(_dots(own, 1.0)).astype(np.int64)
    p -= (low := p.min(0))
    w, h = (int(v) + 3 for v in p.max(0))
    on = np.zeros((h + 2, w + 2), bool)                                              # where a line of the plan is, a point round it too
    for dx in (0, 1, 2):
        for dy in (0, 1, 2):
            on[p[:, 1] + dy, p[:, 0] + dx] = True
    return _best(on, _dots(copy, 4.0) - low, np.ones(2))


def _best(on: np.ndarray, q: np.ndarray, per_pt: np.ndarray) -> bool:
    """Whether more of the points `q` falls on the cells `on` (one cell of rim round them, `per_pt` cells to a point) where they are than moved a little."""
    q = q[:: len(q) // 20000 + 1]

    def share(dx, dy):
        x, y = (np.floor((q[:, k] + d) * per_pt[k]).astype(np.int64) + 1 for k, d in ((0, dx), (1, dy)))
        ok = (x >= 0) & (y >= 0) & (x < on.shape[1]) & (y < on.shape[0])
        return float(on[y[ok], x[ok]].sum()) / len(q)
    d = _STEP * 0.7071
    return share(0, 0) > _BETTER * max(share(a, b) for a, b in ((_STEP, 0), (-_STEP, 0), (0, _STEP), (0, -_STEP), (d, d), (d, -d), (-d, d), (-d, -d)))


def read(plumbing_pages: Sequence[dict], framing_pages: Sequence[dict], open_page, progress=None, plans: Sequence[dict] = ()) -> Dict[str, bytes]:
    """{page id: packed lines} of every sheet the floors stand on. A page that will not open is left out. `plans`: the architect's plans of floors without walls."""
    out: Dict[str, bytes] = {}
    todo = [(lambda pg: rooms(pg.drawings), p) for p in plumbing_pages] + [(lambda pg: frame(pg.drawings), p) for p in framing_pages] + [(plan, p) for p in plans]
    for i, (what, ref) in enumerate(todo):
        try:
            pg = open_page(ref)
            try:
                got = what(pg)
            finally:
                pg.close()
            if got:
                out[str(ref["page_id"])] = got
        except Exception:
            pass
        if progress:
            progress(i + 1, len(todo), f"{ref.get('sheet_number') or 'sheet'} kept")
    return out


__all__ = ["rooms", "frame", "plan", "picture", "inside", "lies_true", "lies_true_on_picture", "pack", "unpack", "placed", "read"]
