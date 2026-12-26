"""A PRINTED PLACE THAT IS NOT A TAG, PROVEN - excused without a question (ruling 2026-12-23).

The census (lib.plan_openings.layered_census) takes every printed place of a scheduled mark. A place nothing counted is
asked about, unless TWO INDEPENDENT FACTS prove it is not a tag. THE SECOND FACT IS ALWAYS THE SAME: no door or window is
drawn there (lib.plan_drawn_openings: nothing that is, or could be, an opening within the reach a real tag has to its own).
The first is one of a closed list:

  legend   its own line says so ("D3  DOOR TAG"), or it stands under a LEGEND heading;
  other    its outline is another KIND of thing: the legend names the shape so, it is drawn on a layer of other things, or it
           is a room's own name. Another shape than the family's is NOT enough: offices draw one door's tag another way, and
           a sliding door on the wall layer looks like a wall;
  table    it stands in a ruled table or a row of 3 or more aligned columns, and no outline of the family's shape is round it;
  note     it stands inside a longer line of words (or is one letter of a longer word), and no outline of the family's shape
           is round it. A line that STARTS with the mark ("D3 EXISTING TO REMAIN") is a tag with a remark: asked; so is one
           whose leader runs to a door.

A SUM ("W1: 60 x 60 = 25 SF") is a third thing: it is a sum, and no outline is drawn round the mark where every tag of its
family has one. Those two facts need no opening looked for, so they stand on a plan with no layers too, and at a window. So is
a ROW OF A RULED TABLE under a heading such as TAG or MARK: the grid and its heading say what it is, and no outline is round it.

One fact alone asks. What the set's legend calls a shape is only a better word for the first fact, never a second one; but
where the symbol also stands on that very thing's own layer (the legend shows the shape as a WALL tag, and the drafter put
it on a wall layer), the layer is the second fact, and it may stand beside a window as wall tags do. A
family whose shape is not learned is asked (legend excepted). On a plan with no door and window layers the app cannot see
that no opening is drawn, so nothing but a sum is excused there. An excused place is named with its picture and a person can say it
IS a door or window (lib.plan_sheet_check)."""
from __future__ import annotations

import logging
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_openings as op

logger = logging.getLogger(__name__)

LEGEND_HEADING = re.compile(r"(?i)^LEGENDS?:?$")
ROOM_WORD = re.compile(r"(?i)^(?:ROOM|AREA|LIVING|KITCHEN|BEDROOM|BATH|CORRIDOR|LOBBY|CLOSET|OFFICE|DINING|HALL|STAIR)$")


def openings_drawn(page) -> Optional[List[Any]]:
    """Every segment that is, or could be, a door or window (plan_drawn_openings.ink), or None on a page whose openings
    cannot be told from its other lines."""
    if not op.is_layered(page):
        return None
    from lib import plan_drawn_openings as pdo
    return pdo.ink(page) or None


#: a tag stands at least this far from its door on some sheet of every set: the least reach a proof of "none there" takes
LEAST_REACH_PT = 24.0


def no_opening(segs, x: float, y: float, reach: Optional[float], own=None) -> bool:
    if segs is None or reach is None:
        return False
    from lib import plan_drawn_openings as pdo
    return not pdo.drawn_within(segs, x, y, max(reach, LEAST_REACH_PT), own)


def reaches(gots: Sequence[Dict[str, Any]], pages: Sequence[Any] = ()) -> Dict[str, float]:
    """{family: the farthest one of its read tags stands from the LINES of its own door or window}, over every plan. A tag
    inside a door's swing stands far from its lines though it is within its box, so the lines are what is measured - the
    same thing no_opening measures."""
    from lib import plan_drawn_openings as pdo
    out: Dict[str, float] = {}
    for i, got in enumerate(gots):
        if got.get("tag_symbols"):                      # no layers: a record's symbol is the tag itself, not an opening
            continue
        try:
            segs = pdo.ink(pages[i]) if i < len(pages) else []
        except Exception as e:                          # one page that cannot be drawn again never stops the pass
            logger.warning("the reach on one plan is taken from the openings' boxes: %r", e)
            segs = []
        for fam, recs in (got.get("records") or {}).items():
            for r in recs:
                b, at = r.get("symbol_bbox"), r.get("label_at")
                if not (r.get("tag") and b and at):
                    continue
                own = [s for s in segs if all(b[0] - 1 <= p[0] <= b[2] + 1 and b[1] - 1 <= p[1] <= b[3] + 1 for p in s[:2])]
                d = pdo.nearest(own, at[0], at[1], r.get("label_box"))
                if d is None:
                    d = op._dist_to_box(at[0], at[1], b)
                out[fam] = max(d, out.get(fam, 0.0))
    return {f: round(d + 6.0, 2) for f, d in out.items()}


