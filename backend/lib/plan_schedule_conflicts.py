"""THE DOOR AND WINDOW SCHEDULE AGAINST ITSELF (operator, 2026-12-21).

An elevation-style schedule (Baily 3846, A-402.00) draws one COLUMN per type: a title, the type's bubble, the elevation
with its dimensions, the plan symbol with its size label, and a table of facts. Two figures printed in the SAME column
for the same thing can disagree with each other. Nothing is measured and nothing is explained away: a conflict is
reported as printed, only when both figures are printed in the same column, with tolerance zero.

  height   the elevation's one vertical dimension ("7'-6" (90")") against the height in the plan symbol's size label
           ("36" x 84""). Compared only when the column prints exactly ONE vertical dimension pair (a window column
           prints a sill as well, and which one is the height is not told by the text).
  width    the elevation's horizontal dimension against the width in the plan size label.
  rating   a title or plan symbol that says the door is fire rated ("1.5 HRS RATED", "1.5 hr. FRSC") against the
           table row FIRE RATING that says None.

One item per KIND of conflict, naming every tag it holds. Also read here: the types the schedule draws that no plan
prints (`unplanned_types`): said only when no plan page of the set prints the mark as a word.

Pure: words in, items out. The page reads and the writes are server.py's.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

KIND_CONFLICT = "drawings_disagree_schedule"
KIND_UNPLANNED = "schedule_type_not_on_plans"
KIND_UNLISTED = "tag_not_in_schedule_counted"
KINDS = (KIND_CONFLICT, KIND_UNPLANNED, KIND_UNLISTED)

_MARK = re.compile(r"^[A-Z]{1,2}\d{1,3}$")
_FEET = re.compile(r"^(\d+)'-(\d+)(?:\s*(\d+)/(\d+))?\"?$")
_PAREN = re.compile(r"^\((\d+(?:\.\d+)?)\"\)$")
_SIZE = re.compile(r"(\d+)\"\s*[xX]\s*(\d+)\"")
_RATED = re.compile(r"(\d+(?:\.\d+)?)\s*HRS?\b", re.I)
SAME_LINE = 3.0
#: a rotated dimension is a feet word and an inches word set side by side (points)
PAIR_GAP = 8.0


def _cx(b): return (b[1] + b[3]) / 2          # noqa: E704
def _cy(b): return (b[2] + b[4]) / 2          # noqa: E704


def _feet_inches(text: str) -> Optional[float]:
    m = _FEET.match(text.strip())
    if not m:
        return None
    v = int(m.group(1)) * 12 + int(m.group(2))
    if m.group(3):
        v += int(m.group(3)) / int(m.group(4))
    return float(v)


def _lines(words: Sequence[tuple]) -> List[List[tuple]]:
    out: List[List[tuple]] = []
    for w in sorted(words, key=lambda w: (_cy(w), w[1])):
        for ln in out:
            if abs(_cy(ln[0]) - _cy(w)) <= SAME_LINE:
                ln.append(w)
                break
        else:
            out.append([w])
    return [sorted(ln, key=lambda w: w[1]) for ln in out]


def _dims(words: Sequence[tuple], vertical: bool) -> List[Dict[str, Any]]:
    """Dimension pairs "7'-6" (90")": a feet-inches word and its parenthesised inches, side by side. Only a pair whose
    two halves AGREE is a figure (7'-6" is 90"); one that does not is left out."""
    feet = [w for w in words if _feet_inches(w[0]) is not None and (w[5] in ("btt", "ttb")) == vertical]
    inch = [w for w in words if _PAREN.match(w[0]) and (w[5] in ("btt", "ttb")) == vertical]
    out = []
    for f in feet:
        for i in inch:
            across = abs(_cx(f) - _cx(i)) if vertical else abs(_cy(f) - _cy(i))
            along = abs(_cy(f) - _cy(i)) if vertical else abs(_cx(f) - _cx(i))
            if across <= SAME_LINE and along <= 20.0:
                a, b = _feet_inches(f[0]), float(_PAREN.match(i[0]).group(1))
                if a == b:
                    out.append({"inches": a, "feet_word": f[0], "box": _union([f, i]), "printed": f"{f[0]} {i[0]}"})
    # a dimension printed with no inches beside it ("5'-0"" on a window) is one figure all the same
    paired = {id(f) for f in feet for i in inch
              if (abs(_cx(f) - _cx(i)) if vertical else abs(_cy(f) - _cy(i))) <= SAME_LINE
              and (abs(_cy(f) - _cy(i)) if vertical else abs(_cx(f) - _cx(i))) <= 20.0}
    for f in feet:
        if id(f) not in paired:
            out.append({"inches": _feet_inches(f[0]), "feet_word": f[0], "box": _union([f]), "printed": f[0]})
    return out


def _union(ws: Iterable[tuple]) -> List[float]:
    ws = list(ws)
    return [round(min(w[1] for w in ws), 1), round(min(w[2] for w in ws), 1),
            round(max(w[3] for w in ws), 1), round(max(w[4] for w in ws), 1)]


def columns(boxes: Sequence[tuple]) -> List[Dict[str, Any]]:
    """[{mark, x, y, band, title, ...}] one per type column of an elevation-style schedule, read from the words."""
    tags = [w for w in boxes if w[0] == "TAG"]
    heads = []
    for t in tags:
        row = [w for w in boxes if _MARK.match(w[0]) and abs(_cy(w) - _cy(t)) <= 8.0 and w[1] > t[3]]
        row.sort(key=lambda w: w[1])
        if len(row) >= 2:
            heads.append(row)
    cols: List[Dict[str, Any]] = []
    for row in heads:
        xs = [_cx(w) for w in row]
        for k, w in enumerate(row):
            lo = (xs[k - 1] + xs[k]) / 2 if k else xs[k] - (xs[1] - xs[0]) / 2
            hi = (xs[k] + xs[k + 1]) / 2 if k + 1 < len(row) else xs[k] + (xs[k] - xs[k - 1]) / 2
            cols.append({"mark": w[0], "x": xs[k], "y": _cy(w), "lo": lo, "hi": hi, "head": w})
    # a type's bubble is drawn again over its plan symbol: the column is the topmost one
    cols.sort(key=lambda c: (c["y"], c["x"]))
    kept: List[Dict[str, Any]] = []
    for c in cols:
        if not any(k["mark"] == c["mark"] and abs(k["x"] - c["x"]) < 20.0 for k in kept):
            kept.append(c)
    cols = kept
    # a block runs from its TAG row down to the next block's title
    ys = sorted({round(c["y"]) for c in cols})
    for c in cols:
        below = [y for y in ys if y > round(c["y"]) + 20]
        c["y_end"] = (below[0] - 20) if below else float("inf")
        c["y_start"] = c["y"] - 40
    return cols


def read_column(boxes: Sequence[tuple], col: Dict[str, Any]) -> Dict[str, Any]:
    """What one column prints: height, width, plan size, rating words, FIRE RATING value (each with its box)."""
    ws = [w for w in boxes if col["lo"] <= _cx(w) < col["hi"] and col["y_start"] <= _cy(w) <= col["y_end"]]
    out: Dict[str, Any] = {"mark": col["mark"]}
    vert = _dims(ws, True)
    horiz = _dims(ws, False)
    out["vertical"], out["horizontal"] = vert, horiz
    sizes = []
    for ln in _lines(ws):
        text = " ".join(w[0] for w in ln)
        m = _SIZE.search(text)
        if m:
            sizes.append({"w": int(m.group(1)), "h": int(m.group(2)), "text": m.group(0), "box": _union(ln)})
    out["sizes"] = sizes
    title_end = col["y"] - 4
    title = " ".join(w[0] for w in sorted([w for w in ws if _cy(w) < title_end and w[5] == "ltr"],
                                          key=lambda w: (round(_cy(w)), w[1])))
    out["title"] = title
    symbol = [w for w in ws if w[0].lower() in ("hr.", "hr") and w[5] == "ltr" and _cy(w) > col["y"] + 100]
    out["plan_rated"] = None
    for s in symbol:
        near = [w for w in ws if _RATED.match(w[0]) or re.fullmatch(r"\d+(?:\.\d+)?", w[0])]
        hrs = [w for w in near if abs(_cy(w) - _cy(s)) <= 8.0 and w[1] < s[1] and s[1] - w[3] < 12.0]
        if hrs:
            out["plan_rated"] = {"hours": hrs[0][0], "box": _union(hrs + [s])}
    fr = [w for w in ws if w[0].upper() == "RATING:"]
    out["fire_rating"] = None
    if fr:
        row = [w for w in ws if abs(_cy(w) - _cy(fr[0])) <= SAME_LINE and w[1] > fr[0][3]]
        if row:
            out["fire_rating"] = {"value": " ".join(w[0] for w in sorted(row, key=lambda w: w[1])),
                                  "box": _union(row)}
    m = _RATED.search(title)
    out["title_rated"] = {"hours": m.group(1), "text": title} if m and re.search(r"RATED", title, re.I) else None
    return out


def conflicts_of(cols: Sequence[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{kind: [per-tag finding]} with kind in height | width | rating. Both figures must be printed in the same
    column; tolerance zero."""
    found: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in cols:
        if len(c["sizes"]) != 1:
            size = None
        else:
            size = c["sizes"][0]
        if size is not None and len(c["vertical"]) == 1 and c["vertical"][0]["inches"] != size["h"]:
            found["height"].append({"mark": c["mark"], "elevation": c["vertical"][0], "plan": size})
        if size is not None and len(c["horizontal"]) == 1 and c["horizontal"][0]["inches"] != size["w"]:
            found["width"].append({"mark": c["mark"], "elevation": c["horizontal"][0], "plan": size})
        rated = c["title_rated"] or c["plan_rated"]
        fr = c["fire_rating"]
        if rated and fr and fr["value"].strip().lower() == "none":
            found["rating"].append({"mark": c["mark"], "title": c["title_rated"], "plan": c["plan_rated"], "row": fr})
    return found


# ── words ────────────────────────────────────────────────────────────────────

def _inch_words(v: float) -> str:
    return f"{int(v)}" if float(v).is_integer() else f"{v:g}"


def _feet_words(v: float) -> str:
    f, i = divmod(int(round(v)), 12)
    return f"{f}'-{i}\""


def tags_phrase(tags: Sequence[str]) -> str:
    t = list(tags)
    return t[0] if len(t) == 1 else ", ".join(t[:-1]) + " and " + t[-1]


def _key(*parts: Any) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def _place(page: dict, box, printed: str, role: str) -> dict:
    return {"sheet": page["label"], "file_id": str(page.get("file_id")), "file_hash": page.get("file_hash"),
            "page_number": page.get("page_number"), "box": [round(float(x), 1) for x in box],
            "printed": printed, "role": role}


class Counts(dict):
    """{tag: {floor: openings}}, and the tags whose number is a minimum (`least`)."""
    least: frozenset = frozenset()


def _least(counts: Any, tag: str) -> str:
    return "at least " if tag in getattr(counts, "least", ()) else ""


def _affected(tags: Sequence[str], counts: Optional[Dict[str, Dict[str, int]]]) -> str:
    """"F1 96 (16 on each of floors 2 to 7)" - how many openings the conflict touches, from the pass's own counts."""
    if not counts:
        return ""
    parts = []
    for t in tags:
        per = counts.get(t)
        if not per:
            continue
        total = sum(per.values())
        vals = sorted(set(per.values()))
        floors = sorted(per, key=lambda f: (len(f), f))
        if len(vals) == 1 and len(per) > 1:
            parts.append(f"{t} {_least(counts, t)}{total} ({vals[0]} on each of {floors_words(floors)})")
        else:
            parts.append(f"{t} {_least(counts, t)}{total}")
    return ("Openings affected: " + "; ".join(parts) + ".") if parts else ""


def _doors_words(tags: Sequence[str], counts: Optional[Dict[str, Dict[str, int]]]) -> str:
    """"96 F1, 24 F2 and 2 F3 doors." - how many of each tag the conflict touches, from the pass's own counts."""
    if not counts:
        return ""
    parts = [f"{_least(counts, t)}{sum(counts[t].values())} {t}" for t in tags if counts.get(t)]
    if not parts:
        return ""
    return (parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]) + " doors."


def floors_words(floors: Sequence[str]) -> str:
    nums = [int(f) for f in floors if str(f).isdigit()]
    if len(nums) == len(floors) and len(nums) > 1 and nums == list(range(nums[0], nums[0] + len(nums))):
        return f"floors {nums[0]} to {nums[-1]}"
    return "floors " + ", ".join(str(f) for f in floors)


def items_of(found: Dict[str, List[Dict[str, Any]]], page: Dict[str, Any], track: str,
             kind_of: Callable[[str], str], counts: Optional[Dict[str, Dict[str, int]]] = None) -> List[dict]:
    """One set-health item per kind of conflict, naming every tag it holds."""
    items: List[dict] = []
    sheet = page["label"]
    for kind in ("height", "width", "rating"):
        rows = found.get(kind) or []
        if not rows:
            continue
        nouns = {kind_of(r["mark"]) or "door" for r in rows}
        noun = nouns.pop() if len(nouns) == 1 else "doors and windows"
        noun = noun.capitalize() + ("s" if not noun.endswith("s") else "")
        tags = [r["mark"] for r in rows]
        places: List[dict] = []
        if kind in ("height", "width"):
            pairs: Dict[Tuple[float, float], List[str]] = {}
            for r in rows:
                pairs.setdefault((r["elevation"]["inches"], r["plan"]["h" if kind == "height" else "w"]), []).append(r["mark"])
            axis = "high" if kind == "height" else "wide"
            figs = sorted({(a, b) for (a, b) in pairs}, key=lambda x: x)
            said = "; ".join(f"{_feet_words(a)} and {_inch_words(b)} inches" for a, b in figs)
            long_said = "; ".join(
                (f"the door schedule shows {_feet_words(a)} {axis} and {_inch_words(b)} inches {axis}"
                 if len(pairs) == 1 else
                 f"{tags_phrase(ts)} show {_feet_words(a)} {axis} and {_inch_words(b)} inches {axis}")
                for (a, b), ts in pairs.items())
            long_sentence = f"{noun} {tags_phrase(tags)}: {long_said}. Ask the architect before ordering."
            sentence = (f"{noun} {tags_phrase(tags)}: the door schedule shows both {said} for the {'height' if kind == 'height' else 'width'}."
                        if len(pairs) == 1 else f"{noun} {tags_phrase(tags)}: {long_said}.")
            for r in rows[:2]:
                places.append(_place(page, r["elevation"]["box"], r["elevation"]["printed"], "flagged"))
                places.append(_place(page, r["plan"]["box"], r["plan"]["text"], "reference"))
        else:
            hrs = sorted({(r["title"] or r["plan"])["hours"] for r in rows})
            hours = ", ".join(h + " hour" for h in hrs)
            who = "the title" if all(r["title"] for r in rows) else "the title or the plan symbol"
            long_sentence = (f"{noun} {tags_phrase(tags)}: the title and the plan symbol say fire rated ({hours}) and the "
                             "FIRE RATING line of the schedule says None. Ask the architect before ordering.")
            sentence = f"{noun} {tags_phrase(tags)}: {who} says {hours} rated, the FIRE RATING line says None."
            for r in rows[:2]:
                places.append(_place(page, r["row"]["box"], f"FIRE RATING: {r['row']['value']}", "flagged"))
                src = r["plan"] or None
                if src:
                    places.append(_place(page, src["box"], src["hours"] + " hr.", "reference"))
        extra = _doors_words(tags, counts)
        sentence += (" " + extra if extra else "") + " Ask the architect before ordering."
        more = _affected(tags, counts)
        long_sentence += (" " + more) if more else ""
        subject = f"{kind}: " + ", ".join(tags)
        items.append({"kind": KIND_CONFLICT, "sheet": sheet, "subject": subject, "track": track,
                      "key": _key(KIND_CONFLICT, track, sheet, subject), "detail": long_sentence, "sentence": sentence,
                      "places": places[:4], "tags": tags, "conflict": kind})
    return items


def unplanned_types(marks: Iterable[str], located: Iterable[str], printed_anywhere: Callable[[str], bool],
                    sheet: str, track: str, kind_of: Callable[[str], str]) -> List[dict]:
    """The schedule draws a type no plan prints: only when no plan page prints the mark as a word."""
    out = []
    loc = set(located)
    gone = [m for m in sorted(set(marks)) if m not in loc and not printed_anywhere(m)]
    by_noun: Dict[str, List[str]] = defaultdict(list)
    for m in gone:
        by_noun[kind_of(m) or "door"].append(m)
    for noun, ms in sorted(by_noun.items()):
        plural = "s" if not noun.endswith("s") else ""
        sentence = (f"{noun.capitalize()}{plural} {tags_phrase(ms)} {'are' if len(ms) > 1 else 'is'} in the {noun} schedule "
                    f"but on no floor plan. Ask the architect if {'they are' if len(ms) > 1 else 'it is'} needed.")
        out.append({"kind": KIND_UNPLANNED, "sheet": sheet, "subject": ", ".join(ms), "track": track,
                    "key": _key(KIND_UNPLANNED, track, sheet, ms), "detail": sentence, "sentence": sentence,
                    "places": [], "tags": ms})
    return out


# ── the pass's one call (server.py) ─────────────────────────────────────────

_COLUMN_PAGE = re.compile(r"\bTAG\b")


def counts_of(rows: Iterable[Dict[str, Any]], health: Iterable[Dict[str, Any]] = ()) -> Dict[str, Dict[str, int]]:
    """{tag: {floor: openings}} from the pass's own located-symbol rows: a row of a typical sheet stands for each floor
    its title names (payload.typical_levels), else for the floor its sheet number gives. Only what was resolved, held to
    the doors drawn on each sheet as the takeoff's numbers are (`health`: the pass's items, with the ledgers)."""
    from lib import plan_door_ledger as pdl
    from lib import plan_search as S
    from lib import plan_sheet_check as sc
    rows, health = list(rows), list(health)
    open_ = sc.how_sure(rows, health)[0] if health else set()
    rows, least = pdl.held_rows(rows, health)
    out: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in rows:
        tag = r.get("label")
        if not tag or r.get("glyph_status") != "resolved":
            continue
        levels = S.typical_levels(r) or [str(S._row_floor(r) or "")]
        for lv in levels:
            if lv:
                out[str(tag)][str(lv)] += 1
    got = Counts({t: dict(v) for t, v in out.items()})
    got.least = frozenset(mark for _track, mark in least | open_)
    return got


def check(tracks: Sequence[Tuple[str, Sequence[dict]]], open_page: Callable[[dict], Any],
          kind_of: Dict[str, str], counts: Optional[Dict[str, Dict[str, int]]] = None) -> List[dict]:
    """Every schedule-against-itself item of one pass. Pages are chosen by their text (a word TAG and a FIRE RATING row);
    a page that cannot be read compares nothing. The types the schedule draws that no plan prints are said only after
    every page of the set was looked at for the mark (`printed_anywhere`)."""
    items: List[dict] = []
    for track, pages in tracks:
        cands = [p for p in pages if _COLUMN_PAGE.search(p.get("raw_text") or "") and "RATING" in (p.get("raw_text") or "").upper()]
        for p in cands:
            pg = None
            try:
                pg = open_page(p)
                boxes = list(pg.directed_word_boxes)
            except Exception:
                continue
            finally:
                if pg is not None and hasattr(pg, "close"):
                    pg.close()
            cols = [dict(c, **read_column(boxes, c)) for c in columns(boxes)]
            if not cols:
                continue
            from lib.plan_set_health import sheet_stem
            label = sheet_stem(p.get("sheet_number")) or str(p.get("sheet_number") or "").strip() \
                or f"{p.get('file_name')} p{p.get('page_number')}"
            page = {"label": label, "file_id": p.get("file_id"), "file_hash": p.get("file_hash"),
                    "page_number": p.get("page_number"), "file_name": p.get("file_name")}
            items += items_of(conflicts_of(cols), page, track, lambda m: kind_of.get(m, "door"), counts)
            def _printed(m, _pages=pages, _own=p):
                mm = re.match(r"([A-Z]+)(\d+)$", m)
                rx = re.compile(r"(?<![A-Z0-9])" + (re.escape(mm.group(1)) + r"\s?" + mm.group(2) if mm else re.escape(m)) + r"(?![A-Z0-9])")
                return any(rx.search(q.get("raw_text") or "") for q in _pages if q is not _own)
            items += unplanned_types([c["mark"] for c in cols if kind_of.get(c["mark"]) == "door"],
                                     [], _printed, label, track, lambda m: kind_of.get(m, "door"))
    return items


def unlisted_items(health: Iterable[Dict[str, Any]], rows: Iterable[Dict[str, Any]] = (),
                   kind_of: Optional[Dict[str, str]] = None, titles: Optional[Dict[str, str]] = None) -> List[dict]:
    """One drawings-that-disagree item per tag the plans print that no schedule lists AND whose every sheet is proven
    (the same condition the takeoff counts it under). The building number and its words come from
    lib.plan_unlisted_tags, the same functions the takeoff row uses, so the two can never differ. Nothing is said when
    the floors a sheet stands for are not known."""
    from lib import plan_sheet_check as sc
    from lib import plan_unlisted_tags as pun
    # the doubts that keep the takeoff's row "at least" keep this sentence "at least" too
    health = [h for h in sc.mark_open([dict(h, record_type="set_health") for h in health] + [
        dict(r, record_type=r.get("record_type") or "glyph") for r in rows]) if h.get("record_type") == "set_health"]
    # (what the doors drawn on a sheet do not prove is not in the takeoff's number, and is not in this one)
    unproven = {(str(led.get("track") or h.get("track") or "filed"), str(led.get("sheet")), str(r["row"][1])): r["tags"] - r["proven"]
                for h in health for led in h.get("ledger") or [] for r in led.get("rows") or [] if r["row"][0] == "mark"}
    rows = [r for r in rows if isinstance(r.get("payload"), dict) and r["payload"].get("kind") == "opening"]
    health = list(health)
    unread = {str(h.get("kind_of")) for h in health if h.get("kind") == "schedule_table_not_read"}
    by: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
    for h in health:
        if h.get("kind") == "plan_tag_not_in_schedule":
            by[(str(h.get("track") or "filed"), str(h.get("subject")))].append(h)
    out = []
    for (track, tag), hs in sorted(by.items()):
        if any(not (h.get("proven") and h["proven"].get("count")) for h in hs):
            continue
        if any(h.get("written_in") or h.get("unread_schedule") for h in hs):
            continue                   # a schedule does list it, or may: the drawings do not disagree
        ok, size = pun.one_size([h["proven"] for h in hs])
        if not ok:
            continue
        held = {str(h.get("sheet")): unproven[k] for h in hs if (k := (track, str(h.get("sheet")), tag)) in unproven}
        per_sheet = {str(h.get("sheet")): max(0, int(h["proven"]["count"]) - held.get(str(h.get("sheet")), 0)) for h in hs}
        if not any(per_sheet.values()):
            continue
        levels_of = {sh: pun.sheet_levels([r for r in rows if r.get("sheet_number") == sh
                                           and str(r["payload"].get("track") or "filed") == track],
                                          (titles or {}).get(sh, "")) for sh in per_sheet}
        if any(not v for v in levels_of.values()):
            continue
        levels = sorted({lv for v in levels_of.values() for lv in v}, key=lambda x: (len(x), x))
        noun = (kind_of or {}).get(tag) or "door"
        if noun in unread:          # a table that may list it was not read: nothing says it is in no schedule
            continue
        sentence = pun.sentence(tag, size, pun.building_total(per_sheet, levels_of), levels, noun,
                                bool(held) or any(h.get("open_any") for h in hs))
        sheets = sorted(per_sheet)
        places = []
        for h in hs[:2]:
            pr = h["proven"]
            for pl in pr["places"][:1]:
                places.append({"sheet": h.get("sheet"), "file_id": pr.get("file_id"), "file_hash": pr.get("file_hash"),
                               "page_number": pr.get("page_number"), "box": pl["box"], "printed": tag, "role": "flagged"})
        out.append({"kind": KIND_UNLISTED, "sheet": sheets[0], "subject": tag, "track": track,
                    "key": _key(KIND_UNLISTED, track, tag), "detail": sentence, "sentence": sentence,
                    "places": places[:4], "tags": [tag]})
    return out
