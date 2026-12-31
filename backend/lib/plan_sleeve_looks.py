"""THE DRAWING ITSELF ROUND THE PLACES A SLEEVE QUESTION ASKS ABOUT. Nobody can say from dots on white paper whether a pipe ends at its fixture: the picture of such
a question is a piece of the plumbing plan (of the duct or sprinkler plan, of the architect's plan, whichever draws the thing), with a ring on each pipe, its number
where there is more than one, and the printed note, brought beside it when the note's arrow is longer than the picture.

    pages(q, docs, doc)       what a person pages through: one place, one riser or a few ends that stand together to a page
    listed(pages)             the same for the screen: numbers, floor, sheet
    render(page, look, wide)  one of them from the opened sheet, by the way every other question's picture goes (lib.plan_page)

A question brings its places in "looks" (look()), or in its choices. A place of the architect's plan is taken to the sheet through the line-up the holes came
through, so ring and hole are one place. Pure but for the opened page `render` is given."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib.plan_align import to_sheet_point

#: how much paper a picture shows (points of the sheet). By paper and not by feet: lettering is as high on every sheet, and at this size it can be read on a phone
WIDE, HIGH = 270.0, 200.0
#: round the outermost ring
EDGE = 42.0
#: the ring round a pipe, round a fixture or a duct, round a room
PIPE, THING, ROOM = 5.0, 15.0, 34.0
#: how far from its tag a note's words are looked for, and the largest block that is one note
REACH, NOTE_W, NOTE_H = 110.0, 190.0, 90.0
RED, FLAG, SHADE = (190, 18, 32), (255, 255, 255), (255, 214, 60)
Box = Tuple[float, float, float, float]


def look(sheet: Any, at: Sequence[Sequence[float]], r: float = PIPE, note: Optional[dict] = None, name: Optional[str] = None,
         page: Any = None, title: Optional[str] = None) -> Dict[str, Any]:
    """Places of one question that belong on one picture. `sheet`: the sheet that draws them, None for the architect's plan. `at`: on the architect's plan of the floor,
    or on the sheet itself when its `page` is given."""
    return {"sheet": None if sheet is None else str(sheet), "at": [[round(float(v), 2) for v in p] for p in at], "r": r, **({"note": note} if note else {}), **({"name": name} if name else {}), **({"page": str(page), "title": title} if page else {})}


def note_of(m: Any) -> Optional[dict]:
    """Where the plan prints the tag and the note of a pipe (points of its own sheet), as the reading kept it."""
    r = (getattr(m, "rows", None) or [{}])[0]
    at = r.get("tag_at")
    return {"at": [round(float(v), 1) for v in at], "lines": [str(t) for t in r.get("note_lines") or ()]} if at else None


def _sheets(doc: dict) -> List[dict]:
    """The sheets that lie on the floor's plan: {"sheet", "page_id", "title", "lineup"}."""
    out = [{"sheet": str(s.get("sheet_number")), "page_id": s.get("page_id"), "title": s.get("title"), "lineup": s["lineup"]} for s in doc["sheets_used"] if s["role"] == "plumbing" and s["lineup"].get("usable")]
    return out + [{"sheet": str(s.get("sheet")), "page_id": s.get("page_id"), "title": s.get("title"), "lineup": s["lineup"]} for s in (doc.get("duct_info") or {}).get("sheets") or () if s.get("used") and s.get("lineup")]


def _on(doc: dict, sheet: Optional[str]) -> Optional[dict]:
    """The sheet a place is shown on: the one that draws it, and the architect's plan, on which every place stands, where that one is not lined up with it."""
    f = doc["frame"]
    return next((s for s in _sheets(doc) if s["sheet"] == sheet and s["page_id"]), None) or (
        {"sheet": str(f.get("a_sheet")), "page_id": f.get("a_page_id"), "title": f.get("a_title"), "lineup": None} if f.get("a_page_id") else None)


def _fits(ps: Sequence[Sequence[float]]) -> bool:
    return max(p[0] for p in ps) - min(p[0] for p in ps) <= WIDE - 2 * EDGE and max(p[1] for p in ps) - min(p[1] for p in ps) <= HIGH - 2 * EDGE


def _together(rows: List[dict]) -> List[List[dict]]:
    """Places that fit on one picture, nearest first, in the order of their numbers."""
    left, out = list(rows), []
    while left:
        group = [left.pop(0)]
        for x in sorted(left, key=lambda x: math.dist(x["at"], group[0]["at"])):
            if _fits([g["at"] for g in group] + [x["at"]]):
                group.append(x)
        left = [x for x in left if not any(x is g for g in group)]
        out.append(sorted(group, key=lambda x: x["n"] or 0))
    return out


