"""THE LEDGER OF PRINTED WIDTHS: every width a plan prints at a door, however it is spelled, and what became of it.

    marks(words, metric)                          the widths a sheet prints: 30", 2'-6", 72", (2)36", PR 3'-0", 762 mm ...
    ledger(found, words, drawings, ppi, ...)      for each drawn opening: the width that is its own, and the ones near it that
                                                  are not taken, each with its reason

A width printed within reach of a door is that door's, or another door's, or it is kept with the reason it was not used. It is
never dropped. Two things are no door's width and stay out: a length whose own dimension line is PROVEN to be drawn, to that
length, somewhere else than across a doorway (a tick, an arrow or an extension line at both of its ends, and never the ink of the
door itself), and a figure whose words say it is a height, a depth or a diameter. Pure: no database, no network."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_schedule_any as psa

#: what can be a door's or a pair's width, and what one leaf can be (inches)
WIDTH_IN = (12.0, 144.0)
#: the height in a W x H of a door; two other figures are a room's size
DOOR_HIGH_IN = (72.0, 120.0)
ONE_LEAF_IN = 62.0
#: over this a length printed near a single leaf is not taken for the leaf's: no swing door is that wide
WIDEST_LEAF_IN = 48.0
#: a width that is drawn so is a door's within this many leaf lengths of it (lib.plan_door_leaves); one that is not, within one
REACH, REACH_OFF = 1.6, 1.0
#: a figure with no inch mark says nothing farther than this many leaf lengths from the door
REACH_BARE = 0.8
#: a figure with no inch mark that no leaf is drawn at is named only where it can be a door's width: even inches, and
LEAF_IN = (20.0, 48.0)
#: the dimension of a doorway ends this near the doorway's own two ends (inches): a frame stands between; and the opening left in
#: the wall for a frame, or the way that is clear, differs from its leaf by this much at most
JAMB_IN, ROUGH_IN = 4.5, 7.0
#: a door width printed in millimetres with no unit
BARE_MM = (500, 2500)
#: an unclaimed door tag this near a printed width (inches) may be the width's own door
TAG_IN = 60.0

Word = Tuple[str, float, float, float, float, str]


def flat(text: Any) -> str:
    s = str(text or "").replace("''", '"').replace("\u201d", '"').replace("\u201c", '"').replace("\u2033", '"')
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("\u2032", "'")).strip().upper()


# ── the words of a sheet as lines of print, whichever way they run ─────────

def _along(w: Word) -> Tuple[float, float, float, float]:
    """(start, end, middle across, letter height) of a word in the direction it is read."""
    if w[5] == "btt":
        return -w[4], -w[2], (w[1] + w[3]) / 2, w[3] - w[1]
    if w[5] == "ttb":
        return w[2], w[4], (w[1] + w[3]) / 2, w[3] - w[1]
    return w[1], w[3], (w[2] + w[4]) / 2, w[4] - w[2]


def _lines(words: Sequence[Word], gap: float = 1.2) -> List[List[Word]]:
    by_dir: Dict[Any, List[Tuple[Tuple[float, float, float, float], Word]]] = defaultdict(list)
    for w in words:
        if str(w[0]).strip():
            by_dir[w[5]].append((_along(w), w))
    out: List[List[Word]] = []
    for got in by_dir.values():
        got.sort(key=lambda t: (t[0][2], t[0][0]))
        rows: List[List[Tuple[Tuple[float, float, float, float], Word]]] = []
        for t in got:
            for r in reversed(rows[-6:]):
                if abs(r[0][0][2] - t[0][2]) <= 0.45 * max(t[0][3], 1e-6):
                    r.append(t)
                    break
            else:
                rows.append([t])
        for r in rows:
            r.sort(key=lambda t: t[0][0])
            cur = [r[0]]
            for t in r[1:]:
                if t[0][0] - cur[-1][0][1] <= gap * max(t[0][3], 1e-6):
                    cur.append(t)
                else:
                    out.append([x[1] for x in cur])
                    cur = [t]
            out.append([x[1] for x in cur])
    return out


# ── the spellings ──────────────────────────────────────────────────────────

_FRACTION = r"(?:[\s-]+\d{1,2}/\d{1,2})?"
#: feet alone (3') only where no other figure hangs on them: 1'-77 is a text that is not read, not one foot
_FEET = rf"\d{{1,2}}\s*'(?:\s*-?\s*(?:1[01]|\d)(?!\d){_FRACTION}\s*(?:\"|(?![\d/]))|(?!\s*-\s*\d|\d))"
_INCH = rf"\d{{1,3}}{_FRACTION}\s*(?:\"|IN\.|INCHES\b|INCH\b|IN(?=\s*$))"
_METRIC = r"\d{3,4}\s*MM\b"
_LONG = rf"(?:{_FEET}|{_INCH}|{_METRIC})"
_DASH = r"[1-9]-(?:1[01]|\d)"
_TWO = r"(?:\(\s*2\s*\)\s*-?\s*|2\s*[@X\u00d7]\s*(?=\d)|2\s*/\s*(?=\d{1,2}\s*')|2-(?=\d{1,2}\s*['\"]|\d{4}\b))"
_PAIR = r"(?:\(?\b(?:PAIR|PR)\b\.?\)?\s*(?:OF\s+)?)"
_MARK = re.compile(rf"(?<![\d'\"/.])(?:(?P<two>{_TWO})|(?P<pair>{_PAIR}))?(?P<a>{_LONG})(?:\s*[X\u00d7]\s*(?P<b>{_LONG}))?"
                   rf"(?:\s*(?P<after>\(?\b(?:PAIR|PR|DBL|DOUBLE)\b\.?\)?|\bEA\b\.?|\bEACH\b))?")
#: the same with no unit: 30, 2-6, 30x96, 2-6 x 8-0, 3068, 762
_BARE = re.compile(rf"^(?P<two>{_TWO})?(?:(?P<a>\d{{2}}|{_DASH})(?:\s*[X\u00d7]\s*(?P<b>\d{{2}}|{_DASH}))?|(?P<code>[1-9](?:1[01]|\d)[6-9](?:1[01]|\d))|(?P<mm>\d{{3,4}}))$")
#: words that say the figure is no width at all, before it and after it
_NOT_BEFORE = re.compile(r"(?:\b(?:CLG|CEILING|HT|HGT|HEIGHT|AFF|EL|ELEV|RAD|RADIUS|DIA|DEPTH|SILL|HEAD|STAIR|RISERS?|TREADS?)\b[.:]?\s*|[+\u00d8]\s*|\bR\s*=?\s*)$")
#: "= 30\"" and "@ 30\"" say a width only after a word for one, or after a door's mark: never a bar's spacing, #4 @ 12"
_SIGN_BEFORE = re.compile(r"(\S*?)\s*[=@]\s*$")
_WIDTH_WORD = re.compile(r"\(?(?:W|WD|WIDTH|WIDE|DOORS?|DR|[A-Z]{1,3}-?\d{1,3}[A-Z]?)[).:]?")
#: one letter after a figure is its side (8'-0" H, 24" D.) only where it is no initial of a door's own words (H.M., R.H., D.A.) and
#: no door's mark (D-3)
_ALONE = r"\.?(?=$|[\s,;)])(?!\s*[&/.-]?\s*(?:[A-Z]\b|\d))"
_NOT_AFTER = re.compile(rf"^\s*(?:A\.?F\.?F|HIGH\b|H{_ALONE}|HT\b|HGT\b|TALL\b|CLG\b|CEILING\b|DIA|\u00d8|RAD|R{_ALONE}|DEEP\b|DP\b|D{_ALONE}|O\.?C\b|LONG\b|THICK|WALL\b|RISER|TREAD|SILL\b|STUD)")
#: 1'-6" + 4'-6": two leaves of two widths, one figure for each
_UNEVEN = re.compile(rf"^\s*\+\s*({_LONG})")
_CLEAR_BEFORE = re.compile(r"\b(?:MIN|MAX|CLR|CLEAR|CL)\b[.:]?\s*$")
_CLEAR_AFTER = re.compile(r"^\s*(?:MIN|MAX|CLR|CLEAR)\b")


def value_of(text: str) -> Optional[float]:
    """The inches of one printed length: 30", 2'-6", 762 MM, 2-6, 30."""
    s = text.strip()
    m = re.fullmatch(r"(\d{3,4})\s*MM", s)
    if m:
        return float(m.group(1)) / 25.4
    m = re.fullmatch(r"([1-9])-(1[01]|\d)", s)
    if m:
        return int(m.group(1)) * 12.0 + int(m.group(2))
    if re.fullmatch(r"\d{2}", s):
        return float(s)
    s = re.sub(r"\s*(?:INCHES|INCH|IN\.?)$", '"', s)
    return psa.inches(re.sub(r"(?<=\d)-(?=\d+/\d+)", " ", s))


def _box(ws: Sequence[Word]) -> List[float]:
    return [min(w[1] for w in ws), min(w[2] for w in ws), max(w[3] for w in ws), max(w[4] for w in ws)]


def _wide_first(a: float, b: Optional[float]) -> Optional[float]:
    """The width of a W x H, or of an H x W; None when neither can be a door's height (a room's size)."""
    if b is None:
        return a
    if DOOR_HIGH_IN[0] <= b <= DOOR_HIGH_IN[1]:
        return a
    return b if DOOR_HIGH_IN[0] <= a <= DOOR_HIGH_IN[1] else None


def marks(words: Sequence[Word], metric: bool = False) -> List[Dict[str, Any]]:
    """[{"text" as printed, "v" inches, "said" ("each": one leaf of two, "pair": a pair, None), "box", "at", "h", "way", "bare",
    "form", "clear" (True: MIN 30"; "uneven": 1'-6" + 4'-6")}] of every width the sheet prints. "bare": it has no unit ("form": "code"
    3068, "dash" 3-0, "mm" 915, "in" 36), so it is only taken where it is drawn so."""
    out: List[Dict[str, Any]] = []
    for ws in _lines(words):
        texts = [flat(w[0]) for w in ws]
        line = " ".join(texts)
        if not re.search(r"\d", line):
            continue
        starts, n = [], 0
        for t in texts:
            starts.append(n)
            n += len(t) + 1

        def of(a: int, b: int) -> List[Word]:
            return [w for w, s, t in zip(ws, starts, texts) if s < b and s + len(t) > a] or list(ws)

        def add(text: str, v: Optional[float], said: Optional[str], own: Sequence[Word], bare: bool, clear: Any, form: Optional[str] = None) -> None:
            if v is None or not WIDTH_IN[0] - 0.01 <= v <= WIDTH_IN[1]:
                return
            b = _box(own)
            out.append({"text": text, "v": v, "said": said, "box": b, "at": ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2), "h": _along(own[0])[3],
                        "way": "up" if own[0][5] in ("btt", "ttb") else "level", "bare": bare, "clear": clear, "form": form, "word": own[0]})
        for m in _MARK.finditer(line):
            before, after = line[:m.start()], line[m.end():]
            sign = _SIGN_BEFORE.search(before)
            if _NOT_BEFORE.search(before) or _NOT_AFTER.search(after) or sign and not _WIDTH_WORD.fullmatch(sign.group(1)):
                continue
            a, b = value_of(m.group("a")), value_of(m.group("b")) if m.group("b") else None
            v = _wide_first(a, b) if a else None
            told = m.group("after") or ""
            said = "each" if m.group("two") or told.startswith("EA") else "pair" if m.group("pair") or told else None
            clear = bool(_CLEAR_BEFORE.search(before) or _CLEAR_AFTER.search(after))
            text = m.group(0).strip()
            uneven = _UNEVEN.match(after)
            if uneven and v and value_of(uneven.group(1)):
                add(text + uneven.group(0), v + value_of(uneven.group(1)), None, of(m.start("a"), m.end() + uneven.end()), False, "uneven")
                continue
            if clear:
                text = (re.search(r"\S+\s*$", before).group(0) if _CLEAR_BEFORE.search(before) else "") + text \
                    + (_CLEAR_AFTER.match(after).group(0) if _CLEAR_AFTER.search(after) else "")
            add(text, v, said, of(m.start("a"), m.end("a")), False, clear)
            if b and out and out[-1]["text"] == text:
                out[-1]["by"] = True
        parts = [(t, [w]) for t, w in zip(texts, ws)]
        if len(ws) > 1 and re.search(r"\s[X\u00d7]\s", line):
            parts.append((line, list(ws)))
        for i in range(len(ws) - 1):                # PR 3068; (2) 3068
            if re.fullmatch(rf"{_PAIR}|\(\s*2\s*\)", texts[i]) and _BARE.match(texts[i + 1]):
                parts = [p for p in parts if p[1] != [ws[i + 1]]] + [(f"{texts[i]} {texts[i + 1]}", [ws[i], ws[i + 1]])]
        for text, own in parts:
            pair = re.match(rf"{_PAIR}(?=\S)", text)
            m = _BARE.match(text[pair.end():] if pair else text)
            if not m or m.group("mm") and not metric or len(ws) > 1 and own != list(ws) and len(own) == 1 and re.search(r"[X\u00d7'\"/]|\bMM\b", line):
                continue
            if m.group("code"):
                g = re.fullmatch(r"([1-9])(1[01]|\d)([6-9])(1[01]|\d)", m.group("code"))
                v = int(g.group(1)) * 12.0 + int(g.group(2)) if g else None
            elif m.group("mm"):
                v = int(m.group("mm")) / 25.4
            else:
                v = _wide_first(value_of(m.group("a")) or 0.0, value_of(m.group("b")) if m.group("b") else None)
            add(text, v or None, "each" if m.group("two") else "pair" if pair else None, own, True, False,
                "code" if m.group("code") else "mm" if m.group("mm") else "dash" if "-" in (m.group("a") or "") else "in")
    # "PR" or "(2)" on a line of its own over or under the width it belongs to
    for w in words:
        t = flat(w[0])
        kind = "each" if re.fullmatch(r"\(\s*2\s*\)", t) else "pair" if re.fullmatch(r"\(?(?:PAIR|PR)\.?\)?", t) else None
        if not kind:
            continue
        s, e, across, h = _along(w)
        near = []
        for k in out:
            if k["said"] or k["word"][5] != w[5]:
                continue
            s2, e2, across2, h2 = _along(k["word"])
            if 0.45 * h < abs(across - across2) <= 1.8 * max(h, h2) and s <= e2 and e >= s2:
                near.append((abs(across - across2), id(k), k))
        if near:
            k = min(near)[2]
            k["said"], k["text"] = kind, f"{t} {k['text']}"
    return out


# ── a length that measures something else ──────────────────────────────────

def _near_lines(got: Sequence[Dict[str, Any]], drawings: Any, ppi: float) -> Dict[int, List[Tuple[float, float, float, float]]]:
    """{mark: the straight lines drawn round it}, turned so that each mark is read level."""
    from lib import plan_door_leaves as dl
    cell = 40.0
    where: Dict[Tuple[int, int], set] = defaultdict(set)
    span = {}
    for i, k in enumerate(got):
        reach_a, reach_c = k["v"] * ppi + 4 * k["h"], 3.0 * k["h"]
        x, y = k["at"]
        rx, ry = (reach_c, reach_a) if k["way"] == "up" else (reach_a, reach_c)
        span[i] = (x - rx, y - ry, x + rx, y + ry)
        for cx in range(int((x - rx) // cell), int((x + rx) // cell) + 1):
            for cy in range(int((y - ry) // cell), int((y + ry) // cell) + 1):
                where[(cx, cy)].add(i)
    out: Dict[int, List[Tuple[float, float, float, float]]] = defaultdict(list)
    for a, b in dl._segments(drawings or []):
        n = max(1, int(math.dist(a, b) // cell) + 1)
        if n > 400:
            n = 400
        hit: set = set()
        for i in range(n + 1):
            hit |= where.get((int((a[0] + (b[0] - a[0]) * i / n) // cell), int((a[1] + (b[1] - a[1]) * i / n) // cell)), set())
        for i in hit:
            r = span[i]
            if max(a[0], b[0]) < r[0] or min(a[0], b[0]) > r[2] or max(a[1], b[1]) < r[1] or min(a[1], b[1]) > r[3]:
                continue
            out[i].append((a[1], a[0], b[1], b[0]) if got[i]["way"] == "up" else (a[0], a[1], b[0], b[1]))
    return out


def _off_the_doors(lines: Sequence[Tuple[float, float, float, float]], way: str, doors: Sequence[Dict[str, Any]], ppi: float
                   ) -> List[Tuple[float, float, float, float]]:
    """The lines without the doors' own ink: the edges of a leaf, which run beside the width that is printed at it, are no dimension
    line, whatever wall or frame crosses them, and the pieces of its swing are no tick."""
    from lib import plan_door_leaves as dl
    ends = [((y0, x0), (y1, x1)) if way == "up" else ((x0, y0), (x1, y1)) for x0, y0, x1, y1 in lines]
    gone: set = set()
    # a leaf nobody tagged may be no leaf at all, but the dimension line itself
    for lf in (lf for o in doors if o.get("tags") or o.get("width_in") is not None for lf in o.get("leaves") or []):
        gone |= {n for n, e in enumerate(ends) if all(dl._seg_dist(p, lf["a"], lf["b"]) <= dl.THICK_IN[1] * ppi for p in e)}
        for hinge in [lf["hinge"]] if lf.get("hinge") else [lf["a"], lf["b"]]:
            arc = []                                # pieces that stand square to their hinge, a leaf's length from it
            for n, (a, b) in enumerate(ends):
                r0, r1, long = math.dist(a, hinge), math.dist(b, hinge), math.dist(a, b)
                if long and abs(r0 - r1) <= 0.2 * long and abs(r0 - lf["len"]) <= 4 * ppi and long <= 0.5 * lf["len"]:
                    arc.append((r0, math.degrees(math.atan2(a[1] - hinge[1], a[0] - hinge[0])), n))
            mid = sorted(r for r, _t, _n in arc)[len(arc) // 2] if arc else 0.0
            arc = [x for x in arc if abs(x[0] - mid) <= 0.8]
            if len({round(t / 5) for _r, t, _n in arc}) >= 4:       # a swing is many of them, one after another; a tick is one
                gone |= {n for _r, _t, n in arc}
    return [line for n, line in enumerate(lines) if n not in gone]


def _ends(p: float, yy: float, lines: Sequence[Tuple[float, float, float, float]], h: float) -> bool:
    """A dimension line ends here: a tick, an arrow, or an extension line that crosses it. A line that only starts here (a wall's
    corner, a cabinet's) is none."""
    from lib import plan_door_leaves as dl
    for x0, y0, x1, y1 in lines:
        n = math.hypot(x1 - x0, y1 - y0)
        if n < 0.4 or dl._seg_dist((p, yy), (x0, y0), (x1, y1)) > 1.2:
            continue
        turn = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180
        turn = min(turn, 180 - turn)
        if 3 <= turn <= 78 or turn > 78 and min(y0, y1) < yy - 0.35 * h and max(y0, y1) > yy + 0.35 * h:
            return True
    return False


def measured(mark: Dict[str, Any], lines: Sequence[Tuple[float, float, float, float]], ppi: float) -> Optional[Tuple[float, float, float]]:
    """(from, to, across) of the dimension line a length is written on: a line beside the text, as the text runs, with a dimension's
    end (_ends) on either side of the text, as far apart as the length says. None: it is not proven to be written on one."""
    if mark.get("by"):
        return None                                 # 36" x 84" is a size, and no dimension
    x, y = (mark["at"][1], mark["at"][0]) if mark["way"] == "up" else mark["at"]
    want, h = mark["v"] * ppi, mark["h"]
    tol = max(0.6, 0.02 * want)
    level: Dict[float, List[Tuple[float, float]]] = defaultdict(list)
    for x0, y0, x1, y1 in lines:
        if abs(y0 - y1) <= 0.3 and abs(x0 - x1) >= 0.5 * h and abs((y0 + y1) / 2 - y) <= 1.6 * h:
            level[round((y0 + y1) / 2 * 2) / 2].append((min(x0, x1), max(x0, x1)))
    for yy, runs in level.items():
        lo, hi = x - want - h, x + want + h
        runs = [r for r in runs if r[1] >= lo and r[0] <= hi]
        cuts = {round(v, 1) for r in runs for v in r}
        for x0, y0, x1, y1 in lines:
            if abs(y0 - y1) <= 0.3 or min(y0, y1) > yy + 0.8 or max(y0, y1) < yy - 0.8:
                continue
            t = min(1.0, max(0.0, (yy - y0) / (y1 - y0)))
            cuts.add(round(x0 + (x1 - x0) * t, 1))
        cuts_ = sorted(c for c in cuts if lo <= c <= hi)
        for i, p in enumerate(cuts_):
            if p > x:
                break
            for q in cuts_[i + 1:]:
                if q - p > want + tol:
                    break
                if q < x or abs(q - p - want) > tol:
                    continue
                on = sum(max(0.0, min(q, r[1]) - max(p, r[0])) for r in _joined(runs))
                if on >= 0.55 * (q - p) and _ends(p, yy, lines, h) and _ends(q, yy, lines, h):
                    return p, q, yy
    return None


def _joined(runs: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for a, b in sorted(runs):
        if out and a <= out[-1][1] + 0.3:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


# ── whose width it is ──────────────────────────────────────────────────────

def _sized(k: Dict[str, Any], o: Dict[str, Any]) -> Optional[Tuple[int, float, bool]]:
    """(leaves, one leaf's width, the figure was for the whole opening) of a printed width at an opening: told by its words, and
    where they do not say whether it is one leaf or both, by which of the two is nearer what is drawn."""
    v, n, drawn = k["v"], int(o.get("n") or 1), float(o.get("drawn_in") or 0)
    if k["said"] == "each":
        return 2, v, False
    if k["said"] == "pair" or n == 2:
        if v > ONE_LEAF_IN or not drawn:
            whole = v >= 60
        else:
            whole = abs(v / 2 - drawn) < abs(v - drawn)
        return 2, (v / 2 if whole else v), whole
    return 1, v, False


def _drawn_so(k: Dict[str, Any], o: Dict[str, Any]) -> bool:
    from lib import plan_door_leaves as dl
    n, w, _whole = _sized(k, o)
    return n == int(o.get("n") or 1) and w <= ONE_LEAF_IN and bool(o.get("drawn_in")) and dl._agrees(w, o)


def _reach_of(k: Dict[str, Any], o: Dict[str, Any]) -> float:
    """How far the text is from the door, in leaf lengths."""
    from lib import plan_door_leaves as dl
    leaves = o.get("leaves") or []
    if not leaves:
        return math.inf
    return min(dl._seg_dist(k["at"], lf["a"], lf["b"]) for lf in leaves) / max(leaves[0]["len"], 1e-6)


def _own(k: Dict[str, Any], o: Dict[str, Any], fits: bool) -> Dict[str, Any]:
    n, w, whole = _sized(k, o)
    return {"leaves": n, "width_in": w, "whole": whole, "text": k["text"], "said": k["said"], "box": k["box"], "fits": fits, "bare": k["bare"], "form": k["form"], "v": k["v"]}


def _no_tags(got: List[Dict[str, Any]], words: Sequence[Word], wanted: Sequence[str]) -> List[Dict[str, Any]]:
    """Without the figures that are the second word of a door's tag: S over 24, or S 24, is the tag S24, not a 24" width."""
    def plain(t: Any) -> str:
        return re.sub(r"[^A-Z0-9]", "", flat(t))
    names = {plain(m) for m in wanted}
    letters = [(plain(w[0]), (w[1] + w[3]) / 2, (w[2] + w[4]) / 2) for w in words if re.fullmatch(r"[A-Z]{1,3}[-.]?", flat(w[0]))] if names else []
    return [k for k in got if not (k["bare"] and any(t + plain(k["text"]) in names and math.dist((x, y), k["at"]) <= 4 * k["h"] for t, x, y in letters))]


def ledger(found: Sequence[Dict[str, Any]], words: Sequence[Word], drawings: Any, ppi: float, metric: bool = False,
           wanted: Sequence[str] = (), tags: Sequence[Tuple[float, float]] = ()) -> List[Dict[str, Any]]:
    """For each opening of `found` (lib.plan_door_leaves): {"own": the width printed at it or None, "spare": [{"text", "width_in",
    "leaves", "why", "box"}]}. A width is one opening's: first where it is drawn so, nearest first, then the nearest opening that has
    none. "own" may be a width the leaf is not drawn at ("fits" False), and "neighbour" says the opening it may belong to instead
    has no width of its own. `wanted`: the marks of the door schedule; `tags`: where door tags stand that no drawn opening was found for."""
    out = [{"own": None, "spare": []} for _o in found]
    got = _no_tags(marks(words, metric), words, wanted)
    if not found or not got:
        return out
    reach: List[List[Tuple[float, int]]] = []           # for each mark, the openings it may be about
    for k in got:
        here = []
        for i, o in enumerate(found):
            d = _reach_of(k, o)
            if d <= (REACH_BARE if k["bare"] else REACH):
                here.append((d, i))
        reach.append(sorted(here))
    near = [j for j, here in enumerate(reach) if here]
    lines = _near_lines([got[j] for j in near], drawings, ppi)
    other: set = set()                              # the dimension of something else
    dims: Dict[int, set] = {}                       # a dimension that is drawn across a door: the doors it is drawn across
    opening: set = set()                            # the opening left in the wall for a door, wider than the door
    swing = _swings(found, drawings, ppi)
    for at, j in enumerate(near):
        run = measured(got[j], _off_the_doors(lines.get(at) or [], got[j]["way"], [found[i] for _d, i in reach[j]], ppi), ppi)
        if not run:
            continue
        says = {i: _measures(run, got[j], found[i], ppi, swing) for _d, i in reach[j]}
        its = {i for i, what in says.items() if what == "door"}
        if its:
            dims[j] = its
        elif "opening" in says.values():
            opening.add(j)
            reach[j] = [(d, i) for d, i in reach[j] if says[i] == "opening"]
        else:
            other.add(j)
    taken: Dict[int, int] = {}

    def twin(j: int, i: int) -> Optional[int]:
        """The same width once more at the door: one over each leaf."""
        return next((j2 for j2 in near if j2 != j and j2 not in taken and got[j2]["said"] is None and abs(got[j2]["v"] - got[j]["v"]) < 0.01
                     and any(i2 == i for _d, i2 in reach[j2])), None)

    def take(j: int, i: int, fits: bool) -> None:
        taken[j] = i
        out[i]["own"] = dict(_own(got[j], found[i], fits), dim=j in dims)
        if found[i].get("n") == 2 and got[j]["said"] is None and not out[i]["own"]["whole"]:
            j2 = twin(j, i)
            if j2 is not None:
                taken[j2] = i
                out[i]["own"].update(said="each", twin=True)    # one figure at each of two leaves: a pair, or two doors side by side
    # 1. the widths the reader of the leaves took already
    for i, o in enumerate(found):
        if o.get("width_in") is None:
            continue
        mine = sorted((d, j) for j in near if j not in taken and not got[j]["bare"] for d, i2 in reach[j] if i2 == i
                      and _sized(got[j], o)[0] == o.get("n") and abs(_sized(got[j], o)[1] - o["width_in"]) < 0.01)
        if mine:
            take(mine[0][1], i, True)
        else:
            out[i]["own"] = {"leaves": int(o.get("n") or 1), "width_in": float(o["width_in"]), "whole": False, "text": "", "said": None, "box": None,
                             "fits": True, "bare": False, "v": float(o["width_in"])}
    def over_each(j: int, i: int) -> bool:
        """The same figure over both leaves of a pair: the leaves' own mark, before any length printed for the whole of it."""
        return found[i].get("n") == 2 and got[j]["said"] is None and got[j]["v"] <= WIDEST_LEAF_IN and not got[j]["bare"] and twin(j, i) is not None
    # 2. the ones that are drawn so, nearest first; 3. the others, at the nearest door that has none
    listed = [any(t["text"] in wanted for t in o.get("tags") or []) for o in found]
    rows = sorted((-2 if over_each(j, i) else -1 if i in dims.get(j, ()) else 0 if _drawn_so(got[j], found[i]) else 1 if listed[i] else 2, got[j]["bare"], d, j, i)
                  for j in near if j not in other and j not in opening and not got[j]["clear"] for d, i in reach[j])
    for tier, bare, d, j, i in rows:
        off = not _drawn_so(got[j], found[i])
        if j in taken or out[i]["own"] or off and (d > REACH_OFF or bare or _sized(got[j], found[i])[0] == 1 and got[j]["v"] > WIDEST_LEAF_IN):
            continue
        take(j, i, not off)
    for j, i in list(taken.items()):
        own = out[i]["own"]
        if not own["fits"]:
            own["neighbour"] = any(i2 != i and d <= REACH_OFF and out[i2]["own"] is None for d, i2 in reach[j]) \
                or any(math.dist(t, got[j]["at"]) <= TAG_IN * ppi and math.dist(t, got[j]["at"]) < _gap(found[i], got[j]["at"]) for t in tags)
    def could_be(j: int, i: int) -> bool:
        """No single leaf is wider than WIDEST_LEAF_IN: a figure over it that another door has is not said at a single one."""
        return got[j]["v"] <= WIDEST_LEAF_IN or found[i].get("n") == 2 or bool(got[j]["said"])
    # a width taken for a door the schedule does not list, which the count did not read there, is said at the listed door beside it
    for j, i in taken.items():
        here = [(d, i2) for d, i2 in reach[j] if listed[i2] and d <= REACH_OFF and could_be(j, i2)]
        if not listed[i] and found[i].get("width_in") is None and here and i not in dims.get(j, ()):    # its dimension line says whose it is
            n, w, _whole = _sized(got[j], found[min(here)[1]])
            out[min(here)[1]]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "why": "untagged",
                                              "said": got[j]["said"], "box": got[j]["box"], "sure": out[i]["own"]["fits"]})
    # a width the drawing gives to one door and that is printed nearer to another, which has none: it may be that one's
    for j, i in taken.items():
        mine = next((d for d, i2 in reach[j] if i2 == i), math.inf)
        for d, i2 in reach[j]:
            if d < mine - 0.05 and listed[i2] and out[i2]["own"] is None and i not in dims.get(j, ()) and not got[j]["bare"] and could_be(j, i2):
                n, w, _whole = _sized(got[j], found[i2])
                if not any(x["box"] == got[j]["box"] for x in out[i2]["spare"]):
                    out[i2]["spare"].append({"text": got[j]["text"], "width_in": w, "leaves": n, "v": got[j]["v"], "why": "next", "said": got[j]["said"], "box": got[j]["box"]})
                break
    # 4. what is left is named, once, at the nearest door that has a mark of the schedule, else at the nearest
    for j in near:
        here = [(d, i) for d, i in reach[j] if d <= REACH_OFF]
        if j in taken or j in other or not here:
            continue
        k = got[j]
        if k["bare"] and not any(_may_be_a_width(k, found[i]) for _d, i in here):
            continue                                # a bare 15 or 101 is a room's number, not a door's width
        n = [(not listed[i], d, i) for d, i in here]
        i = min(n)[2]
        own, size = out[i]["own"], _sized(k, found[i])
        if own and (abs(own["v"] - k["v"]) < 0.01 or abs(own["leaves"] * own["width_in"] - size[0] * size[1]) < 0.01):
            continue                                # the same width, printed twice, or once for a leaf and once for the pair
        why = ("opening" if j in opening else k["clear"] if k["clear"] == "uneven" else "clear" if k["clear"] else "bare" if k["bare"] else "wide" if not own and size[0] == 1 and k["v"] > WIDEST_LEAF_IN else
               "second" if own else "near")
        out[i]["spare"].append({"text": k["text"], "width_in": size[1], "leaves": size[0], "v": k["v"], "why": why, "said": k["said"], "box": k["box"]})
    return out


def _gap(o: Dict[str, Any], p: Tuple[float, float]) -> float:
    b = o["box"]
    return math.hypot(max(b[0] - p[0], 0, p[0] - b[2]), max(b[1] - p[1], 0, p[1] - b[3]))


def _may_be_a_width(k: Dict[str, Any], o: Dict[str, Any]) -> bool:
    """A figure with no unit that can be the width of this door: 3068 and 3-0 always, 900 on a metric job, 36 at a leaf, 72 at a pair."""
    most = 2 * LEAF_IN[1] if int(o.get("n") or 1) == 2 or k["said"] else LEAF_IN[1]
    if k["form"] == "mm":
        return BARE_MM[0] <= round(k["v"] * 25.4) <= BARE_MM[1]
    return LEAF_IN[0] <= k["v"] <= most and (k["form"] in ("code", "dash") or k["v"] % 2 == 0)


def _swings(found: Sequence[Dict[str, Any]], drawings: Any, ppi: float):
    """swing(opening, axis): the side (+1, -1) of its hinge on which the door closes, along x (0) or y (1), told by the swing that is
    drawn round the hinge; 0 when none is found. The curves are gathered once, when they are first needed."""
    from lib import plan_door_leaves as dl
    held: List[Any] = []

    def side(o: Dict[str, Any], hinge: Tuple[float, float], axis: int) -> int:
        lf = o["leaves"][0]
        if not held:
            held.append(dl._Ink([d for d in drawings or []]))
        total = 0.0
        for x, y, ux, uy in held[0].near(hinge[0], hinge[1], lf["len"] + 4 * ppi):
            vx, vy = x - hinge[0], y - hinge[1]
            r = math.hypot(vx, vy)
            if lf["len"] - 1.2 <= r <= lf["len"] + 4 * ppi and abs(vx * ux + vy * uy) <= 0.3 * r and 3 <= abs(_turn(lf, hinge, (x, y))) <= 100:
                total += (vx, vy)[axis] / r
        return 1 if total > 1.0 else -1 if total < -1.0 else 0
    return side


def _turn(lf: Dict[str, Any], hinge: Tuple[float, float], p: Tuple[float, float]) -> float:
    tip = max((lf["a"], lf["b"]), key=lambda e: math.dist(e, hinge))
    turn = math.degrees(math.atan2(p[1] - hinge[1], p[0] - hinge[0]) - math.atan2(tip[1] - hinge[1], tip[0] - hinge[0]))
    return (turn + 180) % 360 - 180


def _doorways(o: Dict[str, Any], axis: int, swing: Any) -> List[Tuple[float, float]]:
    """Where the door's own doorway may lie along x (0) or y (1): from its hinge as far as the leaf is long, to the side the leaf
    closes to; a leaf that stands square to it closes to the side of its swing, or to either when none is drawn. For a pair, from
    hinge to hinge, and each half of it. A leaf's own length counts too: it may lie in its doorway, or be shown closed."""
    leaves, out = o["leaves"], []
    if len(leaves) == 2:
        ends = o.get("hinges") if o.get("hinges") else [p for lf in leaves for p in (lf["a"], lf["b"])]
        lo, hi = min(p[axis] for p in ends), max(p[axis] for p in ends)
        return [(lo, hi), (lo, (lo + hi) / 2), ((lo + hi) / 2, hi)]
    lf = leaves[0]
    for h, tip in ((lf["a"], lf["b"]), (lf["b"], lf["a"])):
        if lf.get("hinge") and math.dist(lf["hinge"], h) > 0.01:
            continue
        off = tip[axis] - h[axis]
        sides = [1 if off > 0 else -1] if abs(off) > 0.25 * lf["len"] else [swing(o, h, axis)] if swing else [0]
        for s in (1, -1) if sides == [0] else sides:
            out.append(tuple(sorted((h[axis], h[axis] + s * lf["len"]))))
    return out


def _measures(run: Tuple[float, float, float], k: Dict[str, Any], o: Dict[str, Any], ppi: float, swing: Any = None) -> str:
    """What a dimension line is to a door: "door", it is drawn across the door's own doorway and is as long as the door is wide (or it
    stands across the leaf itself); "opening", it is drawn across the doorway and is wider or narrower than the leaf, the hole left for
    a frame or the way that is clear; or ""."""
    axis = 1 if k["way"] == "up" else 0
    p, q, jamb = run[0], run[1], JAMB_IN * ppi
    ways = _doorways(o, axis, swing)
    if _drawn_so(k, o):
        if any(abs(p - lo) <= jamb and abs(q - hi) <= jamb for lo, hi in ways):
            return "door"
        b = o["box"]
        x, y = (run[0] + run[1]) / 2, run[2]
        if axis:
            x, y = y, x
        pad = 0.35 * k["v"] * ppi
        return "door" if b[0] - pad <= x <= b[2] + pad and b[1] - pad <= y <= b[3] + pad else ""
    return "opening" if any(abs(p - lo) <= ROUGH_IN * ppi and abs(q - hi) <= ROUGH_IN * ppi and abs((q - p) - (hi - lo)) <= ROUGH_IN * ppi
                            for lo, hi in ways) else ""
