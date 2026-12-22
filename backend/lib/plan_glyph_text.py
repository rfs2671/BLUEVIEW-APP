"""Text a PDF prints with glyphs its text layer cannot name, read back without OCR and without a paid call.

A CAD export often sets its numbers in a font whose text layer has no entry for the glyph: the reader (pdfminer
under pdfplumber) then returns "(cid:631)" for the character instead of "1". One sheet set printed every sleeve size
that way (the PDF's ToUnicode table listed 18 glyphs, none of them a digit of a size). Two layers read such a glyph,
in this order, and a glyph neither reads stays "(cid:N)" so the caller can say the text was not read:

  1. THE FONT'S OWN TABLES (exact). The font program embedded in the PDF has its own cmap (unicode -> glyph id) and,
     often, glyph names ("one", "zero", "quotedbl"). For a Type0 font whose CIDs are glyph ids (Identity, or a
     CIDToGIDMap), the glyph id of the cid is looked up backwards in those tables. Nothing is guessed. A glyph id
     that two embedded fonts of one name give different characters is not read.

  2. THE GLYPH'S SHAPE (a match, accepted only when it is unique and clear). For a font with no usable table the glyph
     is cropped from the rendered page and compared with the same character drawn from reference fonts. Only a
     single, high-score, high-margin character that is part of a printed size (digits, x, the inch and foot marks)
     is accepted; anything else, and anything a letter looks as much like, stays unread.

Pure functions over a pdfplumber page (layer 1) and over a rendered crop (layer 2). No network, no model, no new
dependency (pdfminer, pypdfium2 and Pillow come with pdfplumber).
"""
from __future__ import annotations

import re
import struct
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

CID_RE = re.compile(r"^\(cid:(\d+)\)$")

#: glyph names -> the character, for the characters a printed size is made of (and the letters near them)
_NAMES = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
          "eight": "8", "nine": "9", "x": "x", "X": "X", "quotedbl": '"', "quotesingle": "'", "quoteright": "'",
          "quotedblright": '"', "minute": "'", "second": '"', "hyphen": "-", "minus": "-", "multiply": "x",
          "period": ".", "comma": ",", "slash": "/", "space": " "}


# ── 1. the font's own tables ───────────────────────────────────────────────

def _tables(data: bytes) -> Dict[str, Tuple[int, int]]:
    if len(data) < 12:
        return {}
    if data[:4] == b"ttcf":
        off = struct.unpack(">I", data[12:16])[0]
    else:
        off = 0
    n = struct.unpack(">H", data[off + 4:off + 6])[0]
    out = {}
    for i in range(n):
        rec = data[off + 12 + 16 * i:off + 28 + 16 * i]
        if len(rec) < 16:
            break
        tag, _cs, o, ln = struct.unpack(">4sIII", rec)
        out[tag.decode("latin-1")] = (o, ln)
    return out