def pages(q: dict, docs: Sequence[dict], doc: dict) -> List[Dict[str, Any]]:
    """[{"floor", "label", "sheet", "page_id", "title", "places": [{"n", "id", "at", "r"}], "note", "lines", "name"}], `at` in points of the sheet. Empty when no sheet can show them."""
    of = {str(d["floor"]["key"]): d for d in [*docs, doc]}
    out: List[Dict[str, Any]] = []

    def put(d, sheet, rows, note=None, lines=None, name=None, page=None, title=None):
        s = _on(d, sheet) if page is None else {"sheet": sheet, "page_id": page, "title": title, "lineup": None}
        if s is None:
            return
        if s["sheet"] != sheet:                       # shown on the architect's plan: the note stands on the other sheet
            note = lines = None
        own = page is None or any(str(x["page_id"]) == str(page) for x in _sheets(d))
        where = d["floor"]["label"] if own else title or None      # the plan of another floor is called by its own name
        for x in rows:
            x["at"] = tuple(x["at"]) if s["lineup"] is None else to_sheet_point(*x["at"], s["lineup"])
        for g in _together(rows):
            out.append({"floor": str(d["floor"]["key"]), "label": where, "sheet": s["sheet"], "page_id": str(s["page_id"]), "title": s["title"], "places": g, "note": note, "lines": lines, "name": name})
    if q.get("choices"):
        groups: Dict[tuple, List[Tuple[int, dict]]] = {}
        for i, c in enumerate(q["choices"], 1):
            riser = c.get("tag") if c.get("line") else None                    # the pipes of one riser stand under one note
            groups.setdefault((str(c.get("floor") or doc["floor"]["key"]), c.get("sheet"), riser, str((c.get("note") or {}).get("at")) if riser else None), []).append((i, c))
        for (f, sheet, riser, _n), cs in groups.items():
            if of.get(f):
                put(of[f], sheet, [{"n": i, "id": c["id"], "at": c["at_pt"], "r": PIPE} for i, c in cs], cs[0][1].get("note") if riser else None, list(dict.fromkeys(c["line"] for _i, c in cs)) if riser else None, riser)
        return out
    for k in q.get("looks") or ():
        if k["at"]:
            put(doc, k["sheet"], [{"n": None, "id": None, "at": p, "r": k["r"]} for p in k["at"]], k.get("note"), None, k.get("name"), k.get("page"), k.get("title"))
    return out


def listed(ps: Sequence[dict]) -> List[Dict[str, Any]]:
    return [{"floor": p["label"], "sheet": p["sheet"], "title": p["title"], "name": p["name"], "n": [x["n"] for x in p["places"] if x["n"]]} for p in ps]


# ── the picture ────────────────────────────────────────────────────────────

def _key(t: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(t).upper())


def note_box(words: Sequence[tuple], note: dict) -> Box:
    """Where the note of a tag stands with its tag. `words`: [(text, x0, top, x1, bottom, ...)]. A sheet whose lettering is lines has no words: the tag and what is round it."""
    x, y = note["at"]
    tag = (x - 16.0, y - 16.0, x + 16.0, y + 16.0)
    want = {_key(t) for s in note.get("lines") or () for t in str(s).split()} - {""}
    off = lambda b: math.hypot(max(b[1] - x, 0.0, x - b[3]), max(b[2] - y, 0.0, y - b[4]))                         # noqa: E731
    near = sorted((w for w in words if off(w) <= REACH and _key(w[0])), key=off)
    first = next((w for w in near if not want or _key(w[0]) in want), None)
    if first is None:                                                      # the arrow is long: the nearest block that says all of it
        w0 = max(want, key=len) if want else None
        far = [_block(w, words) for w in sorted((w for w in words if w0 and _key(w[0]) == w0), key=off)[:12]]
        b = next((b for b in far if b[2] - b[0] <= NOTE_W and b[3] - b[1] <= NOTE_H and want <= {_key(w[0]) for w in words if b[0] <= w[1] and w[3] <= b[2] and b[1] <= w[2] and w[4] <= b[3]}), None)
        return (b[0] - 5.0, b[1] - 5.0, b[2] + 5.0, b[3] + 5.0) if b else (x - 62.0, y - 34.0, x + 62.0, y + 34.0)
    for among in (near, [w for w in near if _key(w[0]) in want]):          # the whole block; where notes stand so close that it takes in the next one, this note's own words
        b = _block(first, among)
        both = (min(b[0], tag[0]), min(b[1], tag[1]), max(b[2], tag[2]), max(b[3], tag[3]))
        if b[2] - b[0] <= NOTE_W and b[3] - b[1] <= NOTE_H:
            break
    b = both if both[2] - both[0] <= NOTE_W and both[3] - both[1] <= NOTE_H else b
    return b[0] - 5.0, b[1] - 5.0, b[2] + 5.0, b[3] + 5.0


