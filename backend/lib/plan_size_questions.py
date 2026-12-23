"""THE SCHEDULE GIVES A DOOR ONE WIDTH AND THE PLAN PRINTS ANOTHER: WHO DECIDES.

    census(floors, open_page, schedules, families, track=, pages=)   the plan tags' set-health items, with this rule on top
    stamp(health, page_of, open_page)       the content of both sheets, on each item that may be asked
    every / questions / limit               the questions of the picture-question screen
    apply(project_id, items, answers)       what an answer makes the order list, the export and the chat say
    order_lines(ctx, records)               the sizes of a V.I.F. type, on every line of that type
    render(...)                             one picture with both places

THE RULE (the owner's rulings, 2026-12-23). A door is counted once whatever its size.
  A V.I.F. NOTE AT THE TYPE'S WIDTH (V.I.F., VERIFY IN FIELD, FIELD VERIFY, VARIES) says the width goes door by door: a
  door with a width printed at it has that width, every other door of the type has the schedule row's. No question.
  WITHOUT THE NOTE a printed width that is not the scheduled one is a doubt a person settles: one question a type, both
  places in one picture, the schedule's size suggested.

Only PRINTED widths are compared; a leaf's drawn length is used for one thing, a short "check it" note. An answer holds
for the type, the sizes and the content of the two sheets it was shown. Pure: no database, no network."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_any as psa

log = logging.getLogger(__name__)

PREFIX = "sq-"
COLLECTION = "plan_size_answers"
KIND = "size"
#: the set-health items: a doubt (lib.plan_plan_tags writes the same kind), and a V.I.F. type's widths
DOUBT = "schedule_plan_width_disagrees"
BY_DOOR = "door_type_widths"
#: door and window questions a drawing set, of every kind together
MAX_PER_SET = 3
#: two printed widths nearer than this (inches) are one size
SAME_SIZE_IN = 1.0
#: an unmarked door of a V.I.F. type is "clearly" another width when it is drawn this much off it (inches): with the
#: sheet's own doors proving how a leaf is drawn, and without
CLEARLY_IN, CLEARLY_UNPROVEN_IN = 3.0, 6.0

SCHEDULE, PLAN, FRAME, ARCHITECT, NOT_SURE = "schedule", "plan", "frame", "architect", "not_sure"
ON_SITE = "V.I.F.: check the opening on site before ordering"

Word = Tuple[str, float, float, float, float, str]

# ── a note that the width goes door by door ────────────────────────────────

_VIF = (r"V\s*\.?\s*I\s*\.?\s*F\b\.?|VERIF(?:Y|IED)\s+(?:IN|ON|AT)\s+(?:THE\s+)?(?:FIELD|SITE)|"
        r"(?:FIELD|SITE)\s+(?:TO\s+)?(?:BE\s+)?VERIF(?:Y|IED)|(?:TO\s+BE\s+)?FIELD\s+MEASURED?|"
        r"VARIES|VARY|VARIABLE")
_NOTE = re.compile(rf"(?i)(?<![A-Z]){_VIF}(?![A-Z])")
_FILL = re.compile(r"(?i)\b(?:WIDTH|WIDTHS|DOOR|DOORS|SIZE|SIZES|OPENING|TO|BE|AND|GC|G\.C\.|CONTRACTOR|SHALL|ALL)\b")
_X = re.compile(r"(?i)(?<=[\s\"'.)\u201d\u2019A-Z])[x\u00d7](?=[\s\d(V])")
_DIM = re.compile(psa._DIM)


def _flat(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").replace("''", '"').replace("\u201d", '"').replace("\u2019", "'")).strip()


def is_note(text: Any) -> bool:
    """The words are such a note and nothing else (a length may stand with it: 2'-10" V.I.F.)."""
    s = _flat(text)
    if not _NOTE.search(s):
        return False
    rest = _DIM.sub(" ", _FILL.sub(" ", _NOTE.sub(" ", s)))
    return not re.search(r"[A-Za-z0-9]", rest)


def cell_says(cell: Any, header: str = "") -> bool:
    """A SIZE cell says the WIDTH goes door by door. "V.I.F. X 8'-0\"" does; "3'-0\" X V.I.F." is about the height;
    a note after a whole size, set apart from it, is about the size."""
    s = _flat(cell)
    if not _NOTE.search(s):
        return False
    parts = [p for p in _X.split(s) if p.strip()]
    if len(parts) < 2:
        return True                                 # the whole cell: the size varies
    first, second = parts[0], parts[1]
    if re.search(r"(?i)\bh\w*\s*[x\u00d7]\s*w", header or ""):
        first, second = second, first
    if _NOTE.search(first):
        return True
    m = _DIM.match(second.strip())
    apart = second.strip()[m.end():] if m else ""
    return bool(re.match(r"\s*[,(;\u2013\u2014-]", apart) and _NOTE.search(apart))


def words_say(words: Any) -> bool:
    """A remark that names the width: "VERIFY WIDTH IN FIELD", "WIDTH VARIES"."""
    s = _flat(words)
    if re.search(r"(?i)\bVERIFY\s+(?:\w+\s+){0,2}WIDTHS?\s+(?:\w+\s+){0,2}(?:IN|ON|AT)\s+(?:THE\s+)?(?:FIELD|SITE)", s):
        return True
    return bool(re.search(rf"(?i)\bWIDTHS?\s*(?:IS|TO|:|-)?\s*(?:BE\s+)?(?:{_VIF})(?![A-Z])", s)
                or re.search(rf"(?i)(?<![A-Z])(?:V\s*\.?\s*I\s*\.?\s*F\.?|VERIFY(?:\s+IN\s+FIELD)?)\s+WIDTHS?\b", s))


def row_says(row: Dict[str, Any]) -> bool:
    """The schedule's own row says it, at the width."""
    return (cell_says(row.get("size_text")) or bool(_NOTE.search(_flat(row.get("width_said"))))
            or words_say(row.get("words")))


def stated_width(row: Dict[str, Any]) -> Optional[float]:
    """The row's width. A cell that prints a width WITH the note ("2'-10\" V.I.F. X 8'-0\"") states that width."""
    if row.get("width_in"):
        return float(row["width_in"])
    for text in (_X.split(_flat(row.get("size_text")))[0], _flat(row.get("width_said"))):
        if _NOTE.search(text):
            m = _DIM.search(text)
            v = psa.inches(m.group(0)) if m else None
            if v:
                return v
    return None


# ── the schedule sheet: where a type's row is, and what stands over its drawing ───────────────────────────────────

def _mid(b: Sequence[Any]) -> Tuple[float, float]:
    return (b[1] + b[3]) / 2, (b[2] + b[4]) / 2


def _runs(words: Sequence[Word], gap: float = 2.2) -> List[Dict[str, Any]]:
    """The level words of a sheet as runs: words on one line with no gap wider than `gap` letter heights."""
    out: List[Dict[str, Any]] = []
    level = sorted((w for w in words if w[5] == "ltr" and str(w[0]).strip()), key=lambda w: (_mid(w)[1], w[1]))
    lines: List[List[Word]] = []
    for w in level:
        h = max(w[4] - w[2], 1e-6)
        for ln in reversed(lines[-6:]):
            if abs(_mid(ln[0])[1] - _mid(w)[1]) <= 0.45 * h:
                ln.append(w)
                break
        else:
            lines.append([w])
    for ln in lines:
        ln.sort(key=lambda w: w[1])
        cur = [ln[0]]
        for w in ln[1:] + [None]:
            if w is not None and w[1] - cur[-1][3] <= gap * max(w[4] - w[2], 1e-6):
                cur.append(w)
                continue
            out.append({"words": cur, "text": " ".join(str(c[0]) for c in cur), "box": _union([c[1:5] for c in cur])})
            cur = [w]
    return out


def _union(boxes: Sequence[Sequence[float]]) -> List[float]:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def _centre(b: Sequence[float]) -> Tuple[float, float]:
    return (b[0] + b[2]) / 2, (b[1] + b[3]) / 2


def _aligned(items: Sequence[Tuple[str, List[float]]], axis: int, tol: float) -> List[List[Tuple[str, List[float]]]]:
    """The marks standing in one line across (axis 1) or down (axis 0) the sheet."""
    out: List[List[Tuple[str, List[float]]]] = []
    for it in sorted(items, key=lambda t: _centre(t[1])[axis]):
        if out and abs(_centre(out[-1][-1][1])[axis] - _centre(it[1])[axis]) <= tol:
            out[-1].append(it)
        else:
            out.append([it])
    return out


def _span_box(run: Dict[str, Any], a: int, b: int) -> List[float]:
    """The box of the words of a run that hold characters a..b of its text."""
    at, got = 0, []
    for w in run["words"]:
        n = len(str(w[0]))
        if at < b and at + n > a:
            got.append(w[1:5])
        at += n + 1
    return _union(got) if got else list(run["box"])


def _sizes_in(run: Dict[str, Any]) -> List[Tuple[Optional[float], Optional[float], List[float], str]]:
    """(width, height, box, text) of every size, and every lone length, a run prints."""
    text, out = run["text"], []
    pat = re.compile(rf"(?P<w>{psa._DIM})(?:\s*[xX\u00d7]\s*(?P<h>{psa._DIM}))?")
    for m in pat.finditer(text):
        w = psa.inches(_flat(m.group("w")))
        h = psa.inches(_flat(m.group("h"))) if m.group("h") else None
        if w:
            out.append((w, h, _span_box(run, m.start(), m.end()), _flat(m.group("w"))))
    return out


def schedule_places(words: Sequence[Word], rows: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """{mark: {"mark_box", "box" (the printed size), "text" (its width as printed)}} for the rows of one sheet. The marks
    stand in a column (sizes to their right) or across the top (sizes under them); the size taken is the one of the
    row's own width and height nearest the mark, and nearer it than any other mark of the sheet."""
    wanted = {str(r["mark"]) for r in rows}
    marks = [(str(w[0]).strip().upper(), list(w[1:5])) for w in words
             if w[5] == "ltr" and str(w[0]).strip().upper() in wanted]
    if not marks:
        return {}
    tall = sorted(b[3] - b[1] for _m, b in marks)[len(marks) // 2]
    down, across = _aligned(marks, 0, 1.2 * tall), _aligned(marks, 1, 0.6 * tall)

    def best(groups):
        return max((len({m for m, _b in g}) for g in groups), default=0)
    is_down = best(down) >= best(across) and best(down) > 1 or best(across) <= 1
    groups = sorted(down if is_down else across, key=lambda g: -len({m for m, _b in g}))
    sizes = [s for run in _runs(words, gap=1.2) for s in _sizes_in(run)]
    out: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        mark, width = str(r["mark"]), stated_width(r)
        for g in groups:
            here = [b for m, b in g if m == mark]
            if not here:
                continue
            b = here[0]
            x, y = _centre(b)
            others = [_centre(o) for m, o in g if m != mark]
            near = []
            for w, h, box, text in sizes:
                if width is None or abs(w - width) > 0.01 or (h and r.get("height_in") and abs(h - r["height_in"]) > 0.01):
                    continue
                sx, sy = _centre(box)
                if is_down:
                    ok = abs(sy - y) <= 1.6 * tall and box[0] > b[0] and all(abs(sy - oy) >= abs(sy - y) for _ox, oy in others)
                else:
                    ok = sy > y and all(abs(sx - ox) >= abs(sx - x) for ox, _oy in others) \
                         and not any(y + tall < oy < sy and abs(ox - x) < 3 * tall for ox, oy in (_centre(o) for m, o in marks if m != mark))
                if ok:
                    near.append((0 if h else 1, math.dist((x, y), (sx, sy)), box, text))
            if near:
                _w, _d, box, text = min(near)
                out[mark] = {"mark_box": [round(v, 1) for v in b], "box": [round(v, 1) for v in box], "text": text}
                break
            out.setdefault(mark, {"mark_box": [round(v, 1) for v in b], "box": None, "text": None})
    return out


def drawn_notes(words: Sequence[Word], lines: Sequence[Sequence[float]], marks: Sequence[str]) -> Dict[str, List[float]]:
    """{mark: the note's box} for every note printed level where a type's WIDTH is dimensioned, in the column of its mark.
    A height is dimensioned sideways, or beside the drawing; so the note counts only where another type of the same
    line of marks has its own width, or where a dimension line runs on from it."""
    wanted = set(marks)
    found = [(str(w[0]).strip().upper(), list(w[1:5])) for w in words
             if w[5] == "ltr" and str(w[0]).strip().upper() in wanted]
    if not found:
        return {}
    runs = _runs(words, gap=1.0)
    notes = [r for r in runs if is_note(r["text"])]
    if not notes:
        return {}
    tall = sorted(b[3] - b[1] for _m, b in found)[len(found) // 2]
    rows = _aligned(found, 1, 0.8 * tall)
    out: Dict[str, List[float]] = {}
    lone = [(r["box"], v) for r in runs if (v := psa.inches(_flat(r["text"])))]
    for note in notes:
        nx, ny = _centre(note["box"])
        nh = note["box"][3] - note["box"][1]
        line = min(rows, key=lambda g: abs(_centre(g[0][1])[1] - ny))
        xs = sorted((_centre(b)[0], m) for m, b in line)
        if len(xs) == 1:
            half, mine = 25.0 * nh, xs[0]
        else:
            mine = min(xs, key=lambda t: abs(t[0] - nx))
            half = min(b[0] - a[0] for a, b in zip(xs, xs[1:]) if b[0] > a[0]) / 2 if len({x for x, _m in xs}) > 1 else 25.0 * nh
        if abs(mine[0] - nx) > half or len({m for x, m in xs if abs(x - mine[0]) < 1}) > 1:
            continue
        peers = any(abs(_centre(b)[1] - ny) <= 1.6 * nh and abs(_centre(b)[0] - mine[0]) > half
                    and any(abs(_centre(b)[0] - x) <= half for x, m in xs if m != mine[1]) for b, _v in lone)
        if peers or _on_dimension_line(note["box"], lines, mine[0] - half, mine[0] + half):
            out.setdefault(mine[1], [round(v, 1) for v in note["box"]])
    return out


def _on_dimension_line(box: Sequence[float], lines: Sequence[Sequence[float]], lo: float, hi: float) -> bool:
    """A level line runs on from the note's side, or just over or under it: the dimension line it is written on. A line
    from one side of the column to the other is the table's own."""
    h, w = box[3] - box[1], box[2] - box[0]
    for x0, y0, x1, y1 in lines:
        a, b = min(x0, x1), max(x0, x1)
        if abs(y0 - y1) > 0.5 or b - a < 0.4 * w or (a <= lo + 2 and b >= hi - 2) or a < lo - 2 or b > hi + 2:
            continue
        if not box[1] - 1.2 * h <= y0 <= box[3] + 1.2 * h:
            continue
        beside = (0 <= box[0] - b <= 2 * h or 0 <= a - box[2] <= 2 * h) and box[1] - h <= y0 <= box[3] + h
        across = a <= box[0] + 1 and b >= box[2] - 1
        if beside or across:
            return True
    return False


def _level_lines(page: Any) -> List[Tuple[float, float, float, float]]:
    from lib import plan_door_leaves as dl
    return [(a[0], a[1], b[0], b[1]) for a, b in dl._segments(page.drawings) if abs(a[1] - b[1]) <= 0.5]


def read_schedules(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]],
                   open_page: Callable[[Dict[str, Any]], Any]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """{(family, mark): {"vif", "remark", "place"}} for every door row: does a note let its width go door by door, and
    where is its row. A sheet that cannot be opened leaves the row's own words."""
    from lib import plan_tag_symbols as pts
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    by_sheet: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        said = row_says(r)
        note = _NOTE.search(_flat(r.get("words")))
        out[(str(r.get("family")), str(r["mark"]))] = {
            "vif": said, "remark": _flat(note.group(0)) if note and not said else None, "place": None, "row": r}
        by_sheet[str(r.get("sheet") or "")].append(r)
    page_of = {str(p.get("sheet_number") or ""): p for p in reversed(list(pages or []))}
    for sheet, here in by_sheet.items():
        if not sheet or sheet not in page_of:
            continue
        try:
            page = open_page(page_of[sheet])
            words = pts.word_frame(page)[0]
            if not words:
                continue
            places = schedule_places(words, here)
            drawn = (drawn_notes(words, _level_lines(page), [str(r["mark"]) for r in here])
                     if any(is_note(r["text"]) for r in _runs(words, gap=1.0)) else {})
        except Exception as e:                      # one sheet never sinks the pass
            log.exception("sizes on the schedule sheet %s not located: %r", sheet, e)
            continue
        for r in here:
            fact = out[(str(r.get("family")), str(r["mark"]))]
            place = places.get(str(r["mark"]))
            if place:
                fact["place"] = dict(place, sheet=sheet)
            if str(r["mark"]) in drawn:
                fact["vif"] = True
    return out


# ── the plans: what is printed at each door of a type ──────────────────────

_ROOM = re.compile(r"^(?:BATH(?:ROOM)?|BED(?:ROOM)?|MASTER|KITCHEN|LIVING|DINING|FOYER|LOBBY|CORRIDOR|HALL(?:WAY)?|STAIRS?|"
                   r"STORAGE|LAUNDRY|CLOSET|MECH(?:ANICAL)?|ELECTRIC(?:AL)?|BOILER|TRASH|REFUSE|COMPACTOR|OFFICE|GYM|TERRACE|"
                   r"BALCONY|VESTIBULE|PANTRY|W/D|HWH|TOILET|UTILITY|METER|PARKING|GARAGE|ROOF|BULKHEAD|ELEVATOR|LOUNGE|"
                   r"RECREATION|BIKE|BICYCLE|MAIL|PACKAGE|RETAIL|COMMERCIAL|COMMUNITY)$", re.I)
#: a room's name is near a door within this distance of it (inches)
ROOM_REACH_IN = 120.0


def _near_room(box: Sequence[float], words: Sequence[Word], ppi: float) -> str:
    c = _centre(box)
    near = [(math.dist(c, _mid(w)), str(w[0]).strip().upper()) for w in words if _ROOM.match(str(w[0]).strip(" ().,:"))]
    near = [n for n in near if n[0] <= ROOM_REACH_IN * ppi]
    return min(near)[1].strip(" ().,:") if near else ""


def _feet_label(o: Dict[str, Any], words: Sequence[Word], ppi: float) -> Optional[Tuple[float, List[float]]]:
    """A width printed in FEET at a single door no width in inches was read at: the one such length in reach of its
    leaf, and it agrees with what is drawn. Two in reach say nothing."""
    from lib import plan_door_leaves as dl
    if o.get("n") != 1 or o.get("width_in") is not None or not o.get("unprinted") or not o.get("leaves"):
        return None
    leaf, got = o["leaves"][0], []
    for w in words:
        t = _flat(w[0])
        if "'" not in t:
            continue
        v = psa.inches(t)
        if v and dl.LEAF_IN[0] <= v <= dl.LEAF_IN[1] and dl._agrees(v, o) and \
                dl._seg_dist(_mid(w), leaf["a"], leaf["b"]) <= dl.TEXT_REACH * leaf["len"] / 2:
            got.append((v, [w[1], w[2], w[3], w[4]]))
    return got[0] if len(got) == 1 else None


def _label_box(o: Dict[str, Any], width: float, words: Sequence[Word]) -> Optional[List[float]]:
    """The printed width at the door: the nearest text of that figure."""
    c = o["centre"]
    got = [(math.dist(c, _mid(w)), [w[1], w[2], w[3], w[4]]) for w in words
           if (v := psa.inches(re.sub(r"^\(\d\)\s*", "", _flat(w[0])))) and abs(v - width) < 0.01]
    return min(got)[1] if got else None


def _crowd(box: Sequence[float], words: Sequence[Word]) -> int:
    """How many words stand round a place: the fewer, the clearer its picture."""
    half = max(60.0, box[2] - box[0], box[3] - box[1])
    x, y = _centre(box)
    return sum(1 for w in words if abs(_mid(w)[0] - x) <= half and abs(_mid(w)[1] - y) <= 0.6 * half)


def page_facts(page: Any, sheet: str, levels: Sequence[str], rows: Sequence[Dict[str, Any]], declared: Sequence[str],
               tags_of: Callable[[Any], Any]) -> List[Dict[str, Any]]:
    """Every drawn door of the page that a mark of `rows` names: its printed width, and where."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt
    from lib import plan_tag_symbols as pts
    marks = {str(r["mark"]) for r in rows}
    found = getattr(page, "size_doors", None)
    if found is None:                               # a plan with tag layers: its doors were not read by the count
        tags = [t for t in tags_of(page)[0] if t.get("layer_kind") != "window"]
        if not any(t["text"] in marks for t in tags):
            return []
        found = ppt.drawn_doors(page, tags, declared)[0]
    if not found or not any(t["text"] in marks for o in found for t in o.get("tags") or []):
        return []
    words = pts.word_frame(page)[0] or []
    ppi = dl.sheet_scale(words) or 1.0
    proven = [(o["drawn_in"], o["width_in"]) for o in found if o.get("width_in") is not None]
    out = []
    for o in found:
        t = next((t for t in o.get("tags") or [] if t["text"] in marks), None)
        if t is None:
            continue
        width, label = o.get("width_in"), None
        if width is not None:
            label = _label_box(o, width, words)
        elif (feet := _feet_label(o, words, ppi)):
            width, label = feet
        box = [round(v, 1) for v in o["box"]]
        tag = _label_at(t, words)
        drawn = None
        if width is None and o.get("drawn_in"):
            est = ppt._from_drawing(o, proven) if len(proven) >= ppt.PROOF_DOORS else None
            drawn = {"in": float(est if est else o["drawn_in"]), "proven": bool(est)}
        out.append({"mark": t["text"], "sheet": sheet, "levels": list(levels), "leaves": int(o.get("n") or 1),
                    "width_in": width, "box": box, "label": [round(v, 1) for v in label] if label else None, "tag": tag,
                    "near": _near_room(o["box"], words, ppi), "drawn": drawn,
                    "said": None if o.get("unprinted") or width is not None else o.get("why"),
                    "crowd": _crowd(o["box"], words)})
    return out


def _label_at(t: Dict[str, Any], words: Sequence[Word]) -> List[float]:
    at = (t["x"], t["y"])
    got = [(math.dist(at, _mid(w)), w) for w in words if str(w[0]).strip().upper() == t["text"]]
    if got and min(got, key=lambda g: g[0])[0] <= 12:
        w = min(got, key=lambda g: g[0])[1]
        return [round(v, 1) for v in w[1:5]]
    return [round(at[0] - 6, 1), round(at[1] - 6, 1), round(at[0] + 6, 1), round(at[1] + 6, 1)]


# ── words ──────────────────────────────────────────────────────────────────

def feet(inches: float) -> str:
    ft = int(inches // 12)
    rest = inches - 12 * ft
    return f"{ft}'-{rest:g}\""


def _inch(v: float) -> str:
    return f'{v:g}"'


def _sheets(names: Sequence[str]) -> str:
    names = sorted(set(names))
    return ("sheet " if len(names) == 1 else "sheets ") + ", ".join(names)


def _plan_words(leaves: int, width: float) -> str:
    return _inch(width) if leaves == 1 else f"two {_inch(width)} leaves"


def _units(noun: str, n: int) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _doors(n: int) -> str:
    return _units("door", n)


# ── the pass ───────────────────────────────────────────────────────────────

def census(floors: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any], schedules: Sequence[Dict[str, Any]],
           families: Dict[str, Dict[str, Any]], *, track: str = "filed", pages: Sequence[Dict[str, Any]] = ()
           ) -> List[Dict[str, Any]]:
    """lib.plan_plan_tags.census, with every width in doubt settled by the rule above. The plans are opened once: each is
    read here as soon as the count is done with it. A failure here is logged and leaves the count as it came."""
    from lib import plan_plan_tags as ppt
    rows = ppt.door_rows(schedules)
    declared = sorted({str(t) for f in families.values() if f.get("kind") == "door"
                       for t in list(f.get("tags") or []) + list(f.get("numeric") or [])
                       + [u[0] for u in f.get("unproven") or []] + list(f.get("widths") or {})})
    facts: List[Dict[str, Any]] = []
    tagged: Dict[Tuple[str, float], Dict[str, int]] = {}
    read = _read(rows, pages, open_page)
    by_door = any(v["vif"] for v in read.values())
    held: List[Tuple[Any, Dict[str, Any]]] = []
    failed: List[str] = []

    def take() -> None:
        while held:
            page, p = held.pop()
            sheet = str(p.get("sheet_number") or f"p{p.get('page_number')}")
            try:
                from lib.plan_glyph_pass import _own_levels
                levels = [str(x) for x in p.get("typical_levels") or _own_levels(p)]
                facts.extend(page_facts(page, sheet, levels, rows, declared, ppt.page_tags))
                if by_door:
                    for width, got in width_tags(page, declared, ppt.page_tags).items():
                        tagged[(sheet, width)] = got
            except Exception as e:                  # one sheet never sinks the pass
                log.exception("door sizes on %s not read: %r", sheet, e)
                failed.append(sheet)

    def keep(p: Dict[str, Any]) -> Any:
        take()
        page = open_page(p)
        if rows:
            held.append((page, p))
        return page
    out = ppt.census(floors, keep, schedules, families, track=track)
    take()
    if not rows:
        return out
    try:
        return settle(out, facts, read, rows, track, failed, tagged)
    except Exception as e:
        log.exception("door sizes not settled: %r", e)
        return out


def _read(rows: Sequence[Dict[str, Any]], pages: Sequence[Dict[str, Any]], open_page: Callable[[Dict[str, Any]], Any]
          ) -> Dict[Tuple[str, str], Dict[str, Any]]:
    try:
        return read_schedules(rows, pages, open_page)
    except Exception as e:
        log.exception("the schedule rows' sizes not read: %r", e)
        return {}


def width_tags(page: Any, declared: Sequence[str], tags_of: Callable[[Any], Any]) -> Dict[float, Dict[str, int]]:
    """{width: {"singles", "pairs", "odd"}} of the drawn doors a WIDTH tag names: how many are one leaf, how many two facing
    leaves, and how many of the single ones are drawn at another width than their tag."""
    from lib import plan_door_leaves as dl
    from lib import plan_plan_tags as ppt
    found = getattr(page, "size_doors", None)
    if found is None:
        tags = [t for t in tags_of(page)[0] if t.get("layer_kind") != "window"]
        if not any(ppt.width_of(t["text"]) for t in tags):
            return {}
        found = ppt.drawn_doors(page, tags, declared)[0]
    out: Dict[float, Dict[str, int]] = defaultdict(lambda: {"singles": 0, "pairs": 0, "odd": 0})
    for o in found or []:
        width = next((w for t in o.get("tags") or [] if (w := ppt.width_of(t["text"])) is not None), None)
        if width is None:
            continue
        out[float(width)]["pairs" if o.get("n") == 2 else "singles"] += 1
        if o.get("n") == 1 and not dl._agrees(float(width), o):
            out[float(width)]["odd"] += 1
    return dict(out)


def settle(items: Sequence[Dict[str, Any]], facts: Sequence[Dict[str, Any]], read: Dict[Tuple[str, str], Dict[str, Any]],
           rows: Sequence[Dict[str, Any]], track: str, failed: Sequence[str] = (),
           tagged: Optional[Dict[Tuple[str, float], Dict[str, int]]] = None) -> List[Dict[str, Any]]:
    """The count's items with the rule applied: a V.I.F. type's widths by door, one doubt for each other type."""
    out = [dict(it) for it in items]
    vif = {k: v for k, v in read.items() if v["vif"]}
    tied = tie_widths(out, rows, {k[1] for k in vif}, tagged or {})
    by_mark: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for f in facts:
        by_mark[f["mark"]].append(f)
    once: set = set()
    for (family, mark), fact in sorted(read.items()):
        if mark in once:
            continue
        doors, stated = by_mark.get(mark, []), stated_width(fact["row"])
        other = [d for d in doors if d["width_in"] is not None
                 and (stated is None or abs(d["leaves"] * d["width_in"] - stated) > 0.01)]
        mine = [it for it in out if it.get("kind") == DOUBT and it.get("family") == family and it.get("subject") == mark]
        if fact["vif"]:
            once.add(mark)
            out = [it for it in out if it not in mine]
            out.append(_by_door(family, mark, fact, stated, doors, other, tied.get(mark) or [], track))
        elif other and stated:
            once.add(mark)
            if not (mine and any(str(s) in str(mine[0].get("detail")) for s in failed)):
                out = [it for it in out if it not in mine]
                out.append(_doubt(family, mark, fact, stated, other, track, sum(
                    len(d["levels"]) or 1 for d in doors if d["width_in"] is not None and d not in other)))
    return out


#: a single leaf narrower than this (inches) is a cupboard's, and the type of no room door
ROOM_DOOR_IN = 24.0


def tie_widths(items: List[Dict[str, Any]], rows: Sequence[Dict[str, Any]], vif: set,
               tagged: Dict[Tuple[str, float], Dict[str, int]]) -> Dict[str, List[Dict[str, Any]]]:
    """A TAG THAT HOLDS A WIDTH on a set whose types are not tagged by mark. A single door of a width no other single
    door's row can have is the one single-door type whose width goes door by door: every door of the tag must be DRAWN as one
    leaf, none cupboard-narrow, and none at a closet the schedule itself calls a double door. A pair is the double door's row (settled by the count). Two types that
    could be it, or a door not proven single: no type is said - and no disagreement either, for a type with a V.I.F. note
    has no width to disagree with. {mark: its width items}; the items say so."""
    from lib import plan_plan_tags as ppt
    doubles = {str(r["mark"]) for r in ppt._double_rows(rows)} | {str(r["mark"]) for r in rows if r.get("pair")}
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    if not vif:
        return out
    for it in items:
        if it.get("class") != "width" or not it.get("counted") or it.get("kind_of") != "door":
            continue
        width, pair = float(it.get("width_in") or 0), str(it.get("subject") or "").startswith("pair of")
        mark = str(it["mark"]) if it.get("mark") else None
        drawn = tagged.get((str(it.get("sheet")), width)) or {}
        single = (not pair and drawn.get("singles") == int(it.get("count") or 0)
                  and (not drawn.get("pairs") or str(it.get("subject")).endswith("doors")))
        if mark is None and single and width >= ROOM_DOOR_IN and "closets double doors" not in str(it.get("detail")):
            could = {str(r["mark"]) for r in rows if str(r["mark"]) not in doubles
                     and (str(r["mark"]) in vif or not stated_width(r) or abs(stated_width(r) - width) <= 0.01)}
            mark = could.pop() if len(could) == 1 else None
        if mark is None or mark not in vif:
            said, at, _rest = str(it.get("detail")).partition(". Schedule and plan disagree: this sheet tags")
            if at:
                free = sorted(vif)
                it["detail"] = (f"{said}. The width of type{'' if len(free) == 1 else 's'} {' and '.join(free)} goes door by door "
                                f"in the door schedule. {ON_SITE}")
            continue
        row = next(r for r in rows if str(r["mark"]) == mark)
        it["mark"], it["type_mark"] = mark, mark
        it["detail"] = (f"type {mark} in {ppt._on(row.get('sheet'))}, the one {'double' if pair else 'single'}-door type whose "
                        f"width goes door by door. {ON_SITE}"
                        + (f". {_doors(drawn['odd'])} of these {'is' if drawn['odd'] == 1 else 'are'} drawn at another width than "
                           f"the tag" if drawn.get("odd") else ""))
        out[mark].append({"width_in": width, "leaves": 2 if pair else 1, "count": int(it.get("count") or 0),
                          "sheet": str(it.get("sheet") or ""), "levels": list(it.get("levels") or [])})
    return out


def _by_width(doors: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    got: Dict[Tuple[int, float], Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for d in doors:
        got[(d["leaves"], float(d["width_in"]))][d["sheet"]] += int(d.get("count") or 1) * max(1, len(d.get("levels") or []))
    return [{"width_in": w, "leaves": n, "count": sum(s.values()), "sheets": dict(sorted(s.items()))}
            for (n, w), s in sorted(got.items())]


def _by_door(family: str, mark: str, fact: Dict[str, Any], stated: Optional[float], doors: Sequence[Dict[str, Any]],
             other: Sequence[Dict[str, Any]], tied: Sequence[Dict[str, Any]], track: str) -> Dict[str, Any]:
    from lib import plan_plan_tags as ppt
    sheet = fact["row"].get("sheet")
    widths = _by_width(list(other) + list(tied))
    look = []
    for d in doors:
        if d["width_in"] is not None or not stated or d["leaves"] != 1:
            continue
        if d.get("said"):
            look.append(dict(d, words=str(d["said"])))
        elif d.get("drawn") and abs(d["drawn"]["in"] - stated) >= (CLEARLY_IN if d["drawn"]["proven"] else CLEARLY_UNPROVEN_IN):
            look.append(dict(d, words=f'drawn about {round(d["drawn"]["in"])}" wide'))
    said = "; ".join(f"{_plan_words(w['leaves'], w['width_in'])} at {_doors(w['count'])} ({_sheets(list(w['sheets']))})"
                     for w in widths)
    rest = f"every other door of the type is {feet(stated)}, as scheduled" if stated else \
        "the size of every other door of the type is not given"
    detail = (f"Type {mark} goes door by door ({ppt._on(sheet)} says its width varies or is to be verified in the field): "
              + (f"the plans print {said}; {rest}" if said else rest) + f". {ON_SITE}")
    if look:
        detail += ". " + _look_words(look, stated)
    return {"kind": BY_DOOR, "sheet": sheet, "subject": mark, "family": family, "track": track, "scheduled_in": stated,
            "by_width": widths, "all_tied": bool(tied) and not doors,
            "look": [{"sheet": d["sheet"], "box": d["box"], "near": d["near"], "words": d["words"]} for d in look],
            "detail": detail}


def _look_words(look: Sequence[Dict[str, Any]], stated: Optional[float]) -> str:
    said = ", ".join(f"one on sheet {d['sheet']}{' near ' + d['near'] if d['near'] else ''} ({d['words']})" for d in look[:4])
    more = f" and {len(look) - 4} more" if len(look) > 4 else ""
    return f"Look at {said}{more}: listed as {feet(stated)}" if stated else ""


def _asked(widths: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The widths to settle: the single doors' where the type has any; a pair beside them is named in the line, not asked."""
    return [w for w in widths if w["leaves"] == 1] or list(widths)


def _doubt(family: str, mark: str, fact: Dict[str, Any], stated: float, other: Sequence[Dict[str, Any]],
           track: str, agree: int = 0) -> Dict[str, Any]:
    from lib import plan_plan_tags as ppt
    sheet = fact["row"].get("sheet")
    widths = sorted(_by_width(other), key=lambda w: -w["count"])
    plan = " and ".join(f"{_plan_words(w['leaves'], w['width_in'])} on {_sheets(list(w['sheets']))}" for w in widths)
    both = " or ".join([feet(stated)] + [_plan_words(w["leaves"], w["width_in"]) for w in _asked(widths)])
    # the clearest place of the most common width: its width found, one leaf, the fewest words round it
    order = sorted(other, key=lambda d: (d["leaves"] != _asked(widths)[0]["leaves"], d["width_in"] != _asked(widths)[0]["width_in"], d["label"] is None, d["crowd"], d["sheet"], d["box"]))
    place = fact.get("place")
    return {"kind": DOUBT, "sheet": sheet, "subject": mark, "family": family, "track": track, "kind_of": "door",
            "scheduled_in": stated, "by_width": widths, "remark": fact.get("remark"),
            "agree": agree, "schedule_place": place,
            "doubt_places": [{k: d[k] for k in ("sheet", "box", "label", "tag", "width_in", "leaves", "near", "levels")} for d in order],
            "detail": f"Schedule and plan disagree: {ppt._on(sheet)} gives {mark} as {feet(stated)} wide, the plans print "
                      f"{plan} at the door. Counted once. Size to settle: {both}"}


# ── the content of both sheets ─────────────────────────────────────────────

def page_content(page: Any) -> str:
    """What a sheet shows: its words and its ink, by place. The same sheet in a new file is the same content."""
    words = sorted(f"{w[0]}@{round(w[1])},{round(w[2])},{w[5]}" for w in page.directed_word_boxes)
    ink = sorted(",".join(str(round(v)) for v in d["rect"]) for d in page.drawings if d.get("rect"))
    return hashlib.sha1(("|".join(words) + "#" + "|".join(ink)).encode("utf-8", "replace")).hexdigest()[:20]


def stamp(health: Sequence[Dict[str, Any]], page_of: Dict[Tuple[str, str], Dict[str, Any]],
          open_page: Callable[[Dict[str, Any]], Any]) -> List[Dict[str, Any]]:
    """The items that may be asked, with `content`: {sheet: its content} of the two sheets shown. A sheet that cannot be
    opened leaves the item without it, and it is then named in the list and not asked."""
    out, done = [], {}
    for it in health:
        ask = _ask_of(it)
        if ask:
            got: Dict[str, str] = {}
            for sheet in {ask["schedule_place"]["sheet"], ask["places"][0]["sheet"]}:
                key = (str(it.get("track") or "filed"), str(sheet))
                try:
                    if key not in done:
                        done[key] = page_content(open_page(page_of[key]))
                    got[str(sheet)] = done[key]
                except Exception as e:
                    log.warning("the content of sheet %s was not read: %r", sheet, e)
            it = dict(it, content=got)
        out.append(it)
    return out


# ── the questions ──────────────────────────────────────────────────────────

_LABEL_KIND = "drawings_disagree_size"              # lib.plan_disagree.KIND_SIZE: a W x H label beside a tag
_WXH = re.compile(r'^\s*(\d+)"\s*[xX\u00d7]\s*(\d+)"')


def _ask_of(it: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """An item as something to ask: both places known, one leaf's width not simply the row's for the pair, and the two
    printed widths more than a rounding apart. None: it stays a named line."""
    if it.get("kind") == DOUBT:
        if not it.get("schedule_place") or not it.get("doubt_places"):
            return None
        stated = float(it["scheduled_in"])
        widths = _asked(it["by_width"])
        if any(w["leaves"] > 1 and abs(w["width_in"] - stated) < SAME_SIZE_IN for w in widths):
            return None                             # the row may give one leaf of the pair
        plan = [w for w in widths if abs(w["leaves"] * w["width_in"] - stated) >= SAME_SIZE_IN]
        if not plan or not it["doubt_places"][0].get("label"):
            return None
        sizes = {(w["leaves"], w["width_in"]) for w in plan}
        return {"stated": stated, "plan": plan, "agree": int(it.get("agree") or 0),
                "places": [p for p in it["doubt_places"] if (p["leaves"], p["width_in"]) in sizes], "schedule_place": it["schedule_place"],
                "mark": str(it["subject"]), "family": str(it.get("family") or ""), "kind_of": "door", "remark": it.get("remark")}
    if it.get("kind") == _LABEL_KIND and it.get("basis") == "schedule":
        a, b = _WXH.match(str(it.get("agreed") or "")), _WXH.match(str(it.get("printed") or ""))
        places = it.get("places") or []
        plan = [p for p in places if p.get("role") == "flagged"]
        sched = [p for p in places if p.get("role") == "reference"]
        if not (a and b and plan and sched) or abs(float(a.group(1)) - float(b.group(1))) < SAME_SIZE_IN:
            return None
        w = float(b.group(1))
        doors = [{"sheet": p["sheet"], "box": p["box"], "label": p["box"], "tag": None, "width_in": w, "leaves": 1,
                  "near": "", "levels": []} for p in plan]
        return {"stated": float(a.group(1)), "places": doors, "mark": str(it.get("tag") or ""), "family": str(it.get("family") or ""),
                "plan": _by_width(doors), "remark": None, "agree": 0,
                "schedule_place": {"sheet": sched[0]["sheet"], "box": sched[0]["box"], "mark_box": None, "text": None},
                "kind_of": "window" if re.search(r"(?i)\bwindow\b", str(it.get("detail") or "")) else "door"}
    return None


def items_of(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [r for r in records if r.get("kind") in (DOUBT, _LABEL_KIND)]


def _key(project_id: Any, track: str, ask: Dict[str, Any]) -> str:
    sizes = ",".join(f"{w['leaves']}x{w['width_in']:g}" for w in sorted(ask["plan"], key=lambda w: (w["leaves"], w["width_in"])))
    return PREFIX + hashlib.sha1(f"{project_id}|{track}|{ask['family']}|{ask['mark']}|{ask['stated']:g}|{sizes}".encode()).hexdigest()[:20]


def _shown(it: Dict[str, Any], ask: Dict[str, Any]) -> str:
    content = it.get("content") or {}
    sheets = (str(ask["schedule_place"]["sheet"]), str(ask["places"][0]["sheet"]))
    return hashlib.sha1("|".join(content.get(s, "") for s in sheets).encode()).hexdigest()[:20]


def _known(it: Dict[str, Any], ask: Dict[str, Any]) -> bool:
    content = it.get("content") or {}
    return all(content.get(str(s)) for s in (ask["schedule_place"]["sheet"], ask["places"][0]["sheet"]))


def stamp_of(answers: Optional[Dict[str, Dict[str, Any]]], gid: str) -> str:
    prev = (answers or {}).get(gid) or {}
    return f"{prev.get('choice')}|{prev.get('answered_at')}"


def _choices(ask: Dict[str, Any]) -> List[Dict[str, Any]]:
    plan = ask["plan"]
    out = [{"value": SCHEDULE, "text": feet(ask["stated"]), "small": "the schedule's size", "suggested": True}]
    for i, w in enumerate(plan[:3]):
        text = _plan_words(w["leaves"], w["width_in"])
        out.append({"value": f"{PLAN}{i or ''}", "text": text, "small": "the plan's size", "suggested": False})
    out.append({"value": FRAME, "text": "The bigger one includes the frame", "small": "", "suggested": False})
    out.append({"value": ARCHITECT, "text": "Ask the architect", "small": "", "suggested": False})
    out.append({"value": NOT_SURE, "text": "Not sure", "small": "", "suggested": False})
    return out


def every(project_id: Any, items: Sequence[Dict[str, Any]], answers: Optional[Dict[str, Dict[str, Any]]] = None
          ) -> List[Dict[str, Any]]:
    """One question for each type in doubt, answered or not, most doors first."""
    out: List[Dict[str, Any]] = []
    for it in items:
        ask = _ask_of(it)
        if ask is None or not _known(it, ask):
            continue
        track = str(it.get("track") or "filed")
        gid, shown = _key(project_id, track, ask), _shown(it, ask)
        if any(q["group_id"] == gid for q in out):
            continue
        prev = (answers or {}).get(gid) or {}
        current = prev.get("shown") == shown
        noun, mark, plan = ask["kind_of"], ask["mark"], ask["plan"]
        first, sched = ask["places"][0], ask["schedule_place"]
        count = sum(w["count"] for w in plan)
        prints = " and ".join(_plan_words(w["leaves"], w["width_in"]) for w in plan)
        others = ask["places"][1:]
        at: Dict[Tuple[str, str], List[str]] = defaultdict(list)
        for p in others:
            at[(str(p["sheet"]), _plan_words(p["leaves"], p["width_in"]))].append(p.get("near") or "")
        both = [(ask["stated"], feet(ask["stated"]))] + [(w["leaves"] * w["width_in"], _plan_words(w["leaves"], w["width_in"])) for w in plan]
        same = ", ".join(f"{text} is {_inch(v) if text == feet(v) else feet(v)}" for v, text in both)
        remark = (f' The schedule also says "{ask["remark"]}" for this type, but not at its width.' if ask.get("remark") else "")
        agree = (f" At {_units('other ' + noun, ask['agree'])} of this type the plan prints {feet(ask['stated'])}, as the schedule: "
                 f"nothing is asked about {'it' if ask['agree'] == 1 else 'them'}." if ask["agree"] else "")
        out.append({
            "kind": KIND, "group_id": gid, "spot_id": gid, "tag": mark, "track": track, "family": ask["family"],
            "sheet": str(first["sheet"]), "floor": _sheets([str(p["sheet"]) for p in ask["places"]]), "callout": "", "hidden": False,
            "question": f"{noun.capitalize()} type {mark}. The {noun} schedule says {feet(ask['stated'])} wide. The floor plan says "
                        f"{prints}. Which size will you order?",
            "where": f"{same}. {_units(noun, count)}.",
            "help": f"The drawings give this {noun} two widths. The schedule is the list the {noun}s are ordered from, so its size is "
                    f"suggested. If the bigger figure is the opening with its frame, say so: the {noun} itself is then the "
                    f"smaller one.{agree}{remark}",
            "choices": _choices(ask), "suggested": SCHEDULE,
            "buttons": {"not_sure": "Not sure"}, "verdicts": {c["value"]: c["value"] for c in _choices(ask)},
            "alt": f"Two places. On top the {noun} schedule, sheet {sched['sheet']}, says {feet(ask['stated'])}. Under it the floor plan, "
                   f"sheet {first['sheet']}, says {_plan_words(first['leaves'], first['width_in'])}.",
            "also_line": f"Also at {len(others)} more place{'' if len(others) == 1 else 's'}" if others else "",
            "also_notes": [{"n": i, "sheet": f"Sheet {s}", "quote": f"{len(rooms)} with {w}" + _rooms(rooms)}
                           for i, ((s, w), rooms) in enumerate(sorted(at.items()))],
            "places": [{"sheet": sched["sheet"], "box": sched["box"], "mark_box": sched["mark_box"], "role": "schedule",
                        "text": feet(ask["stated"])},
                       {"sheet": first["sheet"], "box": first["box"], "label": first["label"], "tag": first["tag"], "role": "plan",
                        "text": _plan_words(first["leaves"], first["width_in"])}],
            "count": count, "shown": shown, "evidence": shown, "answer": prev.get("answer") if current else None,
            "picked": prev.get("choice") if current else None, "seen": stamp_of(answers, gid), "building_blocked_by": [],
            "finishes": f"Your answer is the size on the order list for type {mark}."})
    return sorted(out, key=lambda q: (q["track"], -q["count"], q["tag"]))


def _rooms(rooms: Sequence[str]) -> str:
    named = sorted({r for r in rooms if r})
    return f", near {', '.join(named)}" if named else ""


def limit(questions: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """At most MAX_PER_SET door and window questions a drawing set, of every kind given, most doors first. An answered one
    keeps its place, so answering never brings up a new one."""
    asked: Dict[str, int] = defaultdict(int)
    out = []
    for q in sorted(questions, key=lambda q: (str(q["track"]), -int(q["count"]), str(q["tag"]))):
        if asked[str(q["track"])] < MAX_PER_SET:
            asked[str(q["track"])] += 1
            out.append(q)
    return out


def answer_doc(q: Dict[str, Any], choice: str) -> Optional[Dict[str, Any]]:
    """What an answer stores of the question, or None when it is not one of its buttons."""
    c = next((c for c in q["choices"] if c["value"] == choice), None)
    if c is None:
        return None
    return {"choice": choice, "answer": NOT_SURE if choice == NOT_SURE else "yes", "said": c["text"], "type": q["tag"],
            "track": q["track"], "shown": q["shown"], "sizes": [x["text"] for x in q["choices"] if x["value"] == SCHEDULE or x["value"].startswith(PLAN)]}


# ── what an answer does ────────────────────────────────────────────────────

def _who(ans: Dict[str, Any]) -> str:
    return ", ".join(str(ans[k]) for k in ("answered_by_name", "answered_by_role") if ans.get(k)) \
        + (f", {str(ans['answered_at'])[:10]}" if ans.get("answered_at") else "")


def _clean(text: str) -> str:
    return text.replace(";", ",")                   # a check is split at its semicolons


def _said(ask: Dict[str, Any], ans: Dict[str, Any], sheet_words: str) -> Tuple[str, Optional[float]]:
    """(the line, the width to order)."""
    choice, plan = str(ans.get("choice")), ask["plan"]
    i = next((k for k in range(len(plan)) if choice == f"{PLAN}{k or ''}"), None)
    both = f"The {ask['kind_of']} schedule says {feet(ask['stated'])}, the floor plan says " \
           + " and ".join(_plan_words(w["leaves"], w["width_in"]) for w in plan)
    who = _who(ans)
    # where the plan prints the schedule's own size at some doors, an answer is about the others
    n = sum(w["count"] for w in plan)
    where = (f" at the {_units(ask['kind_of'], n)} where the plan prints another size" if ask["agree"] else "")
    rest = (f". The {_units(ask['kind_of'], ask['agree'])} printed {feet(ask['stated'])} stay{'s' if ask['agree'] == 1 else ''} so"
            if ask["agree"] else "")
    if choice == SCHEDULE:
        return f"Size chosen: {feet(ask['stated'])} wide, the schedule's size, chosen by {who}. {both}", ask["stated"]
    if i is not None:
        w = plan[i]
        total = w["leaves"] * w["width_in"]
        named = _plan_words(w["leaves"], w["width_in"]) + (f" ({feet(total)})" if w["leaves"] == 1 else "")
        return f"Size chosen: {named} wide{where}, the plan's size, chosen by {who}. {both}{rest}", total
    if choice == FRAME:
        all_ = sorted([ask["stated"]] + [w["leaves"] * w["width_in"] for w in plan])
        return (f"Size chosen: order the {ask['kind_of']} {feet(all_[0])} wide, {feet(all_[-1])} is with its frame, said by {who}. "
                f"{both}"), all_[0]
    if choice == ARCHITECT:
        return (f"Ask the architect: which width is {ask['kind_of']} type {ask['mark']}? {both} ({sheet_words}). Size to settle "
                f"until the architect answers, asked by {who}"), None
    return "", None


def apply(project_id: Any, items: Sequence[Dict[str, Any]], answers: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The items with every answered size said: the size chosen with who said so, or the line to send the architect. An
    answer holds only while both sheets show what they showed. A size label in doubt gets its own item once it can be
    asked, so its type's line says it too."""
    out: List[Dict[str, Any]] = []
    family_of = {str(it.get("subject")): str(it.get("family")) for it in items
                 if it.get("kind") in ("schedule_unit_size", "schedule_unit_type") and it.get("family")}
    for it in items:
        out.append(it)
        ask = _ask_of(it)
        if ask is None or not _known(it, ask):
            continue
        ans = answers.get(_key(project_id, str(it.get("track") or "filed"), ask)) or {}
        said, width = ("", None)
        if ans.get("shown") == _shown(it, ask):
            said, width = _said(ask, ans, f"sheet {ask['schedule_place']['sheet']}, {_sheets([str(p['sheet']) for p in ask['places']])}")
        if it.get("kind") == DOUBT:
            if said:
                out[-1] = dict(it, detail=_clean(said), chosen_in=width, person_confirmed=width is not None)
            continue
        family = ask["family"] or family_of.get(ask["mark"])
        if family:
            out.append({"record_type": it.get("record_type"), "project_id": it.get("project_id"), "kind": DOUBT, "sheet": it.get("sheet"),
                        "subject": ask["mark"], "family": family, "track": it.get("track"), "chosen_in": width,
                        "detail": _clean(said) or
                        f"Schedule and plan disagree: the {ask['kind_of']} schedule (sheet {ask['schedule_place']['sheet']}) gives "
                        f"{ask['mark']} as {feet(ask['stated'])} wide, the plans print {_inch(ask['plan'][0]['width_in'])}. Counted once. "
                        f"Size to settle: {feet(ask['stated'])} or {_inch(ask['plan'][0]['width_in'])}"})
    return out


# ── the order list ─────────────────────────────────────────────────────────

def order_lines(ctx: Any, records: Sequence[Dict[str, Any]]) -> None:
    """The widths of a V.I.F. type on every line of it: "Sizes by door: type 3 has 30\" doors 9, 2'-10\" doors 4", from
    the whole-building count where there is one. One sentence for the type, the same on each of its lines."""
    from lib import plan_search as S
    from lib.plan_takeoff_export import BUILDING
    for h in records:
        if h.get("record_type") != "set_health" or h.get("kind") != BY_DOOR:
            continue
        shown, family = S._type_name(str(h.get("subject"))), str(h.get("family"))
        mine = [ln for ln in ctx.out + ctx.refused if ln.item == family and ln.tag == shown]
        if not mine:
            continue
        total = next((int(ln.qty) for ln in ctx.out if ln in mine and ln.scope == BUILDING and ln.qty is not None), None)
        words = _clean(split_words(h, total))
        for lines in (ctx.out, ctx.refused):
            for i, ln in enumerate(lines):
                if ln.item == family and ln.tag == shown:
                    lines[i] = ln._replace(check="; ".join(x for x in (ln.check, words, ON_SITE) if x))


def split_words(h: Dict[str, Any], total: Optional[int]) -> str:
    """"Sizes by door: 30\" doors 9, 2'-10\" doors 4"."""
    parts = [f"{'pair of ' if w['leaves'] == 2 else ''}{_inch(w['width_in'])} doors {w['count']}"
             + (f" ({', '.join(f'{s}: {n}' for s, n in w['sheets'].items())})" if w["sheets"] else "") for w in h["by_width"]]
    k, stated = sum(w["count"] for w in h["by_width"]), h.get("scheduled_in")
    size = f"{feet(stated)} doors" if stated else "size not given"
    if total is not None and total >= k and not h.get("all_tied"):
        if total > k:
            parts.append(f"{size} {total - k}")
    else:
        parts.append(f"every other door {feet(stated)}, as scheduled" if stated else "every other door: size not given")
    said = f"Sizes by door: {', '.join(parts)}"
    look = h.get("look") or []
    return said + (". " + _look_words(look, stated) if look else "")


# ── the picture ────────────────────────────────────────────────────────────

PANEL_W, PANEL_H, BAND_H = 900, 290, 66
_SIZE_COLOUR, _DOOR_COLOUR = (220, 38, 38), (250, 204, 21)


def _panel(page: Any, strong: Sequence[float], light: Sequence[Sequence[float]], least_pt: float) -> Any:
    """A cut of the sheet round the boxes: the printed size in a thick red box, the mark and the door in yellow."""
    from PIL import Image, ImageDraw
    all_ = _union([strong] + [b for b in light if b])
    x, y = _centre(all_)
    w = max(least_pt, 1.25 * (all_[2] - all_[0]) + 24, (1.25 * (all_[3] - all_[1]) + 24) * PANEL_W / PANEL_H)
    w = min(w, page.width, page.height * PANEL_W / PANEL_H)
    h = w * PANEL_H / PANEL_W
    x0, y0 = min(max(0.0, x - w / 2), page.width - w), min(max(0.0, y - h / 2), page.height - h)
    img = page.render((x0, y0, x0 + w, y0 + h), max(72, int(72 * PANEL_W / w))).convert("RGB")
    img = img.resize((PANEL_W, PANEL_H), Image.LANCZOS)
    k, d = PANEL_W / w, ImageDraw.Draw(img)

    def box(b, colour, thick, pad):
        r = [(b[0] - pad - x0) * k, (b[1] - pad - y0) * k, (b[2] + pad - x0) * k, (b[3] + pad - y0) * k]
        d.rounded_rectangle(r, radius=10, outline=colour, width=thick)
    for b in light:
        if b:
            box(b, _DOOR_COLOUR, 6, 3)
    box(strong, _SIZE_COLOUR, 8, 3)
    return img


def render(schedule_page: Any, plan_page: Any, q: Dict[str, Any]) -> bytes:
    """Both places in one picture, one over the other, each under a band that says which it is and what it says."""
    from io import BytesIO
    from PIL import Image, ImageDraw
    from lib.plan_spot_questions import _font
    sched, plan = q["places"]
    noun = "Window" if " window " in f" {q['question'].lower()} " else "Door"
    top = _panel(schedule_page, sched["box"] or sched["mark_box"], [sched["mark_box"]], 210.0)
    size = max(plan["box"][2] - plan["box"][0], plan["box"][3] - plan["box"][1])
    under = _panel(plan_page, plan["label"], [plan["box"], plan["tag"]], max(110.0, 3.0 * size))
    out = Image.new("RGB", (PANEL_W, 2 * (PANEL_H + BAND_H) + 10), (255, 255, 255))
    d = ImageDraw.Draw(out)
    y = 0
    for name, place, img in ((f"{noun} schedule", sched, top), ("Floor plan", plan, under)):
        d.rectangle((0, y, PANEL_W, y + BAND_H), fill=(23, 37, 52))
        d.text((18, y + 10), f"{name} says {place['text']}", fill=(255, 255, 255), font=_font(42))
        label = f"sheet {place['sheet']}"
        small = _font(30)
        d.text((PANEL_W - 18 - d.textlength(label, font=small), y + 19), label, fill=(203, 213, 225), font=small)
        out.paste(img, (0, y + BAND_H))
        y += BAND_H + PANEL_H + 10
    buf = BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()
