"""Text a PDF prints with glyphs its text layer cannot name, read back from the font's own tables. No OCR, no guess.

A CAD export often sets its numbers in a font whose text layer has no entry for the glyph: the reader (pdfminer
under pdfplumber) then returns "(cid:631)" for the character instead of "1". One sheet set printed every sleeve size
that way (the PDF's ToUnicode table listed 18 glyphs, none of them a digit of a size).

The ONE layer is the font program embedded in the PDF. It carries its own cmap (unicode -> glyph id) and, often, glyph
names ("one", "zero", "quotedbl"). For a Type0 font whose CIDs are glyph ids (Identity, or a CIDToGIDMap) the glyph id
of the cid is looked up backwards in those tables. The rules that keep it exact (operator 2026-12-22: a wrong character
is worse than an unread one):

  * only Unicode cmaps are read: platform 3 encoding 1 or 10, and platform 0. The Macintosh Roman cmap (1,0) is never
    read (it turns a degree sign into an inverted exclamation mark).
  * only standard Adobe Glyph List names are read (and uniXXXX / uXXXX names). A name nobody standardised is not read.
  * a font is identified by its full resource name, subset tag included. A font's tables are never borrowed by another
    subset of the same base name; when two embedded fonts carry exactly the same full name only the cids both read the
    same way are kept.
  * a glyph the tables do not name stays "(cid:N)" so the caller says the text was not read. The shape of a glyph is
    NEVER used to guess a character.

Pure functions over a pdfplumber page. No network, no model, no new dependency.
"""
from __future__ import annotations

import re
import struct
from typing import Any, Dict, List, Optional, Tuple

CID_RE = re.compile(r"^\(cid:(\d+)\)$")

#: standard Adobe Glyph List names -> the character, for the characters a printed size is made of. A single letter name
#: ("x", "X") is its own letter; uniXXXX / uXXXX are read as that code point.
_NAMES = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
          "eight": "8", "nine": "9", "quotedbl": '"', "quotesingle": "'", "minute": "'", "second": '"',
          "hyphen": "-", "multiply": "x", "period": ".", "comma": ",", "slash": "/", "space": " "}
_UNI_NAME = re.compile(r"^(?:uni([0-9A-F]{4})|u([0-9A-F]{4,6}))$")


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
    # Unicode cmaps only: (3,10), (3,1), (0,*). Never (1,0) Macintosh Roman, never a symbol or custom encoding.
    rank = {(3, 10): 0, (3, 1): 1, (0, 4): 2, (0, 3): 3, (0, 2): 4, (0, 1): 5, (0, 0): 6}
    subs = [s for s in subs if (s[0], s[1]) in rank]
    subs.sort(key=lambda s: rank[(s[0], s[1])])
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
        elif 3 <= i <= 97:
            out[g] = "uni%04X" % (i + 29)      # the standard Macintosh glyph order: indices 3..97 are ASCII space..tilde, by name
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
                    if ch is None and len(nm) == 1 and nm.isascii() and nm.isalpha():
                        ch = nm
                    if ch is None:
                        mu = _UNI_NAME.match(nm)
                        if mu:
                            u = int(mu.group(1) or mu.group(2), 16)
                            if 0x20 <= u < 0x2000:
                                ch = chr(u)
                    if ch is not None:
                        out[g] = ch
        return out
    except Exception:
        return {}


def _full_name(name: Any) -> str:
    """The font's full resource name, subset tag included ("ABCDEF+Bahnschrift"): the key of its tables."""
    return str(name or "")


def page_font_maps(page) -> Dict[str, Optional[Dict[int, str]]]:
    """{full font name (subset tag kept): {cid: character}} for the Type0 fonts of a pdfplumber page whose embedded
    font program can name glyphs. A full name carried by two embedded fonts keeps only the cids both read the same way."""
    from pdfminer.pdftypes import resolve1
    out: Dict[str, Optional[Dict[int, str]]] = {}
    seen: set = set()

    def one(font) -> None:
        font = resolve1(font)
        if not isinstance(font, dict) or str(getattr(resolve1(font.get("Subtype")), "name", "")) != "Type0":
            return
        base = _full_name(getattr(resolve1(font.get("BaseFont")), "name", None))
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
        mp = maps.get(_full_name(c.get("fontname")))
        ch = mp.get(int(m.group(1))) if (m and mp) else None
        if ch is not None:
            c["text"] = ch
            c["glyph_read_by"] = "font tables"
            stats["read"] += 1
        else:
            stats["unread"] += 1
    return stats
