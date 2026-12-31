"""WHERE THE DRAWINGS DISAGREE WITH THEMSELVES (operator, 2026-12-18).

    "flag places where the drawings contradict themselves, for example
     'design calls for a 30 in vanity where there is room for 24 in'"

Three checks, each of which compares ONE PRINTED FIGURE WITH ANOTHER PRINTED
FIGURE of the same drawing set. Nothing is measured, nothing is guessed, and
a figure that cannot be tied to its subject by proof is not compared.

  1. DOOR / WINDOW SIZE LABELS. A plan prints "36" x 100"" beside a door's tag
     ("G2"). The same tag carries the same size on every sheet that labels it
     and on the schedule sheet that draws the type. A label is paired with a
     tag only when exactly ONE tag of the schedule's closed set is within
     REACH_PT of it AND exactly one label is within REACH_PT of that tag; an
     ambiguous label is skipped (counted, never compared). A tag no schedule
     lists (S18) is no pairing here: that is already the set-health kind
     plan_tag_not_in_schedule.
        reference size of a tag  the size its schedule sheet prints (a sheet
        read by lib.plan_openings.page_schedules); else the size printed on
        the most sheets, when more than one sheet says it and no other size
        ties it. A tie is reported as "the drawings disagree", neutrally.
  2. LIGHT & AIR TABLES (the table plan_areas.light_air_rows already reads).
        (a) the same apartment and room on two sheets, different figures;
        (b) the table's own row: light (or air) provided is LESS than the
            same row's required figure. A shortfall of MARGINAL_SF or less
            is rounding-sized and is reported as ONE grouped item;
        (c) an apartment the set's unit schedule lists that has no row in a
            table that covers every other apartment of its floor: "missing
            from the table", not a conflict.
     A column is read by the header it prints under (the nearest of the
     header's four Required / Provided words); a row whose figures cannot be
     tied to the columns one-to-one is not read. Run only where a Light & Air
     table is actually read.

Each finding is a set-health item (lib.plan_set_health.COLLECTION; the kinds
below) holding its plain sentence and its PLACES: sheet, file, page, the box
of each printed figure, and the figure as printed. A place's crop is rendered
on demand (render_place), exactly as a spot question's is.

Pure: words in, items out. The page reads and the routes are server.py's.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

KIND_SIZE = "drawings_disagree_size"
KIND_LA_ROOM = "drawings_disagree_light_air"
KIND_LA_SHORT = "light_air_short"
KIND_LA_MARGINAL = "light_air_marginal"
KIND_LA_MISSING = "light_air_apt_missing"
#: a door or window mark on the plans and on the elevations (lib.plan_elevation_marks)
KIND_ELEVATION = "drawings_disagree_elevation"
#: what was compared (never a finding): written whenever any check read something, so "no
#: disagreement" is said as "compared N, found none" and never read off an empty collection
KIND_CHECKED = "drawings_checked"
#: the check itself failed: said, never read as "nothing disagrees"
KIND_UNREAD = "drawings_check_unread"

FINDING_KINDS = (KIND_SIZE, KIND_ELEVATION, KIND_LA_ROOM, KIND_LA_SHORT, KIND_LA_MARGINAL, KIND_LA_MISSING)
KINDS = FINDING_KINDS + (KIND_CHECKED, KIND_UNREAD)

#: a size label belongs to a tag only within this many drawing points (Baily: 9-10 pt on every one of 554)
REACH_PT = 20.0
#: a Light & Air shortfall this small (SF) is rounding-sized: grouped under one line (Baily: 0.02 to 0.23)
MARGINAL_SF = 0.25
#: figures this close (SF) are the same figure
EPS = 0.005
#: at most this many places ride on one finding (the picture list stays short)
MAX_PLACES = 4
#: a slab finding names every sheet its floors rest on (one picture each), up to this many
MAX_SLAB_PLACES = 8

SIZE_PAGE = re.compile(r"\d+\s*[\"”]\s*[xX]\s*\d+\s*[\"”]")
LIGHT_AIR_PAGE = re.compile(r"LIGHT\s*(?:&|AND)\s*AIR", re.I)
UNIT_LIST_PAGE = re.compile(r"UNITS?\s+(?:TYPE\s+|MIX\s+)?SCHEDULE", re.I)
_SIZE = re.compile(r"^(\d+)[\"”]\s*[xX]\s*(\d+)[\"”]$")
_UNIT = re.compile(r"^#?(\d{1,2})([A-Z]{1,2})$")
_FIG = re.compile(r"^\d[\d,]*(?:\.\d+)?$")


# ── words → lines ──────────────────────────────────────────────────────────

_LINE_CACHE: Dict[str, Any] = {}


def _lines(boxes: Sequence[tuple], h_tol: float = 0.4, split: Optional[float] = None) -> List[List[tuple]]:
    """Left-to-right words grouped into lines, top to bottom: a word joins the line whose first
    word's centre is within h_tol of the word's height. One sort and one sweep (the page has tens of
    thousands of words), kept for the page being read."""
    key = (id(boxes), len(boxes), h_tol, split)
    if _LINE_CACHE.get("key") == key:
        return _LINE_CACHE["lines"]
    groups: List[List[tuple]] = []
    ref = None
    for b in sorted((c for c in boxes if c[5] == "ltr"), key=lambda c: (c[2] + c[4]) / 2):
        cy, hh = (b[2] + b[4]) / 2, b[4] - b[2]
        if ref is not None and cy - ref <= h_tol * max(hh, 1e-6):
            groups[-1].append(b)
        else:
            groups.append([b])
        ref = cy                                   # chained: a band ends at a gap, not at a drift
    # one band of the sheet holds every word at that height: a LINE is a run of them with no wide gap
    lines: List[List[tuple]] = []
    for g in groups:
        g.sort(key=lambda c: c[1])
        cur = [g[0]]
        for b in g[1:]:
            if split is not None and b[1] - cur[-1][3] > split * max(b[4] - b[2], 1e-6):
                lines.append(cur)
                cur = [b]
            else:
                cur.append(b)
        lines.append(cur)
    _LINE_CACHE.update(key=key, lines=lines, boxes=boxes)
    return lines


def _union(bs: Iterable[tuple]) -> List[float]:
    """The box (in the sheet's own frame) of a run of words; a word turned into the reading frame
    (_virtual) carries its own box as the last item."""
    bs = [(b[6] if len(b) > 6 else b[1:5]) for b in bs]
    return [round(min(b[0] for b in bs), 1), round(min(b[1] for b in bs), 1),
            round(max(b[2] for b in bs), 1), round(max(b[3] for b in bs), 1)]


DIRECTIONS = ("ltr", "btt", "ttb", "rtl")


def _virtual(boxes: Sequence[tuple], d: str) -> List[tuple]:
    """The words of one reading direction, turned so that they read left to right (a door drawn
    along a wall prints its size and tag turned). Each keeps its own box as the last item."""
    out = []
    for b in boxes:
        if b[5] != d:
            continue
        x0, y0, x1, y1 = b[1:5]
        v = {"ltr": (x0, y0, x1, y1), "btt": (-y1, x0, -y0, x1), "ttb": (y0, -x1, y1, -x0),
             "rtl": (-x1, -y1, -x0, -y0)}[d]
        out.append((b[0], v[0], v[1], v[2], v[3], "ltr", (x0, y0, x1, y1)))
    return out


def _all_lines(boxes: Sequence[tuple]) -> List[List[tuple]]:
    """Every line of every reading direction, each read left to right."""
    out: List[List[tuple]] = []
    for d in DIRECTIONS:
        vb = _virtual(boxes, d) if d != "ltr" else list(boxes)
        if vb:
            out += _lines(vb, split=3.0)
    return out


def size_labels(boxes: Sequence[tuple]) -> List[dict]:
    """Every printed `36" x 100"` (as one word, or two or three words a space apart):
    {"w", "h", "text", "box"}. Nothing else is a size."""
    out: List[dict] = []
    for ln in _all_lines(boxes):
        n = len(ln)
        used = set()
        for i in range(n):
            if i in used:
                continue
            for span in (3, 2, 1):
                run = ln[i:i + span]
                if len(run) < span:
                    continue
                hh = max(b[4] - b[2] for b in run)
                if any(run[k + 1][1] - run[k][3] > 1.5 * hh for k in range(span - 1)):
                    continue
                m = _SIZE.match("".join(b[0] for b in run))
                if m:
                    out.append({"w": int(m.group(1)), "h": int(m.group(2)),
                                "text": f"{m.group(1)}\" x {m.group(2)}\"", "box": _union(run)})
                    used.update(range(i, i + span))
                    break
    return out


_TAG_SHAPE = re.compile(r"^[A-Z]{1,2}\d{1,2}$")


def tag_words(boxes: Sequence[tuple], tags: Iterable[str]) -> List[dict]:
    """Every printed tag-SHAPED mark (G2, S18, W1; a word, or two words a space apart that make
    one), each saying whether the schedule lists it: {"tag", "box", "known"}. The marks the
    schedule does not list are kept because a label beside S18 must not be paired with the S36
    next to it - they decide who is nearest, and are never compared."""
    want = {str(t).upper() for t in tags}
    out: List[dict] = []
    for ln in _all_lines(boxes):
        n = len(ln)
        used = set()
        for i in range(n):
            if i in used:
                continue
            for span in (2, 1):
                run = ln[i:i + span]
                if len(run) < span:
                    continue
                hh = max(b[4] - b[2] for b in run)
                if span == 2 and run[1][1] - run[0][3] > 0.8 * hh:
                    continue
                t = "".join(b[0] for b in run).upper()
                if t in want or _TAG_SHAPE.match(t):
                    out.append({"tag": t, "box": _union(run), "known": t in want})
                    used.update(range(i, i + span))
                    break
    return out


def _centre(b: Sequence[float]) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _gap(a: Sequence[float], b: Sequence[float]) -> float:
    """Distance between two boxes (0 when they touch)."""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _clear(ds: Sequence[float], reach: float) -> bool:
    """The nearest is within reach and nothing else is nearly as near: the second is at least
    2.5 times as far and 8 points further (a label 2 points from its tag and 19 from the next one
    belongs to the first; two at 9 and 12 belong to neither, as far as proof goes)."""
    ds = sorted(ds)
    if not ds or ds[0] > reach:
        return False
    return len(ds) == 1 or ds[1] >= max(2.5 * ds[0], ds[0] + 8.0)


def pair_sizes(sizes: Sequence[dict], tags: Sequence[dict], reach: float = REACH_PT
               ) -> Tuple[List[dict], int]:
    """([{"tag", "w", "h", "text", "box", "tag_box"}], n sizes not paired).

    PROVEN PAIRS ONLY. A label and a tag are paired when each is the CLEAR nearest of the other
    (_clear) within `reach`, counting every tag-shaped mark - a label whose nearest mark is one the
    schedule does not list (S18) is never given to a listed tag next to it. An ambiguity is skipped
    and counted, never guessed."""
    horizon = max(60.0, 3 * reach)
    d: Dict[Tuple[int, int], float] = {}
    near_s: Dict[int, List[Tuple[float, int]]] = defaultdict(list)
    near_t: Dict[int, List[Tuple[float, int]]] = defaultdict(list)
    for i, s in enumerate(sizes):
        for j, t in enumerate(tags):
            g = _gap(s["box"], t["box"])
            if g <= horizon:
                near_s[i].append((g, j))
                near_t[j].append((g, i))
    pairs = []
    for i, s in enumerate(sizes):
        if not _clear([g for g, _j in near_s.get(i, [])], reach):
            continue
        g, j = min(near_s[i])
        t = tags[j]
        if not t.get("known", True) or not _clear([gg for gg, _i in near_t[j]], reach):
            continue
        if min(near_t[j])[1] != i:
            continue
        pairs.append(dict(s, tag=t["tag"], tag_box=t["box"]))
    return pairs, len(sizes) - len(pairs)


# ── Light & Air tables ─────────────────────────────────────────────────────

LA_COLUMNS = ("room area", "light required", "light provided", "air required", "air provided")


def _header_columns(boxes: Sequence[tuple], row_box: Sequence[float]) -> Optional[List[float]]:
    """The x-centres of the table's five columns (Area, Required, Provided, Required, Provided)
    from the header line nearest above the row, or None when that line does not print them."""
    best = None
    for hl in _lines(boxes):
        txt = [c[0] for c in hl]
        if not ("Room" in txt and "Area" in txt and ("Required" in txt or "Provided" in txt)):
            continue
        hy = max(c[4] for c in hl)
        if hy <= row_box[1] + 1 and (best is None or hy > best[0]):
            if abs(max(c[1] for c in hl) - row_box[2]) < 4000:
                best = (hy, hl)
    if best is None:
        return None
    hl = best[1]
    area = next((c for c in hl if c[0] == "Area"), None)
    rp = [c for c in hl if c[0] in ("Required", "Provided")]
    if area is None or [c[0] for c in rp] != ["Required", "Provided", "Required", "Provided"]:
        return None
    cols = [(area[1] + area[3]) / 2]
    for c in rp:
        nxt = [d for d in hl if d[1] > c[3] - 0.5 and d[1] - c[3] <= 1.2 * (c[4] - c[2]) and "%" in d[0]]
        right = nxt[0][3] if nxt else c[3]
        cols.append((c[1] + right) / 2)
    return cols if all(cols[k] < cols[k + 1] for k in range(4)) else None


def light_air_figures(boxes: Sequence[tuple]) -> Tuple[List[dict], int]:
    """([{"unit", "units", "name", "fig", "box", "text"}], n rows left unread).

    `fig` is [area, light required, light provided, air required, air provided] (the last two
    None when the row prints none). A row is read only when its figures map ONE-TO-ONE onto the
    header's columns, left to right; any other row is counted unread, never guessed."""
    from lib import plan_areas
    rows = plan_areas.light_air_rows(boxes)
    out: List[dict] = []
    unread = 0
    ltr = [b for b in boxes if b[5] == "ltr"]
    for r in rows:
        cols = _header_columns(boxes, r.box)
        if cols is None or not r.units:
            unread += 1
            continue
        cy = (r.box[1] + r.box[3]) / 2
        hh = max(1e-6, r.box[3] - r.box[1])
        line = sorted((b for b in ltr if abs((b[2] + b[4]) / 2 - cy) <= 0.4 * hh and b[1] >= r.box[0] - 1
                       and b[1] <= max(cols) + 4 * hh), key=lambda b: b[1])
        figs: List[Tuple[float, Tuple[float, float, float]]] = []
        k = 0
        while k < len(line) - 1:
            if _FIG.match(line[k][0]) and line[k + 1][0].upper() == "SF":
                figs.append((float(line[k][0].replace(",", "")), (line[k][1], line[k][3], line[k + 1][3])))
                k += 2
            else:
                k += 1
        if len(figs) not in (3, 5):
            unread += 1
            continue
        spread = [min(range(5), key=lambda c: abs((x0 + x1) / 2 - cols[c])) for _v, (x0, x1, _x2) in figs]
        if spread != list(range(len(figs))):
            unread += 1
            continue
        vals = [v for v, _ in figs]
        out.append({"unit": r.unit, "units": list(r.units), "name": r.name,
                    "fig": vals + [None] * (5 - len(vals)),
                    "box": [round(x, 1) for x in (r.box[0], r.box[1], max(x2 for _v, (_x0, _x1, x2) in figs), r.box[3])],
                    "text": " | ".join(f"{v:g}" for v in vals)})
    return out, unread


def unit_list(boxes: Sequence[tuple]) -> Dict[str, List[float]]:
    """{unit id: box} from the dwelling-unit schedule page: "APT. #5L" printed in the LIST column
    (the x that holds the most unit labels - the rest are the plans' own labels)."""
    found: List[Tuple[str, List[float]]] = []
    for ln in _lines(boxes):
        for i in range(1, len(ln)):
            m = _UNIT.match(ln[i][0])
            if m and ln[i - 1][0].upper().rstrip(".") == "APT" and ln[i][1] - ln[i - 1][3] <= 1.5 * (ln[i][4] - ln[i][2]):
                found.append((m.group(1) + m.group(2), _union([ln[i - 1], ln[i]])))
    cols: Dict[int, List[Tuple[str, List[float]]]] = defaultdict(list)
    for u, b in found:
        cols[round(b[0] / 5)].append((u, b))
    if not cols:
        return {}
    biggest = max(cols.values(), key=len)
    return {u: b for u, b in biggest}


# ── words a person reads ───────────────────────────────────────────────────

def _inch(w: int, h: int) -> str:
    return f"{w} in x {h} in"


def _sheet_sort_key(s: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", s)]


def sheets_phrase(sheets: Iterable[str]) -> str:
    """"A-103 to A-105", "A-101 and A-102", "A-101, A-103 and A-105"."""
    ss = sorted({s for s in sheets if s}, key=_sheet_sort_key)
    runs: List[List[str]] = []
    for s in ss:
        m = re.match(r"^(.*?)(\d+)$", s)
        if runs and m:
            pm = re.match(r"^(.*?)(\d+)$", runs[-1][-1])
            if pm and pm.group(1) == m.group(1) and int(m.group(2)) == int(pm.group(2)) + 1:
                runs[-1].append(s)
                continue
        runs.append([s])
    parts = [f"{r[0]} to {r[-1]}" if len(r) >= 3 else " and ".join(r) if len(r) == 2 else r[0] for r in runs]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _fmt(v: float) -> str:
    return f"{v:.2f}"


def _place(page: dict, box: Sequence[float], printed: str, role: str, what: str = "") -> dict:
    return {"sheet": page["label"], "file_id": str(page.get("file_id")), "file_hash": page.get("file_hash"),
            "page_number": page.get("page_number"), "box": [round(float(x), 1) for x in box],
            "printed": printed, "role": role, **({"what": what} if what else {})}


def _key(kind: str, *parts: Any) -> str:
    return hashlib.sha1("|".join([kind] + [str(p) for p in parts]).encode()).hexdigest()[:16]


# ── check 1: door / window size labels ─────────────────────────────────────

def size_findings(reads: Sequence[dict], kind_of: Dict[str, str], schedule_sheets: Iterable[str],
                  track: str) -> List[dict]:
    """`reads`: one per page {"page": {...label...}, "pairs": [pair_sizes' pairs]}."""
    sched = set(schedule_sheets)
    by_tag: Dict[str, List[Tuple[dict, dict]]] = defaultdict(list)
    for r in reads:
        for p in r["pairs"]:
            by_tag[p["tag"]].append((r["page"], p))
    items: List[dict] = []
    for tag in sorted(by_tag):
        seen = by_tag[tag]
        sizes = sorted({(p["w"], p["h"]) for _pg, p in seen})
        if len(sizes) < 2:
            continue
        noun = kind_of.get(tag) or "door"
        sheets_of = {sz: sorted({pg["label"] for pg, p in seen if (p["w"], p["h"]) == sz}) for sz in sizes}
        sched_sz = sorted({(p["w"], p["h"]) for pg, p in seen if pg["label"] in sched})
        ref, how = None, ""
        if len(sched_sz) == 1:
            ref, how = sched_sz[0], "schedule"
        elif not sched_sz:
            top = sorted(sizes, key=lambda sz: -len(sheets_of[sz]))
            if len(sheets_of[top[0]]) >= 2 and len(sheets_of[top[0]]) > len(sheets_of[top[1]]):
                ref, how = top[0], "sheets"
        if ref is not None:
            for sz in sizes:
                if sz == ref:
                    continue
                flagged = [(pg, p) for pg, p in seen if (p["w"], p["h"]) == sz]
                refs = [(pg, p) for pg, p in seen if (p["w"], p["h"]) == ref]
                fl_sheets = sorted({pg["label"] for pg, _p in flagged}, key=_sheet_sort_key)
                sched_here = sorted({pg["label"] for pg, _p in refs if pg["label"] in sched}, key=_sheet_sort_key)
                other = sorted({pg["label"] for pg, _p in refs if pg["label"] not in sched}, key=_sheet_sort_key)
                said = []
                if sched_here:
                    said.append(f"the {noun} schedule ({sheets_phrase(sched_here)})")
                if other:
                    said.append(sheets_phrase(other))
                who = " and ".join(said)
                sentence = (f"{sheets_phrase(fl_sheets)}: {noun} {tag} is labelled {_inch(*sz)}, but {who} say "
                            f"{_inch(*ref)}. Check with the architect.")
                places = [_place(pg, p["box"], p["text"], "flagged") for pg, p in flagged[:2]]
                refs_sorted = sorted(refs, key=lambda x: (x[0]["label"] not in sched, _sheet_sort_key(x[0]["label"])))
                places += [_place(pg, p["box"], p["text"], "reference") for pg, p in refs_sorted[:MAX_PLACES - len(places)]]
                items.append(_item(KIND_SIZE, fl_sheets[0], f"{tag} {_inch(*sz)}", track, sentence, places,
                                   tag=tag, printed=_inch(*sz), agreed=_inch(*ref), basis=how, counts=_per_sheet(flagged),
                                   first_on={pg["label"]: _place(pg, p["box"], p["text"], "flagged")["box"] for pg, p in reversed(flagged)},
                                   agree_counts=_per_sheet([(pg, p) for pg, p in refs if pg["label"] not in sched])))
        else:
            first, second = sizes[0], sizes[1]
            sh1, sh2 = sheets_of[first], sheets_of[second]
            sentence = (f"{noun.capitalize()} {tag} is labelled {_inch(*first)} on {sheets_phrase(sh1)} and "
                        f"{_inch(*second)} on {sheets_phrase(sh2)}; the drawings do not say which is right. "
                        "Check with the architect.")
            places = []
            for sz in sizes[:2]:
                pg, p = next((pg, p) for pg, p in seen if (p["w"], p["h"]) == sz)
                places.append(_place(pg, p["box"], p["text"], "flagged"))
            items.append(_item(KIND_SIZE, sh1[0], f"{tag} " + " / ".join(_inch(*s) for s in sizes), track, sentence,
                               places, tag=tag, printed=_inch(*first), agreed=None, basis="tie"))
    return items


def _per_sheet(got: Sequence[Tuple[dict, dict]]) -> Dict[str, int]:
    """{sheet: how many labels}: every one of them, not only the places kept for a picture."""
    return dict(sorted(Counter(str(pg["label"]) for pg, _p in got).items()))


def _item(kind: str, sheet: Optional[str], subject: str, track: str, sentence: str,
          places: List[dict], **extra: Any) -> dict:
    return {"kind": kind, "sheet": sheet, "subject": subject, "track": track,
            "key": _key(kind, track, sheet, subject), "detail": sentence, "sentence": sentence,
            "places": places, **extra}


# ── check 2: Light & Air ───────────────────────────────────────────────────

def _near(a: Optional[float], b: Optional[float]) -> bool:
    return a is None or b is None or abs(a - b) <= EPS


def light_air_findings(tables: Sequence[dict], units_listed: Dict[str, Tuple[dict, List[float]]],
                       track: str) -> List[dict]:
    """`tables`: one per Light & Air sheet {"page": {...}, "rows": [light_air_figures' rows]}.
    `units_listed`: {unit: (the unit schedule's page, its box)}."""
    items: List[dict] = []
    rows = [(t["page"], r) for t in tables for r in t["rows"]]
    # (a) one apartment's room on two sheets, two sets of figures
    folded: set = set()
    by_key: Dict[Tuple[str, str], Dict[str, List[Tuple[dict, dict]]]] = defaultdict(lambda: defaultdict(list))
    for pg, r in rows:
        for u in r["units"]:
            by_key[(u, r["name"])][pg["label"]].append((pg, r))
    done: set = set()
    for (unit, name), per_sheet in sorted(by_key.items()):
        sheets = sorted(per_sheet, key=_sheet_sort_key)
        if len(sheets) < 2 or any(len(per_sheet[s]) != 1 for s in sheets):
            continue
        for i in range(len(sheets)):
            for j in range(i + 1, len(sheets)):
                (pa, ra), (pb, rb) = per_sheet[sheets[i]][0], per_sheet[sheets[j]][0]
                if (id(ra), id(rb)) in done:
                    continue
                diff = [c for c in range(5) if not _near(ra["fig"][c], rb["fig"][c])]
                if not diff:
                    continue
                done.add((id(ra), id(rb)))
                common = [u for u in ra["units"] if u in rb["units"]]
                apt = "APT " + ", ".join(common)
                parts = [f"{LA_COLUMNS[c]} {_fmt(ra['fig'][c])} SF on {pa['label']} but {_fmt(rb['fig'][c])} SF on {pb['label']}"
                         for c in diff]
                sentence = f"Light & Air table: {apt} {name} shows " + "; ".join(parts)
                for pg, r in ((pa, ra), (pb, rb)):
                    s = _short(r)
                    if s:
                        sentence += (f". On {pg['label']} the table itself shows {_fmt(s[1])} SF of {s[0]} provided "
                                     f"against {_fmt(s[2])} SF required")
                        folded.add(id(r))
                sentence += ". Check with the architect."
                items.append(_item(
                    KIND_LA_ROOM, pa["label"], f"{apt} {name}", track, sentence,
                    [_place(pa, ra["box"], ra["text"], "flagged", f"{apt} {name} on {pa['label']}"),
                     _place(pb, rb["box"], rb["text"], "flagged", f"{apt} {name} on {pb['label']}")],
                    apt=common, room=name, columns=[LA_COLUMNS[c] for c in diff]))
    # (b) the table's own row says it falls short
    marginal: List[Tuple[dict, dict, Tuple[str, float, float]]] = []
    for pg, r in rows:
        s = _short(r)
        if not s or id(r) in folded:
            continue
        if _worst(r) <= MARGINAL_SF:
            marginal.append((pg, r, s))
        else:
            apt = "APT " + ", ".join(r["units"])
            sentence = (f"{pg['label']}: the table itself shows less {s[0]} than it requires - {apt} {r['name']} "
                        f"has {_fmt(s[1])} SF provided and {_fmt(s[2])} SF required. Check with the architect.")
            items.append(_item(KIND_LA_SHORT, pg["label"], f"{apt} {r['name']}", track, sentence,
                               [_place(pg, r["box"], r["text"], "flagged", f"{apt} {r['name']}")],
                               apt=r["units"], room=r["name"], shortfall=round(_worst(r), 2)))
    if marginal:
        marginal.sort(key=lambda m: (_sheet_sort_key(m[0]["label"]), m[1]["box"][1]))
        lo = min(_worst(r) for _pg, r, _s in marginal)
        hi = max(_worst(r) for _pg, r, _s in marginal)
        sheets = sorted({pg["label"] for pg, _r, _s in marginal}, key=_sheet_sort_key)
        sentence = (f"{sheets_phrase(sheets)}: the table itself shows less light or air than it requires in "
                    f"{len(marginal)} room{'s' if len(marginal) != 1 else ''}, each short by only {_fmt(lo)} to "
                    f"{_fmt(hi)} SF. That is small enough to be rounding, but it is what the table says.")
        items.append(_item(
            KIND_LA_MARGINAL, sheets[0], f"{len(marginal)} rooms", track, sentence,
            [_place(pg, r["box"], r["text"], "flagged",
                    f"APT {', '.join(r['units'])} {r['name']}: {_fmt(s[1])} SF provided, {_fmt(s[2])} SF required")
             for pg, r, s in marginal],
            rooms=[{"sheet": pg["label"], "apt": r["units"], "room": r["name"], "kind": s[0],
                    "provided": s[1], "required": s[2]} for pg, r, s in marginal],
            shortfall_min=round(lo, 2), shortfall_max=round(hi, 2)))
    # (c) an apartment the unit schedule lists, no row in the table that covers its floor
    if units_listed and tables:
        covered = {u for _pg, r in rows for u in r["units"]}
        floors: Dict[str, List[str]] = defaultdict(list)
        for u in units_listed:
            floors[_UNIT.match(u).group(1)].append(u)
        missing: List[str] = []
        for fl, us in sorted(floors.items()):
            hit = [u for u in us if u in covered]
            # a table that holds at least half of a floor's apartments IS that floor's table
            if hit and len(hit) * 2 >= len(us):
                missing += [u for u in us if u not in covered]
        if missing:
            missing.sort(key=lambda u: (int(_UNIT.match(u).group(1)), u))
            floors_missing = sorted({_UNIT.match(u).group(1) for u in missing}, key=int)
            table_sheets = sorted({pg["label"] for pg, r in rows
                                   if any(_UNIT.match(u).group(1) in floors_missing for u in r["units"])},
                                  key=_sheet_sort_key)
            upg, ubox = units_listed[missing[0]][0], units_listed[missing[0]][1]
            apts = ", ".join(missing)
            sentence = (f"The unit schedule ({upg['label']}) lists apartment{'s' if len(missing) != 1 else ''} {apts}, "
                        f"which {'are' if len(missing) != 1 else 'is'} missing from the Light & Air table on "
                        f"{sheets_phrase(table_sheets)}. Ask the architect to add them.")
            places = [_place(upg, units_listed[missing[0]][1], f"APT. #{missing[0]}", "reference",
                             f"{upg['label']} lists apartment {missing[0]}")]
            for t in tables:
                if t["page"]["label"] in table_sheets and t["rows"] and len(places) < MAX_PLACES:
                    last = max(t["rows"], key=lambda r: r["box"][3])
                    places.append(_place(t["page"], last["box"], "end of the table", "flagged",
                                         f"The Light & Air table on {t['page']['label']} stops here"))
            items.append(_item(KIND_LA_MISSING, table_sheets[0] if table_sheets else upg["label"], apts, track,
                               sentence, places, apts=missing))
    return items


def _short(r: dict) -> Optional[Tuple[str, float, float]]:
    """("light" | "air", provided, required) of the row's worse shortfall, or None."""
    f = r["fig"]
    got = []
    if f[1] is not None and f[2] is not None and f[2] + EPS < f[1]:
        got.append(("light", f[2], f[1]))
    if f[3] is not None and f[4] is not None and f[4] + EPS < f[3]:
        got.append(("air", f[4], f[3]))
    return max(got, key=lambda g: g[2] - g[1]) if got else None


def _worst(r: dict) -> float:
    s = _short(r)
    return (s[2] - s[1]) if s else 0.0


# ── the stage ──────────────────────────────────────────────────────────────

def _label(p: dict) -> str:
    from lib.plan_set_health import sheet_stem
    return sheet_stem(p.get("sheet_number")) or str(p.get("sheet_number") or "").strip() \
        or f"{p.get('file_name')} p{p.get('page_number')}"


def check(tracks: Sequence[Tuple[str, Sequence[dict]]], open_page: Callable[[dict], Any],
          opening_schedules: Sequence[dict], schedules_read: Sequence[dict],
          tick: Optional[Callable[[int, int], Any]] = None, stats: Optional[Dict[str, Any]] = None) -> List[dict]:
    """Every finding of one pass, plus one `drawings_checked` item saying what was compared.
    `tracks`: [(track, pages)], pages with raw_text; `opening_schedules` + `schedules_read`: the
    door/window schedules the pass counted against (lib.plan_openings.families)."""
    from lib import plan_openings as popen
    fams = popen.families(list(opening_schedules or []) + list(schedules_read or []))
    kind_of = {t: f.get("kind") for f in fams.values() for t in f.get("tags") or [] if f.get("kind")}
    sched_sheets = {str(s) for r in schedules_read or [] for s in (r.get("read_from") or [])}
    sched_labels = {re.sub(r"\.\d\d$", "", s) for s in sched_sheets}
    items: List[dict] = []
    tot = {"size_labels": 0, "size_labels_paired": 0, "size_labels_not_paired": 0, "tags_compared": 0,
           "light_air_rows": 0, "light_air_rows_unread": 0, "light_air_sheets": [], "units_listed": 0,
           "size_sheets": []}
    read_pages: List[str] = []
    total = sum(len(ps) for _t, ps in tracks)
    done = 0
    for track, pages in tracks:
        want_size = bool(kind_of)
        reads: List[dict] = []
        tables: List[dict] = []
        units_listed: Dict[str, Tuple[dict, List[float]]] = {}
        seen_pages: set = set()
        la_here = need_la_somewhere(pages)
        for p in pages:
            done += 1
            if tick is not None:
                try:
                    tick(done - 1, total)
                except Exception:
                    pass
            text = p.get("raw_text") or ""
            need_size = want_size and len(SIZE_PAGE.findall(text)) >= 1
            need_la = bool(LIGHT_AIR_PAGE.search(text))
            need_units = bool(UNIT_LIST_PAGE.search(text)) and la_here
            if not (need_size or need_la or need_units):
                continue
            ident = (p.get("file_id"), p.get("page_number"))
            if ident in seen_pages:
                continue
            seen_pages.add(ident)
            pg = None
            try:
                pg = open_page(p)
                boxes = list(pg.directed_word_boxes)
            except Exception:
                continue                                  # a page that cannot be read compares nothing
            finally:
                if pg is not None and hasattr(pg, "close"):
                    pg.close()
            read_pages.append(_label(p))
            page = {"label": _label(p), "file_id": p.get("file_id"), "file_hash": p.get("file_hash"),
                    "page_number": p.get("page_number"), "file_name": p.get("file_name")}
            if need_size:
                sizes = size_labels(boxes)
                tags = tag_words(boxes, kind_of)
                if sizes and tags:
                    pairs, loose = pair_sizes(sizes, tags)
                    tot["size_labels"] += len(sizes)
                    tot["size_labels_paired"] += len(pairs)
                    tot["size_labels_not_paired"] += loose
                    if pairs:
                        tot["size_sheets"].append(page["label"])
                        reads.append({"page": page, "pairs": pairs})
            if need_la:
                rows, unread = light_air_figures(boxes)
                tot["light_air_rows_unread"] += unread
                if rows:
                    tot["light_air_rows"] += len(rows)
                    tot["light_air_sheets"].append(page["label"])
                    tables.append({"page": page, "rows": rows})
            if need_units:
                got = unit_list(boxes)
                if len(got) >= 10:
                    units_listed = {u: (page, b) for u, b in got.items()}
                    tot["units_listed"] = len(got)
        sched_here = {r["page"]["label"] for r in reads if r["page"]["label"] in sched_labels}
        items += size_findings(reads, kind_of, sched_here, track)
        tot["tags_compared"] += len({p_["tag"] for r in reads for p_ in r["pairs"]})
        items += light_air_findings(tables, units_listed, track)
    if stats is not None:                      # what was looked at, even when nothing was compared
        stats.update(tot, pages_read=len(read_pages), tags=sorted(kind_of))
    if tot["size_labels_paired"] or tot["light_air_rows"] or tot["units_listed"]:
        items.append(checked(tot, len([i for i in items if i["kind"] in FINDING_KINDS])))
    return items


def need_la_somewhere(pages: Sequence[dict]) -> bool:
    return any(LIGHT_AIR_PAGE.search(p.get("raw_text") or "") for p in pages)


def checked(tot: Dict[str, Any], found: int) -> dict:
    bits = []
    if tot["size_labels_paired"]:
        bits.append(f"{tot['size_labels_paired']} door and window size labels (for {tot['tags_compared']} tags)")
    if tot["light_air_rows"]:
        bits.append(f"{tot['light_air_rows']} Light & Air rows on {', '.join(sorted(set(tot['light_air_sheets'])))}")
    if tot["units_listed"]:
        bits.append(f"the {tot['units_listed']} apartments in the unit schedule")
    return {"kind": KIND_CHECKED, "sheet": None, "subject": None, "track": None, "found": found,
            "compared": dict(tot, light_air_sheets=sorted(set(tot["light_air_sheets"])),
                             size_sheets=sorted(set(tot["size_sheets"]))),
            "detail": "Drawings checked against themselves: " + "; ".join(bits)
                      + f". {found} disagreement{'s' if found != 1 else ''} found."}


def unread(error: BaseException) -> dict:
    return {"kind": KIND_UNREAD, "sheet": None, "subject": type(error).__name__, "track": None,
            "detail": f"the check of the drawings against themselves did not run: {type(error).__name__}"}


# ── check 3: the slab thickness, structural plans against the architect's assemblies ─────────────

#: computed from the stored text rows each time (lib.plan_deck_height facts), never stored: the list route adds these to
#: what the last reading stored
KIND_SLAB = "drawings_disagree_slab"


def _slab_level_words(tokens: Sequence[str], names: Dict[str, str]) -> str:
    """"floors 3 and 4", "floors 2 to 7", "the roof", "the bulkhead roof"."""
    nums = sorted(int(t[6:]) for t in tokens if re.fullmatch(r"FLOOR_\d+", t))
    rest = [names.get(t) or t.title() for t in tokens if not re.fullmatch(r"FLOOR_\d+", t)]
    parts = []
    if nums:
        runs: List[List[int]] = []
        for n in nums:
            if runs and n == runs[-1][-1] + 1:
                runs[-1].append(n)
            else:
                runs.append([n])
        txt = [f"{r[0]} to {r[-1]}" if len(r) >= 3 else " and ".join(str(x) for x in r) if len(r) == 2 else str(r[0]) for r in runs]
        parts.append(("floor " if len(nums) == 1 else "floors ") + (txt[0] if len(txt) == 1 else ", ".join(txt[:-1]) + " and " + txt[-1]))
    parts += ["the " + r.lower() for r in rest]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _fraction_text(x: float) -> str:
    from fractions import Fraction
    f = Fraction(x).limit_denominator(16)
    return str(int(f)) if f.denominator == 1 else f"{float(f):g}"


def first_per_sheet(fs: Sequence[dict]) -> List[dict]:
    """One fact per sheet (the first), in order: one picture per sheet a finding rests on."""
    out: Dict[str, dict] = {}
    for f in fs:
        out.setdefault(str(f.get("sheet")), f)
    return list(out.values())


def _own_text(f: dict) -> bool:
    from lib import plan_deck_height as dh
    return dh.is_proof(f)


def _slab_place(f: dict, role: str) -> dict:
    printed = re.sub(r"\s+", " ", str(f.get("needle") or f.get("quote") or "")).strip()[:90]
    return {"sheet": f.get("sheet"), "file_id": str(f.get("file_id")), "file_hash": f.get("file_hash"),
            "page_number": f.get("page_number"), "box": None, "printed": printed, "role": role,
            "needle": f.get("needle") or "", "context": f.get("context") or [], "region": f.get("region"),
            "what": f"On {f.get('sheet')} it says: {printed}"
                    # the same test the sentence uses (lib.plan_deck_height.is_proof): a picture tier, a callout row, a page the
                    # vision model read - none of it is the sheet's own text
                    + ("" if _own_text(f) else " (read from the picture of the sheet)")}


def _with_sheets(have: Optional[Sequence[dict]], more: Sequence[dict]) -> List[dict]:
    """the thicknesses of a line that holds on several floors, each with every floor's own sheets: never only the first floor's"""
    return [dict(a, sheets=list(dict.fromkeys(a["sheets"] + b["sheets"])), facts=a["facts"] + [f for f in b["facts"] if f not in a["facts"]])
            for a, b in zip(have or more, more)]


def slab_findings(levels: Optional[dict], facts: Sequence[dict], questions: Optional[Sequence[dict]] = None,
                  answers: Optional[dict] = None) -> List[dict]:
    """Where the STRUCTURAL plans print one slab thickness and the ARCHITECT's assemblies print another, grouped: one item
    per real difference (structural figure, architect figures), listing every floor it holds on - never one per floor. Also
    where two structural sheets name the same level with different thicknesses. Pure: the facts are
    lib.plan_deck_height.slab_facts and the levels its derive_levels / levels_from_record. The sentence says which figure
    the app uses (lib.plan_deck_height: the structural one, once it is proven from the sheet's own text), and, as a fact to
    check and never as an opinion, what fire rating the architect's assembly prints with its slab.
    With `questions` (lib.plan_deck_height.build_questions) and `answers`, every line says what resolve() really did on each
    floor it names: the structural figure used, not used yet (a person is asked), a conflict with a stored height, or
    a height a person chose after seeing both. Floors that differ in that are never on one line."""
    from lib import plan_deck_height as dh
    if not levels or not levels.get("intervals"):
        return []
    qmap = {dh.floor_key(q): q for q in (questions or [])}
    groups: Dict[tuple, dict] = {}
    names: Dict[str, str] = {}
    kept: Dict[tuple, dict] = {}          # floors counted with a person's figure that no structural plan prints
    typed: Dict[tuple, dict] = {}         # floors counted with an ENTERED or KEPT figure the architect does not print
    for iv, key in dh.keyed_storeys(levels):     # the same storeys build_questions asks about (a BASE PLANE is the first)
        tok = str(iv.get("to_token") or iv.get("to") or "")
        names[tok] = "bulkhead roof" if dh._above_kind(iv) == "bulkhead" else ("roof" if dh._above_kind(iv) == "roof" else str(iv.get("to") or tok))
        kind = dh._above_kind(iv)
        sv, arch = dh.structural_view(iv, facts), dh.architect_view(iv, facts)
        own_q = qmap.get(key)
        if sv and own_q is not None and answers is not None:
            ap = dh.resolve(own_q, answers)["answer"]
            if ap and not ap.get("settled") and all(abs(float(ap["picked_slab_in"]) - x["slab_in"]) >= 0.01 for x in sv):
                slab = float(ap["picked_slab_in"])
                who = ap.get("answered_by_name") or "Someone"
                did = "entered" if ap.get("entered") and ap.get("entered_by") in (None, who) else "answered"
                k_ = (kind, slab, tuple(x["slab_in"] for x in sv), who, dh.when(ap.get("answered_at")), str(ap["height_text"]), did)
                g = kept.setdefault(k_, {"tokens": []})
                g["tokens"].append(tok)
                g["sv"] = _with_sheets(g.get("sv"), sv)
        if arch and own_q is not None and answers is not None:
            ap = dh.resolve(own_q, answers)["answer"]
            off = [a for a in arch if ap and dh.by_hand(ap) and abs(float(ap["picked_slab_in"]) - a["slab_in"]) >= 0.001]
            if off:
                who = ap.get("answered_by_name") or "Someone"
                did = "entered" if ap.get("entered") and ap.get("entered_by") in (None, who) else "kept"
                k_ = (kind, float(ap["picked_slab_in"]), tuple(a["slab_in"] for a in off), who, dh.when(ap.get("answered_at")),
                      str(ap["height_text"]), did)
                g = typed.setdefault(k_, {"tokens": []})
                g["tokens"].append(tok)
                g["off"] = _with_sheets(g.get("off"), off)
        for x in sv:
            diff = [a for a in arch if abs(a["slab_in"] - x["slab_in"]) > 1e-6]
            if diff:
                # only floors the structural plans really settle (ONE structural figure, proven) share a "Used" line with
                # each other: the line says what lib.plan_deck_height.resolve() does for every floor it names
                used, own = len(sv) == 1 and bool(x["proof"]), None
                q = qmap.get(key)
                if questions is not None and q is None:
                    # the floor has no question (no wall type in the set runs slab to deck): no height is worked out or
                    # applied there, so no line may say it is "Used"
                    used, own, state = False, None, "none"
                elif q is not None and answers is not None:
                    r = dh.resolve(q, answers)
                    ap = r["answer"]
                    used = bool(ap) and abs(float(ap["picked_slab_in"]) - x["slab_in"]) < 0.01
                    own = ap if (ap and not used) else None
                    state = "used" if used else ("own:" + str(ap["height_text"]) if own else ("conflict" if r["state"] == "conflict" else "asked"))
                else:
                    used = False          # no answers given: a proposal is not "used" until a person confirms it (Roy, 2026-12-22)
                    state = "asked"
                k = ("arch", kind, x["slab_in"], tuple(a["slab_in"] for a in diff), state)
                g = groups.setdefault(k, {"tokens": [], "x": x, "diff": diff, "agree": [], "kind": kind, "used": used,
                                          "state": state, "own": own})
                g["tokens"].append(tok)
                g["agree"] += [a for a in arch if a not in diff and a not in g["agree"]]
                # every floor of the group brings its own structural sheet (S-202 for one, S-203 for the next)
                g["x"] = dict(g["x"], sheets=list(dict.fromkeys(g["x"]["sheets"] + x["sheets"])),
                              facts=g["x"]["facts"] + [f for f in x["facts"] if f not in g["x"]["facts"]],
                              others=g["x"]["others"] + [o for o in x["others"] if o not in g["x"]["others"]])
                g["diff"] = [dict(d0, sheets=list(dict.fromkeys(d0["sheets"] + a0["sheets"])),
                                  facts=d0["facts"] + [f for f in a0["facts"] if f not in d0["facts"]],
                                  fire=min((x_ for x_ in (d0.get("fire"), a0.get("fire")) if x_), default=None,
                                           key=lambda x_: (str(x_.get("hours")), str(x_.get("ul")))))
                             for d0 in g["diff"] for a0 in diff if abs(a0["slab_in"] - d0["slab_in"]) < 1e-6]
        if len(sv) > 1:
            used_in = None          # which structural figure resolve() applies on this floor, if any
            q = qmap.get(key)
            if q is not None and answers is not None:
                ap = dh.resolve(q, answers)["answer"]
                used_in = next((x["slab_in"] for x in sv if ap and abs(float(ap["picked_slab_in"]) - x["slab_in"]) < 0.01), None)
            who = (ap.get("answered_by_name") or "") if used_in is not None else ""
            k = ("struct", kind, tuple(x["slab_in"] for x in sv), used_in, who)
            g = groups.setdefault(k, {"tokens": [], "sv": sv, "kind": kind, "used_in": used_in, "who": who})
            g["sv"] = _with_sheets(g["sv"], sv)
            g["tokens"].append(tok)
    items: List[dict] = []
    for (kind, slab, _s, who, day, height, did), g in kept.items():
        tokens, sv = list(dict.fromkeys(g["tokens"])), g["sv"]
        where = _slab_level_words(tokens, names)
        printed = " and ".join(f'{_fraction_text(x["slab_in"])}" ({sheets_phrase(x["sheets"])})' for x in sv)
        sentence = (f'{who} {did} {dh._a(_fraction_text(slab) + chr(34))} slab on {where} on {day}. The structural plans print {printed}. '
                    f"The walls are counted {height} high, as {who} {did}. Check with the engineer before you order.")
        places = [_slab_place(f, "flagged") for x in sv for f in first_per_sheet(x["facts"])][:MAX_SLAB_PLACES]
        subject = f"{kind}:{_fraction_text(sv[0]['slab_in'])}:K{_fraction_text(slab)}:{','.join(tokens)}"
        items.append(_item(KIND_SLAB, sv[0]["sheets"][0], subject, "", sentence, places))
    for (kind, slab, _a, who, day, height, did), g in typed.items():
        tokens, off = list(dict.fromkeys(g["tokens"])), g["off"]
        where = _slab_level_words(tokens, names)
        printed = " and ".join(f'{_fraction_text(a["slab_in"])}" ({sheets_phrase(a["sheets"])})' for a in off)
        sentence = (f'{who} {did} {dh._a(_fraction_text(slab) + chr(34))} slab on {where} on {day}. The architect prints {printed}. '
                    f"The walls are counted {height} high, as {who} {did}. Check with the engineer before you order.")
        places = [_slab_place(f, "flagged") for a in off for f in first_per_sheet(a["facts"])][:MAX_SLAB_PLACES]
        subject = f"{kind}:A:{_fraction_text(off[0]['slab_in'])}:K{_fraction_text(slab)}:{','.join(tokens)}"
        items.append(_item(KIND_SLAB, off[0]["sheets"][0], subject, "", sentence, places))
    for k, g in groups.items():
        tokens = list(dict.fromkeys(g["tokens"]))
        where = _slab_level_words(tokens, names)
        what = {"floor": "floor assembly", "roof": "roof assembly", "bulkhead": "bulkhead roof assembly"}.get(g["kind"], "assembly")
        if k[0] == "struct":
            sv = g["sv"]
            vals = " and ".join(f'{_fraction_text(x["slab_in"])}" ({sheets_phrase(x["sheets"])})' for x in sv)
            if g["used_in"] is not None:
                said = dh.prints_words(sv)
                sentence = (f'{said}. {g["who"] or "Someone"} chose {_fraction_text(g["used_in"])}". The walls on {where} are '
                            f"counted with it. Ask the engineer to correct one of the sheets.")
            else:
                sentence = (f"Not used: two structural sheets give different slabs on {where}: {vals}. "
                            f"Ask the engineer to correct one of them.")
            places = [_slab_place(f, "flagged" if i else "other") for i, x in enumerate(sv) for f in first_per_sheet(x["facts"])][:MAX_SLAB_PLACES]
            subject = f"{g['kind']}:S:" + "/".join(_fraction_text(x["slab_in"]) for x in sv) + ":" + ",".join(tokens)
            items.append(_item(KIND_SLAB, sv[0]["sheets"][0], subject, "", sentence, places))
            continue
        x, diff = g["x"], g["diff"]
        S = _fraction_text(x["slab_in"])
        settled = g["used"]
        agree = [a for a in g["agree"]]
        who = sheets_phrase(x["sheets"])
        # three short lines: what is used, what disagrees, what to do. The rest is behind the tap (`more`).
        if settled:
            line1 = f'Used: {S}" slab on {where}, from the structural plans ({who})'
            if agree:
                line1 += "; the architect's detail on " + " and ".join(sheets_phrase(a["sheets"]) for a in agree) + " says the same"
            line1 += "."
        elif g["state"] == "none":
            line1 = (f'Not used: the structural plans say {S}" on {where} ({who}' + ("" if x["proof"] else ", read from the picture")
                     + "), but no wall type in the drawings runs slab to deck, so no wall height is worked out from it.")
        elif g["state"] == "conflict":
            line1 = (f'Not used yet: the structural plans say {S}" on {where} ({who}), but a different height was picked '
                     f"earlier, so neither is used until a person chooses.")
        elif g["own"]:
            line1 = (f'Not used: the structural plans say {S}" on {where} ({who}); the height {g["own"]["height_text"]} that '
                     f"a person picked is used instead.")
        else:
            line1 = (f'Not used yet: the structural plans say {S}" on {where} ({who}' + ("" if x["proof"] else ", read from the picture")
                     + "), so a person is asked.")
        line2 = "Disagrees: the architect's " + what + " says " + " and ".join(
            f'{_fraction_text(a["slab_in"])}" ({sheets_phrase(a["sheets"])})' for a in diff) + "."
        sent = [line1, line2, "Ask the architect or engineer to correct one."]
        more = []
        for o in x["others"]:
            more.append(f'{o["sheet"]} also prints {_fraction_text(o["inches"])}" for part of the slab, so {S}" is not claimed for that part.')
        for a in diff:
            fr = a.get("fire")
            if fr:
                bits = (f"{fr['hours']} hour fire-rated " if fr.get("hours") else "fire-rated ")
                more.append(f"A fact to check: the architect's {bits}{what}" + (f" (UL design {fr['ul']})" if fr.get("ul") else "")
                            + f' is described with the {_fraction_text(a["slab_in"])}" slab.')
        places = ([_slab_place(f, "other") for f in first_per_sheet(x["facts"])]
                  + [_slab_place(f, "flagged") for a in diff for f in first_per_sheet(a["facts"])])[:MAX_SLAB_PLACES]
        subject = f"{g['kind']}:{S}:" + "/".join(_fraction_text(a["slab_in"]) for a in diff) + ":" + ",".join(tokens)
        items.append(_item(KIND_SLAB, x["sheets"][0], subject, "", " ".join(sent), places, more=" ".join(more)))
    items.sort(key=lambda i: (i["subject"].split(":")[0] != "floor", i["subject"]))
    return items


def elevation_findings(levels: Optional[dict], elevations: Sequence[dict]) -> List[dict]:
    """Where a STRUCTURAL sheet's top-of-slab elevations put two levels a different distance apart than the architect's
    floor-to-floor does. Only the DIFFERENCE between two levels printed on the same sheet is compared (a datum offset between
    the sets is not a disagreement). `elevations`: lib.plan_deck_height.structural_elevations. The floor-to-floor the app
    uses stays the architect's; this says the structural sheet does not agree with it."""
    from lib import plan_deck_height as dh
    from lib import plan_floor_to_floor as f2f
    if not levels or not levels.get("intervals"):
        return []
    items: List[dict] = []
    seen: set = set()
    for iv in levels["intervals"]:
        fk, tk = dh.level_key(iv.get("from"), iv.get("from_token")), dh.level_key(iv.get("to"), iv.get("to_token"))
        for e in elevations:
            lv = e.get("levels") or {}
            if fk not in lv or tk not in lv or fk == tk:
                continue
            diff = lv[tk] - lv[fk]
            if abs(diff - iv["inches"]) <= 1:
                continue
            ident = (e["sheet"], fk, tk)
            if ident in seen:
                continue
            seen.add(ident)
            who = f"{e['sheet']}"
            sentence = (f"{who} puts the top of the {tk.lower().replace('_', ' ')} {f2f.feet_inches(diff)} above the top of the "
                        f"{fk.lower().replace('_', ' ')}; the architect's section ({levels.get('sheet') or 'the section'}) has "
                        f"{iv.get('text') or f2f.feet_inches(iv['inches'])} between them. The two do not agree: ask the architect "
                        f"and the engineer which is right. The app uses the architect's floor-to-floor.")
            places = [{"sheet": e["sheet"], "file_id": str(e.get("file_id")), "file_hash": e.get("file_hash"),
                       "page_number": e.get("page_number"), "box": None, "printed": e["quotes"].get(k, ""), "role": "flagged",
                       "needle": e["quotes"].get(k, "")[:40], "context": [], "region": None,
                       "what": f"On {e['sheet']} it says: {e['quotes'].get(k, '')}"} for k in (tk, fk)]
            items.append(_item(KIND_SLAB, e["sheet"], f"elevation:{fk}:{tk}:{e['sheet']}", "", sentence, places))
    return items


# ── the picture ────────────────────────────────────────────────────────────

CROP_MIN_W, CROP_MIN_H = 270.0, 187.5
CROP_MAX_W, CROP_MAX_H = 620.0, 430.0


def crop_clip(page_w: float, page_h: float, box: Sequence[float]) -> Tuple[float, float, float, float]:
    """The part of the sheet to show: the figure's box with room round it, at least 270 x 187 points,
    at most 620 x 430, kept on the sheet."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w = min(CROP_MAX_W, max(CROP_MIN_W, box[2] - box[0] + 120.0))
    h = min(CROP_MAX_H, max(CROP_MIN_H, box[3] - box[1] + 90.0))
    x0 = min(max(0.0, cx - w / 2), max(0.0, page_w - w))
    y0 = min(max(0.0, cy - h / 2), max(0.0, page_h - h))
    return (x0, y0, min(page_w, x0 + w), min(page_h, y0 + h))


def render_place(page: Any, place: dict, *, width_px: int = 900) -> bytes:
    """A PNG of one place: the sheet cut round the printed figure, the figure boxed in red (the
    one that disagrees) or blue (the one it disagrees with). `page`: lib.plan_page.PlanPage."""
    from io import BytesIO
    from PIL import ImageDraw
    box = place["box"]
    clip = crop_clip(page.width, page.height, box)
    dpi = max(72, int(72 * width_px / (clip[2] - clip[0])))
    img = page.render(clip, dpi)
    k = img.width / (clip[2] - clip[0])
    d = ImageDraw.Draw(img)
    colour = (185, 28, 28) if place.get("role") == "flagged" else (29, 78, 216)
    x0, y0, x1, y1 = ((box[0] - 4 - clip[0]) * k, (box[1] - 3 - clip[1]) * k,
                      (box[2] + 4 - clip[0]) * k, (box[3] + 3 - clip[1]) * k)
    for i in range(5):
        d.rectangle((x0 - i, y0 - i, x1 + i, y1 + i), outline=colour)
    buf = BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()