def _block(first: tuple, words: Sequence[tuple]) -> Box:
    """The words that stand together with one of them."""
    got, near, grew = [first], [w for w in words if w is not first], True
    while grew:
        grew = False
        for w in list(near):
            h = max(min(w[3] - w[1], w[4] - w[2]), 4.0)
            if any(max(w[1] - g[3], g[1] - w[3]) <= 1.6 * h and max(w[2] - g[4], g[2] - w[4]) <= 0.9 * h for g in got):
                got.append(w)
                near.remove(w)
                grew = True
    return min(w[1] for w in got), min(w[2] for w in got), max(w[3] for w in got), max(w[4] for w in got)


def _said(words: Sequence[tuple], box: Box, lines: Optional[Sequence[str]]) -> List[Box]:
    """The words of the note that say what is asked (HW DROP in CW & HW DROP), to be shaded."""
    want = [w for w in ({_key(t) for t in str(s).split()} - {""} for s in lines or ()) if w]
    inside = [w for w in words if box[0] <= w[1] and w[3] <= box[2] and box[1] <= w[2] and w[4] <= box[3]]
    rows: List[List[tuple]] = []
    for w in sorted(inside, key=lambda w: (w[2], w[1])):
        r = next((r for r in rows if abs((r[0][2] + r[0][4]) - (w[2] + w[4])) <= w[4] - w[2]), None)
        r.append(w) if r else rows.append([w])
    return [(min(w[1] for w in r) - 1.5, min(w[2] for w in r) - 1.0, max(w[3] for w in r) + 1.5, max(w[4] for w in r) + 1.0) for r in rows if any(w <= {_key(x[0]) for x in r} for w in want)]


def _window(at: Sequence[Sequence[float]], note: Optional[Box], w: float, h: float, k: float = 1.0) -> Tuple[Box, bool]:
    """(the piece of the sheet, whether the note is on it)."""
    x0, y0, x1, y1 = min(p[0] for p in at), min(p[1] for p in at), max(p[0] for p in at), max(p[1] for p in at)
    wide, high = max(WIDE * k, x1 - x0 + 2 * EDGE), max(HIGH * k, y1 - y0 + 2 * EDGE)
    keep = (x0 - EDGE, y0 - EDGE, x1 + EDGE, y1 + EDGE)
    has = False
    if note:
        b = (min(keep[0], note[0]), min(keep[1], note[1]), max(keep[2], note[2]), max(keep[3], note[3]))
        if b[2] - b[0] <= wide and b[3] - b[1] <= high:
            keep, has = b, True
    # the places in the middle, moved only as far as the note asks
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    left = min(max(cx - wide / 2, keep[2] - wide), keep[0])
    top = min(max(cy - high / 2, keep[3] - high), keep[1])
    left, top = max(min(left, w - wide), 0.0), max(min(top, h - high), 0.0)
    return (left, top, min(left + wide, w), min(top + high, h)), has