def _cmap_gid_to_unicode(data: bytes, tab: Tuple[int, int]) -> Dict[int, int]:
    """gid -> unicode from the best cmap subtable (a glyph reached by two characters keeps the lowest)."""
    o, ln = tab
    t = data[o:o + ln]
    if len(t) < 4:
        return {}
    n = struct.unpack(">H", t[2:4])[0]
    subs = []
    for i in range(n):
        if 4 + 8 * i + 8 > len(t):
            break
        pid, eid, so = struct.unpack(">HHI", t[4 + 8 * i:12 + 8 * i])
        subs.append((pid, eid, so))
    rank = {(3, 10): 0, (3, 1): 1, (0, 4): 2, (0, 3): 3, (0, 2): 4, (0, 1): 5, (0, 0): 6, (1, 0): 7}
    subs = [s for s in subs if (s[0], s[1]) in rank or s[0] == 0]
    subs.sort(key=lambda s: rank.get((s[0], s[1]), 9))
    out: Dict[int, int] = {}
    for pid, eid, so in subs[:1]:
        s = t[so:]
        fmt = struct.unpack(">H", s[:2])[0] if len(s) >= 2 else -1
        m: Dict[int, int] = {}
        if fmt == 0 and len(s) >= 262:
            for c in range(256):
                g = s[6 + c]
                if g:
                    m[c] = g
        elif fmt == 4:
            segx2 = struct.unpack(">H", s[6:8])[0]
            seg = segx2 // 2
            end = struct.unpack(f">{seg}H", s[14:14 + segx2])
            start = struct.unpack(f">{seg}H", s[16 + segx2:16 + 2 * segx2])
            delta = struct.unpack(f">{seg}h", s[16 + 2 * segx2:16 + 3 * segx2])
            rng_off = 16 + 3 * segx2
            rng = struct.unpack(f">{seg}H", s[rng_off:rng_off + segx2])
            for k in range(seg):
                for c in range(start[k], end[k] + 1):
                    if c == 0xFFFF:
                        continue
                    if rng[k] == 0:
                        g = (c + delta[k]) & 0xFFFF
                    else:
                        p = rng_off + 2 * k + rng[k] + 2 * (c - start[k])
                        if p + 2 > len(s):
                            continue
                        g = struct.unpack(">H", s[p:p + 2])[0]
                        if g:
                            g = (g + delta[k]) & 0xFFFF
                    if g:
                        m[c] = g
        elif fmt == 6:
            first, cnt = struct.unpack(">HH", s[6:10])
            for k in range(cnt):
                g = struct.unpack(">H", s[10 + 2 * k:12 + 2 * k])[0]
                if g:
                    m[first + k] = g
        elif fmt == 12:
            ng = struct.unpack(">I", s[12:16])[0]
            for k in range(min(ng, 20000)):
                a, b, g0 = struct.unpack(">III", s[16 + 12 * k:28 + 12 * k])
                for c in range(a, min(b, a + 70000) + 1):
                    m[c] = g0 + (c - a)
        for c, g in m.items():
            if g not in out or c < out[g]:
                out[g] = c
    return out


def _post_names(data: bytes, tab: Tuple[int, int]) -> Dict[int, str]:
    """gid -> glyph name from a post table format 2.0 (others carry no names)."""
    o, ln = tab
    t = data[o:o + ln]
    if len(t) < 34 or struct.unpack(">I", t[:4])[0] != 0x00020000:
        return {}
    n = struct.unpack(">H", t[32:34])[0]
    idx = struct.unpack(f">{n}H", t[34:34 + 2 * n])
    p = 34 + 2 * n
    names: List[str] = []
    while p < len(t):
        k = t[p]
        names.append(t[p + 1:p + 1 + k].decode("latin-1"))
        p += 1 + k
    out = {}
    for g, i in enumerate(idx):
        if i >= 258 and i - 258 < len(names):
            out[g] = names[i - 258]
    return out


def font_gid_chars(data: bytes) -> Dict[int, str]:
    """{glyph id: character} an embedded sfnt (TrueType / OpenType) names for the glyphs of a printed size and for letters:
    from its cmap, else from its glyph names. {} when the file is not one or names nothing."""
    try:
        tabs = _tables(data)
        out: Dict[int, str] = {}
        if "cmap" in tabs:
            for g, u in _cmap_gid_to_unicode(data, tabs["cmap"]).items():
                if 0x20 <= u < 0x2000 or 0x2032 <= u <= 0x2033 or u == 0xD7:
                    out[g] = {0x2032: "'", 0x2033: '"', 0xD7: "x"}.get(u, chr(u))
        if "post" in tabs:
            for g, nm in _post_names(data, tabs["post"]).items():
                if g not in out:
                    ch = _NAMES.get(nm)
                    if ch is None and len(nm) == 1 and nm.isalpha():
                        ch = nm
                    if ch is not None:
                        out[g] = ch
        return out
    except Exception:
        return {}


def _strip_subset(name: str) -> str:
    return re.sub(r"^[A-Z]{6}\+", "", str(name or ""))