def _line(words, x: float, y: float) -> List[Any]:
    """the words of the text line through (x, y): neighbours on its baseline no farther apart than a letter's height"""
    row = sorted((w for w in words if abs((w[2] + w[4]) / 2 - y) <= 3), key=lambda w: w[1])
    at = next((i for i, w in enumerate(row) if w[1] - 2 <= x <= w[3] + 2), None)
    if at is None:
        return []
    near = lambda a, b: b[1] - a[3] <= max(a[4] - a[2], b[4] - b[2])
    i = j = at
    while i > 0 and near(row[i - 1], row[i]):
        i -= 1
    while j + 1 < len(row) and near(row[j], row[j + 1]):
        j += 1
    return row[i:j + 1]


#: the title under a second drawing on a plan sheet, in words an office gives it: a CLOSED list, whole title
_SECOND = re.compile(r"^(?:[\dA-Z]{1,2}[.)]?\s+)?(?:(?=.*\bENLARGED\b|.*\bBLOW-?UP\b).*\bPLANS?|.*\bELEVATIONS?|.*\bDETAILS?|.*\bSECTIONS?)"
                     r"(?:\s+(?:[A-Z]|\d{1,2}|[A-Z]-[A-Z]))?$")
_POINTS_AWAY = re.compile(r"\b(?:SEE|REFER|PER|FOR|AS|TO|NOTE|NOTES|ON|OF|SHOWN|TYP)\b")
#: a title that names a floor is that floor's own plan, whatever else stands on the sheet
_FLOOR_PLAN = re.compile(r"(?=.*\bPLANS?\b).*\b(?:FLOORS?|FLR|CELLAR|SUB-?CELLAR|BASEMENT|ROOF|BULKHEAD|PENTHOUSE|MEZZANINE|MEZZ|GROUND|LEVELS?|STOR(?:E?Y|IES)|ATTIC|GARAGE|SITE|PLOT)\b")
#: the words of a title that says a floor and nothing else ("1ST FLOOR", "5TH, 6TH, 7TH FLOOR", "ROOF"): the sheet's own plan
_FLOOR_WORDS = re.compile(r"(?:(?:PROPOSED|EXISTING|TYPICAL|TYP\.?|NEW|UPPER|LOWER|AND|TO|THRU|\d{1,2}(?:ST|ND|RD|TH)?|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH"
                          r"|EIGHTH|NINTH|TENTH)[\s,&-]+)*(?:FLOORS?|FLR|LEVELS?|CELLAR|SUB-?CELLAR|BASEMENT|ROOF|PENTHOUSE|MEZZANINE|ATTIC|GARAGE)(?:\s\d{1,2})?")


def _own_plan(title: str) -> bool:
    return bool(_FLOOR_PLAN.search(title) or _FLOOR_WORDS.fullmatch(title))


#: beside the SCALE of a title block, and of no drawing on the sheet
_TITLE_BLOCK = re.compile(r"(?:DATE|DRAWN|DWN|CHECKED|CHK'?D|APPROVED|JOB)[.:#]*$")
#: a drawing this near above its title is that title's (the width counts to either side of it)
DRAWING_W_PT, DRAWING_H_PT = 300.0, 450.0
#: a line that is nothing but a drawing's scale, with or without the word: 1/2" = 1'-0", SC. 1" = 20', N.T.S.
_SCALE_LINE = re.compile(r"""(?:SC(?:ALE)?[.:]*\s*)?(?:N\.?\s?T\.?\s?S\.?|(?:\d+[\s-])?\d+(?:/\d+)?\s?(?:"|''|IN\.?)\s?=\s?\d+\s?(?:'|FT\.?)(?:\s?-?\s?\d+\s?(?:"|''|IN\.?)?)?)""")
#: a title that is only the drawing's number and its sheet's ("2/A-501")
_NUMBER_TITLE = re.compile(r"\d{1,2}\s?/\s?[A-Z]{1,2}-?\d{1,3}(?:\.\d+)?")
#: a second drawing's title with no scale under it is known by its lettering, this much taller than the sheet's usual words
TITLE_TALLER = 1.3