def _apart(a: Box, b: Box) -> bool:
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def render(page: Any, k: Dict[str, Any], wide_px: int = 1100, words: Optional[Sequence[tuple]] = None) -> Tuple[bytes, int, int]:
    """(png, width, height) of one picture. `words`: the page's own, where they were read already (they take a second on a full sheet)."""
    from io import BytesIO
    from PIL import Image, ImageChops, ImageDraw, ImageStat
    from lib.plan_spot_questions import _font
    at, note = [x["at"] for x in k["places"]], k.get("note")
    words = (page.directed_word_boxes if words is None else words) if note else []
    box = note_box(words, note) if note else None
    clip, has = _window(at, box, page.width, page.height, 1.7 if k["places"][0]["r"] >= ROOM else 1.0)
    s = wide_px / (clip[2] - clip[0])
    img = page.render(clip, max(24, int(round(72 * s)))).convert("RGB")
    s = img.width / (clip[2] - clip[0])
    to = lambda x, y, o=clip: ((x - o[0]) * s, (y - o[1]) * s)                                                     # noqa: E731
    line = max(3, int(round(s * 1.2)))

    def shade(pic, o):
        for b in _said(words, box, k.get("lines")):
            c = tuple(int(v) for v in (*to(b[0], b[1], o), *to(b[2], b[3], o)))
            c = (max(c[0], 0), max(c[1], 0), min(c[2], pic.width), min(c[3], pic.height))
            if c[2] > c[0] and c[3] > c[1]:
                pic.paste(ImageChops.multiply(pic.crop(c), Image.new("RGB", (c[2] - c[0], c[3] - c[1]), SHADE)), c[:2])
    d = ImageDraw.Draw(img)
    ink = lambda b: 255 - ImageStat.Stat(img.crop(tuple(int(v) for v in b)).convert("L")).mean[0]                  # noqa: E731
    apart = [min((math.dist(p, q) for q in at if q is not p), default=math.inf) for p in at]
    rings = [(*to(*x["at"]), min(x["r"], max(0.62 * a, 3.6)) * s) for x, a in zip(k["places"], apart)]      # side by side: each its own ring
    taken: List[Box] = [(x - r - line, y - r - line, x + r + line, y + r + line) for x, y, r in rings]
    if note and has:
        shade(img, clip)
        taken.append((*to(box[0], box[1]), *to(box[2], box[3])))
    elif note:
        o = (max(box[0], 0.0), max(box[1], 0.0), min(box[2], page.width), min(box[3], page.height))
        small = page.render(o, max(24, int(round(72 * s)))).convert("RGB")
        shade(small, o)
        if small.width > 0.6 * img.width:
            small = small.resize((int(0.6 * img.width), max(1, int(small.height * 0.6 * img.width / small.width))))
        size = max(12, int(7.5 * s))
        font, title = _font(size), "Its printed note"
        w, h = int(max(small.width, d.textlength(title, font=font))) + 4 * line, small.height + int(1.5 * size) + 3 * line
        m = 2 * line
        spots = [(x, y, x + w, y + h) for y in (m, img.height - h - m) for x in (m, img.width - w - m)]
        clear = [b for b in spots if all(_apart(b, t) for t in taken)] or spots
        b = min(clear, key=ink)                                                 # where the plan draws least
        d.rounded_rectangle(b, radius=2 * line, fill=(255, 255, 255), outline=RED, width=line)
        d.text((b[0] + 2 * line, b[1] + 1.5 * line), title, fill=RED, font=font)
        img.paste(small, (int(b[0] + 2 * line), int(b[1] + 1.5 * size + 1.5 * line)))
        taken.append(b)
    for x, y, r in rings:                                                           # on white, so that it is seen on a mark drawn solid black
        d.ellipse((x - r - 1.6 * line, y - r - 1.6 * line, x + r + 1.6 * line, y + r + 1.6 * line), outline=(255, 255, 255), width=int(2.2 * line))
    for x, y, r in rings:
        d.ellipse((x - r - line, y - r - line, x + r + line, y + r + line), outline=RED, width=line)
    size = int(12.5 * s)
    font = _font(size)
    for (x, y, r), p in zip(rings, k["places"]):
        if not p["n"] and (len(rings) > 1 or p["r"] > PIPE):
            continue
        t = str(p["n"] or "here")                                                   # one small ring alone: a finger that points at it
        hw, hh = max(d.textlength(t, font=font) / 2 + 0.35 * size, 0.7 * size), 0.68 * size
        best = None                                                                # (how badly it stands, its middle, its box)
        for i, far in enumerate((r + 1.5 * size, r + 2.4 * size, r + 3.4 * size)):
            for a in range(0, 360, 30):
                cx, cy = x + far * math.cos(math.radians(a - 45)), y + far * math.sin(math.radians(a - 45))
                b = (cx - hw, cy - hh, cx + hw, cy + hh)
                if b[0] < 0 or b[1] < 0 or b[2] > img.width or b[3] > img.height or not all(_apart(b, t_) for t_ in taken):
                    continue
                others = [math.dist((cx, cy), (u, v)) for u, v, _r in rings if (u, v) != (x, y)]
                bad = 1000 * sum(1 for o in others if o < far) + ink(b) + 8 * i      # nearer to another pipe than to its own; over what the plan draws; far off
                if best is None or bad < best[0]:
                    best = (bad, cx, cy, b)
        if best is None:
            continue
        _bad, cx, cy, b = best
        k_ = r / max(math.dist((cx, cy), (x, y)), 1e-6)
        d.line((x + (cx - x) * k_, y + (cy - y) * k_, cx, cy), fill=RED, width=line)
        d.rounded_rectangle(b, radius=0.35 * size, fill=RED)
        d.text((cx, cy), t, fill=FLAG, font=font, anchor="mm")
        taken.append(b)
    out = BytesIO()
    img.quantize(64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(out, "PNG")
    return out.getvalue(), img.width, img.height


__all__ = ["look", "note_of", "pages", "listed", "note_box", "render", "PIPE", "THING", "ROOM"]