def page_font_maps(page) -> Dict[str, Optional[Dict[int, str]]]:
    """{font name (subset prefix removed): {cid: character}} for the Type0 fonts of a pdfplumber page whose embedded
    font program can name glyphs. A name carried by two embedded fonts keeps only the cids both read the same way."""
    from pdfminer.pdftypes import resolve1
    out: Dict[str, Optional[Dict[int, str]]] = {}
    seen: set = set()

    def one(font) -> None:
        font = resolve1(font)
        if not isinstance(font, dict) or str(getattr(resolve1(font.get("Subtype")), "name", "")) != "Type0":
            return
        base = _strip_subset(getattr(resolve1(font.get("BaseFont")), "name", None) or "")
        desc = resolve1(font.get("DescendantFonts"))
        if not desc:
            return
        cf = resolve1(desc[0])
        fd = resolve1(cf.get("FontDescriptor")) if isinstance(cf, dict) else None
        if not isinstance(fd, dict):
            return
        stream = resolve1(fd.get("FontFile2") or fd.get("FontFile3"))
        if stream is None or not hasattr(stream, "get_data"):
            return
        key = id(stream)
        if key in seen:
            return
        seen.add(key)
        gm = font_gid_chars(stream.get_data())
        if not gm:
            return
        c2g = resolve1(cf.get("CIDToGIDMap"))
        if c2g is not None and hasattr(c2g, "get_data"):
            raw = c2g.get_data()
            cid_map = {}
            for cid in range(len(raw) // 2):
                g = struct.unpack(">H", raw[2 * cid:2 * cid + 2])[0]
                if g in gm:
                    cid_map[cid] = gm[g]
        else:
            cid_map = dict(gm)                                  # Identity: the cid is the glyph id
        if base in out and out[base] is not None:
            out[base] = {c: ch for c, ch in out[base].items() if cid_map.get(c) == ch}
        else:
            out[base] = cid_map

    def walk(res, depth=0) -> None:
        res = resolve1(res)
        if not isinstance(res, dict) or depth > 3:
            return
        fonts = resolve1(res.get("Font"))
        if isinstance(fonts, dict):
            for f in fonts.values():
                one(f)
        xo = resolve1(res.get("XObject"))
        if isinstance(xo, dict):
            for x in xo.values():
                x = resolve1(x)
                if hasattr(x, "attrs") and isinstance(x.attrs, dict) and "Resources" in x.attrs:
                    walk(x.attrs["Resources"], depth + 1)

    try:
        walk(page.page_obj.resources)
    except Exception:
        pass
    return out


def decode_chars_by_font(page) -> Dict[str, int]:
    """Replace, in place, the text of every char of `page` (a pdfplumber page) that reads "(cid:N)" and whose font's own
    tables name glyph N. Returns {"cid_chars", "read", "unread"}; a page with no such char is not touched."""
    todo = [c for c in page.chars if str(c.get("text", "")).startswith("(cid:")]
    stats = {"cid_chars": len(todo), "read": 0, "unread": 0}
    if not todo:
        return stats
    maps = page_font_maps(page)
    for c in todo:
        m = CID_RE.match(c["text"])
        mp = maps.get(_strip_subset(c.get("fontname")))
        ch = mp.get(int(m.group(1))) if (m and mp) else None
        if ch is not None:
            c["text"] = ch
            c["glyph_read_by"] = "font tables"
            stats["read"] += 1
        else:
            stats["unread"] += 1
    return stats


# ── 2. the glyph's shape ───────────────────────────────────────────────────

#: what a printed size is made of
SIZE_CHARS = "0123456789x\"'"
#: other characters a glyph can be: a glyph these look like as much as a size character stays unread
DISTRACTORS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwyz-.,:;/()|!"
#: shapes this alike are not told apart: the digit must clear the others by MARGIN
MIN_SCORE, MARGIN = 0.68, 0.07
GRID = 20


def _rgb_of(colour) -> Optional[Tuple[int, int, int]]:
    """A pdfplumber fill colour (gray, rgb or cmyk, 0..1) as 0..255 rgb; None when it is not one of those."""
    try:
        c = [float(x) for x in colour]
    except (TypeError, ValueError):
        return None
    if len(c) == 1:
        c = c * 3
    elif len(c) == 4:
        k = c[3]
        c = [(1 - c[0]) * (1 - k), (1 - c[1]) * (1 - k), (1 - c[2]) * (1 - k)]
    if len(c) != 3:
        return None
    return tuple(int(round(255 * max(0.0, min(1.0, x)))) for x in c)


def _ink(img, colour=None) -> np.ndarray:
    """True where a pixel is ink. With the glyph's own fill colour given, only pixels near that colour (a line of another colour
    running through the crop is not the glyph); else, or when the colour is near white, every pixel that is not paper."""
    a = np.asarray(img.convert("RGB"), dtype=np.int16)
    rgb = _rgb_of(colour) if colour is not None else None
    if rgb is not None and min(rgb) < 200:
        return (np.abs(a - np.array(rgb, dtype=np.int16)).max(axis=2)) < 110
    return (255 - a.min(axis=2)) > 100


def _components(ink: np.ndarray) -> List[np.ndarray]:
    """4-connected components as boolean masks (small crops only)."""
    try:
        from scipy import ndimage                       # scikit-learn's own dependency: always present with it
        lab, n = ndimage.label(ink)
        return [lab == k for k in range(1, n + 1)]
    except ImportError:
        pass
    h, w = ink.shape
    seen = np.zeros_like(ink, dtype=bool)
    out = []
    for y in range(h):
        for x in range(w):
            if ink[y, x] and not seen[y, x]:
                stack = [(y, x)]
                seen[y, x] = True
                ys, xs = [], []
                while stack:
                    cy, cx = stack.pop()
                    ys.append(cy)
                    xs.append(cx)
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < h and 0 <= nx < w and ink[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
                m = np.zeros_like(ink)
                m[ys, xs] = True
                out.append(m)
    return out


def _feature(ink: np.ndarray, *, drop_edge: bool = True) -> Optional[Tuple[np.ndarray, float]]:
    """(GRID x GRID blurred ink of the glyph's tight box, width/height). Parts that touch the crop's edge are lines
    running through it, not the glyph: dropped when something is left."""
    from PIL import Image, ImageFilter
    if not ink.any():
        return None
    comps = _components(ink)
    if drop_edge and len(comps) > 1:
        h, w = ink.shape
        keep = [m for m in comps if not (m[0].any() or m[-1].any() or m[:, 0].any() or m[:, -1].any())]
        if keep:
            comps = keep
    mask = np.zeros_like(ink)
    for m in comps:
        mask |= m
    ys, xs = np.where(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    if y1 - y0 < 4 or x1 - x0 < 1:
        return None
    sub = (mask[y0:y1, x0:x1] * 255).astype(np.uint8)
    im = Image.fromarray(sub).resize((GRID, GRID), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.0))
    v = np.asarray(im, dtype=float)
    v -= v.mean()
    n = np.linalg.norm(v)
    if n == 0:
        return None
    return v / n, (x1 - x0) / (y1 - y0)


def reference_fonts(extra: Sequence[str] = ()) -> List[Any]:
    """PIL fonts the templates are drawn in: Pillow's own bundled font always, and any common font the machine has."""
    from PIL import ImageFont
    out = []
    try:
        out.append(ImageFont.load_default(size=96))
    except Exception:
        pass
    for nm in list(extra) + ["arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "Helvetica.ttc", "FreeSans.ttf", "NimbusSans-Regular.otf", "cour.ttf"]:
        try:
            out.append(ImageFont.truetype(nm, 96))
        except Exception:
            continue
    return out


_TEMPLATES: Dict[int, Dict[str, List[Tuple[np.ndarray, float]]]] = {}


def templates(fonts: Sequence[Any]) -> Dict[str, List[Tuple[np.ndarray, float]]]:
    key = id(tuple(fonts))
    got = _TEMPLATES.get(key)
    if got is not None:
        return got
    from PIL import Image, ImageDraw
    out: Dict[str, List[Tuple[np.ndarray, float]]] = {}
    for ch in SIZE_CHARS + DISTRACTORS:
        for f in fonts:
            im = Image.new("L", (160, 160), 255)
            ImageDraw.Draw(im).text((30, 20), ch, font=f, fill=0)
            ink = np.asarray(im) < 128
            ft = _feature(ink, drop_edge=False)
            if ft is not None:
                out.setdefault(ch, []).append(ft)
    if len(_TEMPLATES) > 8:
        _TEMPLATES.clear()
    _TEMPLATES[key] = out
    return out


def classify_glyph(ink: np.ndarray, fonts: Optional[Sequence[Any]] = None) -> Tuple[Optional[str], Dict[str, Any]]:
    """(character or None, why): the size character this crop is, when exactly one is clearly it.
    The score of a character is its best over the reference fonts: the correlation of the glyph with the template, less a
    penalty for a different width-to-height. It is accepted only when it is a size character, at least MIN_SCORE, and ahead
    of every other character (digits and letters alike) by MARGIN."""
    fonts = list(fonts) if fonts is not None else reference_fonts()
    ft = _feature(ink)
    if ft is None:
        return None, {"why": "no glyph ink in the crop"}
    tp = templates(fonts)
    v, asp = ft
    scores = {}
    for ch, tl in tp.items():
        best = -1.0
        for tv, tasp in tl:
            s = float((v * tv).sum()) - 0.5 * abs(np.log(max(asp, 1e-3) / max(tasp, 1e-3)))
            best = max(best, s)
        scores[ch] = best
    # a capital X and a small x are one character in a size ("12 X 14" = "12 x 14"): they are not told apart, and are read as x
    if scores.get("X") is not None and scores.get("x") is not None:
        scores["x"] = max(scores["x"], scores.pop("X"))
    order = sorted(scores.items(), key=lambda kv: -kv[1])
    (c1, s1), (c2, s2) = order[0], order[1]
    why = {"best": c1, "score": round(s1, 3), "runner_up": c2, "runner_score": round(s2, 3)}
    if c1 not in SIZE_CHARS:
        return None, dict(why, why=f"it looks most like {c1!r}, which is not part of a printed size")
    if s1 < MIN_SCORE:
        return None, dict(why, why="no template matches it well enough")
    if s1 - s2 < MARGIN:
        return None, dict(why, why=f"{c1!r} and {c2!r} are too alike to tell apart")
    return c1, dict(why, why="matched")


def shape_dpi(box: Tuple[float, float, float, float]) -> int:
    """The resolution to cut a glyph at: tall enough that its strokes are many pixels wide whatever the type size (a 2 pt label needs far more
    dots per inch than a 25 pt one)."""
    h = max(float(box[3]) - float(box[1]), 0.5)
    return int(max(300, min(2400, 220.0 * 72.0 / h)))


def decode_chars_by_shape(page, render: Callable[[Tuple[float, float, float, float]], Any],
                          *, fonts: Optional[Sequence[Any]] = None, votes: int = 3, only: Optional[Callable[[dict], bool]] = None
                          ) -> Dict[str, int]:
    """Read the chars of a pdfplumber page that still read "(cid:N)" from their shape. `render(box)` returns the page
    region (x0, top, x1, bottom) in the page's own points as a PIL image. Each (font, cid) is decided once from up to `votes`
    of its chars, all of which must give the same character; one that disagrees leaves the glyph unread."""
    todo = [c for c in page.chars if CID_RE.match(str(c.get("text", ""))) and (only is None or only(c))]
    by: Dict[Tuple[str, str], List[dict]] = {}
    for c in todo:
        by.setdefault((_strip_subset(c.get("fontname")), c["text"]), []).append(c)
    stats = {"classes": len(by), "read": 0, "unread": 0}
    for key, cs in by.items():
        got, bad = [], False
        for c in cs[:votes]:
            im = render((c["x0"], c["top"], c["x1"], c["bottom"]))
            ch, _why = classify_glyph(_ink(im, c.get("non_stroking_color")), fonts)
            got.append(ch)
        if got and all(g is not None and g == got[0] for g in got):
            for c in cs:
                c["text"] = got[0]
                c["glyph_read_by"] = "glyph shape"
            stats["read"] += 1
        else:
            stats["unread"] += 1
    return stats