def _scales(words, rows) -> List[Tuple[float, float, float]]:
    """[(x, middle y, height)] of the places a scale is printed: the word SCALE, or a line that is only a scale"""
    out = []
    for w in words:
        t, y, h = str(w[0]).upper(), (w[2] + w[4]) / 2, max(4.0, w[4] - w[2])
        if t.startswith("SCALE"):
            out.append((w[1], y, h))
        elif "=" in t or re.match(r"N\.?T\.?S", t):
            line = _line(rows.get(int(y // 40), []), (w[1] + w[3]) / 2, y)
            said = " ".join(str(v[0]) for v in line).upper().strip().translate({0x201C: '"', 0x201D: '"', 0x2019: "'", 0x2032: "'", 0x2033: '"'})
            if line and _SCALE_LINE.fullmatch(said) and not any(abs(x - line[0][1]) < 1 and abs(b - y) < 1 for x, b, _h in out):
                out.append((line[0][1], y, h))
    return out


def _captions(words) -> List[Any]:
    """[(title, middle x, top y, is it a second drawing's)] of the drawing titles on the page: a short line with its scale under it, or
    a second drawing's title that starts with its number. None: the title does not say (in_second_drawings looks at its tags)."""
    rows: Dict[int, List[Any]] = {}
    for w in words:
        for k in {int(w[2] // 40), int(w[4] // 40)}:
            rows.setdefault(k, []).append(w)
    block = [(w[1], w[2]) for w in words if _TITLE_BLOCK.match(str(w[0]).upper())]
    in_block = lambda x, y: any(abs(bx - x) <= 250 and abs(by - y) <= 120 for bx, by in block)  # noqa: E731
    out, seen = [], set()
    scales = _scales(words, rows)
    tall = TITLE_TALLER * (sorted(w[4] - w[2] for w in words)[len(words) // 2] if words else 0.0)
    for w in words:
        t = str(w[0]).upper().strip(".:,")
        if not re.fullmatch(r"PLANS?|ELEVATIONS?|DETAILS?|SECTIONS?|ENLARGED|BLOW-?UP", t):
            continue
        x, y, h = (w[1] + w[3]) / 2, (w[2] + w[4]) / 2, max(4.0, w[4] - w[2])
        line = _line(rows.get(int(y // 40), []), x, y)
        title = " ".join(str(v[0]) for v in line).upper().strip(" .:,")
        if not line or len(line) > 8 or _POINTS_AWAY.search(title) or (title, round(y)) in seen:
            continue
        seen.add((title, round(y)))
        x0, x1 = line[0][1], line[-1][3]
        scale = any(0 < b - y <= 4 * h and x0 - 60 <= a <= x1 + 60 for a, b, _h in scales)
        second = bool(_SECOND.match(title) or re.match(r"(?:ENLARGED|BLOW-?UP)\s+[A-Z]", title))
        if not second and not _own_plan(title) and in_block(x, y):
            continue
        if scale or second and (re.match(r"\d{1,2}[.)]?\s", title) or len(line) > 1 and h >= tall):
            out.append((title, (x0 + x1) / 2, min(v[2] for v in line), second or (None if not _own_plan(title) else False)))
    # A DRAWING IS KNOWN BY ITS SCALE LINE, whatever its title says ("STREET FACADE", "TYPICAL BATHROOM", "WINDOW TYPES")
    for x, y, h in scales:
        above = [v for k in range(int((y - 5 * h) // 40), int(y // 40) + 1) for v in rows.get(k, ())
                 if 0.6 * h < y - (v[2] + v[4]) / 2 <= 4 * h and v[1] - 60 <= x <= v[3] + 60]
        over = [v for v in above if re.search(r"[A-Za-z]{2}", str(v[0]))] or [v for v in above if _NUMBER_TITLE.fullmatch(str(v[0]).upper())]
        if not over or in_block(x, y):
            continue
        v = max(over, key=lambda v: (round((v[2] + v[4]) / 2), -abs(v[1] - x)))
        line = _line(rows.get(int((v[2] + v[4]) / 2 // 40), []), (v[1] + v[3]) / 2, (v[2] + v[4]) / 2)
        title = " ".join(str(v[0]) for v in line).upper().strip(" .,")
        top = min((v[2] for v in line), default=0.0)
        if not line or len(line) > 8 or ":" in title or re.match(r"(?:SCALE|DATE|DRAWN|CHECKED|JOB|PROJECT|SHEET|DWG)\b", title) or any(
                abs(c[2] - top) < 6 and line[0][1] - 6 <= c[1] <= line[-1][3] + 6 for c in out):
            continue
        out.append((title, (line[0][1] + line[-1][3]) / 2, top, bool(_SECOND.match(title)) or (False if _own_plan(title) else None)))
    return out


def in_second_drawings(page, tags: Sequence[Dict[str, Any]]) -> List[Any]:
    """[(tag, the drawing's title)] - the tags that stand over the title of a second drawing on the sheet (an enlarged plan, an
    elevation, a detail) nearer than over any other title: it may show a door or window of the plan again. A title that names no
    floor and no kind of drawing is a second drawing's when fewer than half of the sheet's tags stand over it."""
    caps = _captions(op.once(op._words_of(page))) if tags and op._has_word_boxes(page) else []
    if all(c[3] is False for c in caps):
        return []
    out, unsaid = [], {}
    for t in tags:
        over = [(math.hypot(c[1] - t["x"], c[2] - t["y"]), c) for c in caps if t["y"] < c[2]]
        c = min(over, key=lambda d: d[0])[1] if over else None
        if c and c[3] is not False and abs(c[1] - t["x"]) <= DRAWING_W_PT and c[2] - t["y"] <= DRAWING_H_PT:
            if c[3]:
                out.append((t, c[0]))
            else:
                unsaid.setdefault(c, []).append(t)
    for c, ts in unsaid.items():
        if 2 * len(ts) < len(tags):
            out += [(t, c[0]) for t in ts]
    return out


def _in_table(page, words, x: float, y: float) -> bool:
    from lib import plan_tag_symbols as pts
    if pts.in_proven_region(("", x, y, x, y, "ltr"), pts.proven_schedule_regions(page)):
        return True
    rows: Dict[int, List[Any]] = {}
    for w in words:
        if abs((w[2] + w[4]) / 2 - y) <= 45:
            rows.setdefault(round((w[2] + w[4]) / 4), []).append(w)
    mine = min(rows.values(), key=lambda r: abs((r[0][2] + r[0][4]) / 2 - y), default=[])
    here = next((w for w in mine if w[1] - 2 <= x <= w[3] + 2), None)
    if here is None:
        return False
    cols = lambda r: [w[1] for i, w in enumerate(sorted(r, key=lambda w: w[1]))
                      if i == 0 or w[1] - sorted(r, key=lambda w: w[1])[i - 1][3] > 6]
    a = cols(mine)
    if len(a) < 3 or not any(abs(c - here[1]) <= 3 for c in a):
        return False
    return any(r is not mine and sum(any(abs(c - d) <= 3 for d in cols(r)) for c in a) >= 3 for r in rows.values())


def _legend(page, words, x: float, y: float) -> bool:
    if op._is_legend_key(page, x, y):
        return True
    return any(LEGEND_HEADING.match(str(w[0])) and 0 < y - w[4] <= 220 and w[1] - 60 <= x <= w[3] + 60 for w in words)


def _without_leader(page, x: float, y: float) -> Optional[Dict[str, Any]]:
    """the outline round (x, y) of a legend sample drawn with its leader: the strokes that end nowhere taken off"""
    for d in page.drawings:
        r = d.get("rect")
        if not r or not (r[0] <= x <= r[2] and r[1] <= y <= r[3]) or max(r[2] - r[0], r[3] - r[1]) > 60:
            continue
        items = [it for it in d.get("items") or [] if it]
        if any(it[0] != "l" for it in items):
            continue
        while True:
            ends: Dict[Any, int] = {}
            for it in items:
                for p in it[1:3]:
                    k = (round(p[0]), round(p[1]))
                    ends[k] = ends.get(k, 0) + 1
            kept = [it for it in items if all(ends[(round(p[0]), round(p[1]))] > 1 for p in it[1:3])]
            if len(kept) == len(items):
                break
            items = kept
        pts = [p for it in items for p in it[1:3]]
        if len(items) >= 3:
            o = op._outline_of(dict(d, items=items, rect=(min(p[0] for p in pts), min(p[1] for p in pts),
                                                          max(p[0] for p in pts), max(p[1] for p in pts))))
            if o:
                return o
    return None


def legend_tags(page) -> List[Dict[str, Any]]:
    """[{"kind", "shape"}] of the page's tag legend: a sample mark inside its outline, then "<kind> TAG" on its line"""
    words = op._words_of(page)
    out = []
    for w in words:
        if str(w[0]).upper() not in ("TAG", "TAGS"):
            continue
        row = sorted((v for v in words if abs((v[2] + v[4]) / 2 - (w[2] + w[4]) / 2) <= 4 and v[3] <= w[1] + 1), key=lambda v: v[1])
        if len(row) < 2 or str(row[-1][0]).upper() not in op.LEGEND_KINDS:
            continue
        kind, sample = str(row[-1][0]).upper().rstrip("S"), row[-2]
        if w[1] - row[-1][3] > op.LEGEND_GAP_PT or row[-1][1] - sample[3] > op.LEGEND_GAP_PT + 12.0:
            continue
        cx, cy = (sample[1] + sample[3]) / 2, (sample[2] + sample[4]) / 2
        o = op.outline_round(page, cx, cy, str(sample[0])) or _without_leader(page, cx, cy)
        if o:
            out.append({"kind": kind, "shape": o["shape"]})
    return out


def _drawn_like(a, b) -> bool:
    """the same outline at a legend's own size: a key is often drawn smaller or larger than the tags on the plan"""
    k = a["long"] / b["long"] if b.get("long") else 0.0
    return 0.6 <= k <= 1.67 and op.same_shape(a, dict(b, long=b["long"] * k, short=b["short"] * k))


def another_kind(o, tagged) -> Optional[str]:
    """the other kind of tag the set's legend draws in this outline's shape, or None (also when it draws doors or windows so)"""
    kinds = {t["kind"] for t in tagged if o and _drawn_like(o["shape"], t["shape"])}
    return sorted(kinds)[0] if kinds and not kinds & {"DOOR", "WINDOW"} else None


#: the layer words that mean the same thing as the kind of tag a legend names (plan_openings.LEGEND_KINDS)
KIND_LAYER = {"WALL": r"WALLS?|WAL|PART|PARTITIONS?", "PARTITION": r"WALLS?|WAL|PART|PARTITIONS?", "ROOM": r"ROOMS?|ROOMNAMES?|RMNAME|SPACES?",
              "FINISH": r"FIN|FNSH|FINISH(?:ES)?", "KEYNOTE": r"KEYN|KEYNOTES?", "EQUIPMENT": r"EQPM|EQUIP(?:MENT)?", "FIXTURE": r"FIXT|FIXTURES?",
              "CEILING": r"CLNG|CEILINGS?", "ELEVATION": r"ELEV|ELEVATIONS?", "SECTION": r"SECT|SECTIONS?"}


def on_its_own_layer(o, kind: Optional[str], mine) -> bool:
    """is the symbol drawn on a layer named for the kind of tag the legend says its shape is, and never used for this
    family's read tags or for any opening?"""
    from lib import plan_drawn_openings as pdo
    layer = str((o or {}).get("layer") or "")
    words = pdo.layer_words(layer)
    return (kind in KIND_LAYER and any(re.fullmatch(KIND_LAYER[kind], w) for w in words) and pdo.layer_says(layer) != "opening"
            and not any(pdo.OPENING_WORD.fullmatch(w) for w in words) and not any(layer in s["layers"] for s in mine))


def family_shaped(o, mine) -> bool:
    """an outline of the family's tag shape is round the place"""
    return bool(o) and any(op.same_shape(o["shape"], s["shape"]) for s in mine)


def longer_line(line, x: float) -> bool:
    """three words or more, one of the others a word and not only figures"""
    return len(line) >= 3 and any(re.search(r"[A-Za-z]{2}", str(w[0])) and not (w[1] - 2 <= x <= w[3] + 2) for w in line)


def is_a_sum(line, x: float) -> bool:
    """the line starts with the mark at x and works a figure out: figures, an equals sign, then the figure it comes to
    ("W2 4'-0" X 5'-0" QTY. 2 = 40'")"""
    if not line or not line[0][1] - 2 <= x <= line[0][3] + 2:
        return False
    before, eq, after = " ".join(str(w[0]) for w in line[1:]).partition("=")
    return bool(eq) and bool(re.search(r"\d", before)) and bool(re.match(r"\s*[\d.,]+", after))


#: a column under one of these holds marks, and none of them is a word a plan writes in a room
MARK_HEADS = frozenset({"TAG", "TAGS", "MARK", "MARKS", "MK", "TYPE", "SYMBOL", "SYM", "SYMB"})


def headed_row(page, x: float, y: float) -> Optional[str]:
    """the heading of the column the place stands in, when it is a cell of a ruled table whose rows go on beside it
    (lib.plan_tag_symbols.proven_regions, the ruled ones alone), else None"""
    from lib import plan_tag_symbols as pts
    regions = getattr(page, "_ruled_tables", None)
    if regions is None:
        try:
            regions = [r for r in pts.proven_schedule_regions(page) if r["proof"] == "rules"]
        except Exception:                              # (a page whose words cannot be framed proves nothing)
            regions = []
        try:
            page._ruled_tables = regions
        except AttributeError:
            pass
    for r in regions:
        if pts._norm_word(r["head"]) in MARK_HEADS and r["x0"] <= x <= r["x1"] and any(abs((c[1][2] + c[1][4]) / 2 - y) <= 3.0 for c in r["cells"]):
            return str(r["head"]).upper().strip(" .:")
    return None


def leads_to_opening(page, segs, line) -> bool:
    """a leader runs from this line of words to a door or window: a stroke with one end at the words and the other at one"""
    from lib import plan_drawn_openings as pdo
    if not line or not segs:
        return False
    x0, y0, x1, y1 = (min(w[1] for w in line), min(w[2] for w in line), max(w[3] for w in line), max(w[4] for w in line))
    known = [s for s in segs if s[2]]
    for d in page.drawings:
        its = d.get("items") or []
        if not its or any(it[0] != "l" for it in its) or pdo.layer_says(d.get("layer")) == "opening":
            continue
        ends = [(tuple(it[1]), tuple(it[2])) for it in its] + [(tuple(its[0][1]), tuple(its[-1][2]))]
        for a, b in ends:
            for p, q in ((a, b), (b, a)):
                if (x0 - 8 <= p[0] <= x1 + 8 and y0 - 8 <= p[1] <= y1 + 8 and math.dist(p, q) > 12.0
                        and pdo.drawn_within(known, q[0], q[1], 10.0)):
                    return True
    return False


def _a(kind: str) -> str:
    return f"a{'n' if kind[0] in 'AEIOU' else ''} {kind.lower()}"


def proof(page, t: str, x: float, y: float, family: str, shapes, reach: Optional[float], segs, words,
          own_reach: float = 70.0, marks=(), tagged=()) -> Optional[Dict[str, str]]:
    """{"kind", "why"} when two facts prove the printed place (x, y) of mark `t` is not a tag, else None: ask. `why` is
    read by a builder, on the screen and in the spreadsheet: whole sentences, his words."""
    from lib.plan_spot_questions import noun
    it = noun(family)                                  # door | window
    none_near = "No door or window is drawn there."
    mine = shapes.get(family) or []
    o = op.outline_round(page, x, y, t)
    kind = another_kind(o, tagged)
    if mine and not family_shaped(o, mine) and on_its_own_layer(o, kind, mine):
        return {"kind": "other_symbol", "why": f"The drawing's legend shows this shape as {_a(kind)} tag, not a {it} tag. "
                                               f"It's drawn with the {kind.lower()}s."}
    line = _line(words, x, y)
    if mine and o is None and is_a_sum(line, x):
        return {"kind": "note", "why": f"It's the start of a sum (\"{' '.join(str(w[0]) for w in line)[:80]}\"), not a {it} tag. "
                                       f"No tag is drawn round it, and every {it} tag on this set has one."}
    if mine and o is None and (head := headed_row(page, x, y)):
        return {"kind": "table", "why": f"It's a row of a ruled table on the sheet, in the column headed {head}, not a {it} tag. "
                                        f"No tag is drawn round it, and every {it} tag on this set has one."}
    # THE SECOND FACT, for every other first one: no door or window is drawn within a real tag's reach
    if not no_opening(segs, x, y, reach or own_reach, (o or {}).get("rect")):
        return None
    if _legend(page, words, x, y):
        return {"kind": "legend", "why": f"It's in the drawing's legend, not a real {it}. {none_near}"}
    if not mine or family_shaped(o, mine):
        return None
    if o:
        room = [str(w[0]) for w in words if abs((w[1] + w[3]) / 2 - x) <= 50 and abs((w[2] + w[4]) / 2 - y) <= 30
                and ROOM_WORD.match(str(w[0]))]
        from lib import plan_drawn_openings as pdo
        with_others = pdo.holds_other_things(o.get("layer")) and not any(o.get("layer") in s["layers"] for s in mine)
        if kind:
            said = f"The drawing's legend shows this shape as {_a(kind)} tag, not a {it} tag"
        elif room:
            said = (f"It's in another shape than this set's {it} tags, and it stands on a room name "
                    f"({' '.join(dict.fromkeys(room))})")
        elif with_others:
            said = f"It's in another shape than this set's {it} tags, and it's drawn with other things, not with the tags"
        else:                                          # an odd shape and nothing that says what it is: a person looks
            return None
        return {"kind": "other_symbol", "why": f"{said}. {none_near}"}
    # words round a place prove nothing by themselves: a real tag stands beside a note or among dimension figures
    if len(t) == 1:                                # one letter of a longer word ("SLOPE DN" set one letter at a time)
        from lib import plan_tag_symbols as pts
        here = [w for w in words if str(w[0]) == t and abs((w[1] + w[3]) / 2 - x) < 2 and abs((w[2] + w[4]) / 2 - y) < 2]
        if here and not pts._whole_word(here[0], words, set(marks)):
            return {"kind": "note", "why": f"It's one letter of a longer word, not a {it} tag. {none_near}"}
    if _in_table(page, words, x, y):
        return {"kind": "table", "why": f"It's a line in a table on the sheet, not a real {it}. {none_near}"}
    if longer_line(line, x) and not line[0][1] - 2 <= x <= line[0][3] + 2 and not leads_to_opening(page, segs, line):
        return {"kind": "note", "why": f"It's a word in a written note (\"{' '.join(str(w[0]) for w in line)[:80]}\"), "
                                       f"not a {it} tag. {none_near}"}
    return None


def excuse(page, got: Dict[str, Any], family_of: Dict[str, str], shapes, reach: Dict[str, float],
           tagged: Sequence[Dict[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Take the proven places out of this read's census (in place). A mark with none left open is no longer refused and
    its tags are confirmed again. Returns [{"x", "y", "mark", "family", "kind", "why"}]. A check that fails asks."""
    from lib.plan_openings import LAYERLESS_COUNT_CONFIRMED
    table = got.get("census") or {}
    if not any(row.get("uncounted_at") for row in table.values()):
        return []
    segs, words = openings_drawn(page), op._words_of(page)
    out: List[Dict[str, Any]] = []
    for t, row in table.items():
        fam = family_of.get(t)
        left = []
        for x, y in row.get("uncounted_at") or []:
            p = proof(page, t, x, y, fam, shapes, reach.get(fam), segs, words, marks=family_of, tagged=tagged)
            if p is None:
                left.append((x, y))
            else:
                out.append(dict(p, x=x, y=y, mark=t, family=fam))
        if len(left) == len(row.get("uncounted_at") or []):
            continue
        row["uncounted_at"] = left
        row["aside"] = [a for a in row.get("aside") or [] if any(abs(a[0] - x) < 1 and abs(a[1] - y) < 1 for x, y in left)]
        row["uncounted"] = len(left)
        row["refused"] = int(bool(left or row.get("records_without_a_printed_place")))
        rest = [c for c in got.get("count_refused") or [] if c["tag"] != t]
        nums = dict(got.get("count_numbers") or {})
        nums.pop(t, None)
        if row["refused"]:
            rest.append({"tag": t, "printed_unseated": len(left) + row.get("records_without_a_printed_place", 0)})
            nums[t] = {"symbols_read": row["counted"], "printed": row["counted"] + len(left)}
            if not row["counted"] and left and row.get("looks") is not None and (said := op._stand_elsewhere(page, left, set(row["looks"]))):
                nums[t]["elsewhere"] = said
        else:
            for recs in (got.get("records") or {}).values():
                for r in recs:
                    if r.get("tag") == t and "count_confirmed" in r:
                        r["count_confirmed"] = not got.get("tag_symbols") or LAYERLESS_COUNT_CONFIRMED
        got["count_refused"], got["count_numbers"] = sorted(rest, key=lambda c: c["tag"]), nums
    return out
