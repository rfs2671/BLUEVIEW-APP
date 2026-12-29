"""Floor-to-floor, derived from a section's level marks - and never a ceiling height.

NOT lib.plan_levels. That module (#891) reads which level of the set a
QUESTION means, from the set's sheet titles; this one reads the ELEVATIONS a
section prints. It reuses #891's level reading rather than building a second
one: every mark is named through the same closed vocabulary
(lib.plans.level_suggestion.tokens_in - SECOND FLOOR is FLOOR_2, MEZZANINE is
MEZZANINE), so a question #891 maps to a level ("5th floor" = the mezzanine
on this set) is answered with that level's storey.

Operator's rule (Roy, 2026-10-27): "derive floor-to-floor from A-300's level
marks; answer "ceiling height not shown; floor-to-floor 10'-0" (A-300.00)".
Floor-to-floor must never bind as a ceiling height."

WHAT A LEVEL MARK IS
  The text a section or elevation prints beside each level line:
  `SECOND FLOOR 43.37' +10'-0"` - a name, an elevation in decimal feet, and
  the level's height above the datum in feet-inches. Measured on 588 Boyland
  (AR - 3.28.25.pdf p20, A-300.00 LONGITUDINAL SECTIONS), bottom to top:

      BASE PLANE    33.37'    0'-0"
      SECOND FLOOR  43.37'  +10'-0"
      THIRD FLOOR   53.37'  +20'-0"
      FOURTH FLOOR  63.37'  +30'-0"
      MEZZANINE     73.37'  +40'-0"
      ROOF          83.37'  +50'-0"
      BULKHEAD      93.37'  +60'-0"

  Consecutive marks are 10'-0" apart every time, by both columns, by the
  drawn spacing at the sheet's 3/16" = 1'-0" (135 pt), and by the six 10'-0"
  strings the sheet prints between them. A-301.00 and every plan and
  elevation that prints a mark print the same ones.

THE DERIVATION (`derive`)
  The marks of ONE page, ordered by elevation; each interval between
  consecutive marks is a floor-to-floor. A mark's two columns must agree on
  every interval (elevation difference x 12 = height difference, within the
  0.01 ft the elevation is printed to), and a name printed twice must say the
  same thing twice - otherwise nothing is derived and the reason is said.
  Every other current page that prints a mark of the same name must agree
  with it too (`conflicts`); one that does not withholds every figure.

WHY IT IS NEVER A CEILING HEIGHT
  A ceiling height is measured from the finished floor to the ceiling, and a
  floor-to-floor from one floor to the next: the slab and the ceiling's
  build-up lie between them, so a ceiling height is always less than the
  floor-to-floor of its storey. The gate (plan_search.answer_is_grounded)
  therefore decides a clause that names a ceiling WITHOUT any level evidence,
  and refuses a figure in it equal to a floor-to-floor or at least the
  largest one.

"NOT SHOWN" NEEDS A WARRANT
  "Ceiling height not shown" is a claim about the drawings. It is said only
  when the search counted the project's current records and found none that
  names a ceiling and a height where it prints a dimension
  (`names_a_ceiling_height`); otherwise the floor-to-floor is said alone.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_dimensions as _dims
from lib.plans.level_suggestion import LABELS, floor_number, tokens_in

#: A level row is derived at question time from the records that print the
#: marks, never stored: no pass writes it and nothing needs a rebuild.
RECORD_TYPE = "levels"
SOURCE = "level_marks"

#: NAME  ELEVATION'  +F'-I" - the name in capitals, the elevation in decimal
#: feet, the height above the datum as feet-inches (sign optional: the datum
#: prints 0'-0").
LEVEL_MARK = re.compile(
    r"(?P<name>[A-Z][A-Z0-9.&/\-]*(?:\s+[A-Z][A-Z0-9.&/\-]*)*)\s+"
    r"(?P<elev>\d{1,4}(?:\.\d{1,3})?)\s*'\s*"
    r"(?P<sign>[+\-±]?)\s*(?P<rel>\d{1,3}\s*'\s*-\s*\d{1,2}(?:\s+\d{1,2}/\d{1,2})?\s*\")")
#: Mongo's spelling of the same shape, to fetch candidates (re-checked above).
LEVEL_MARK_QUERY = r"[A-Z]\s+\d+(\.\d+)?\s*'\s*[+\-]?\s*\d+\s*'\s*-\s*\d+"

#: THE ONE CEILING / HEIGHT VOCABULARY. The question's trigger
#: (`is_level_subject`), the "not shown" warrant (`names_a_ceiling_height`),
#: the gate's level kinds (plan_search._level_kinds) and #894's
#: ceiling-height subject rule (plan_search.is_ceiling_height_clause,
#: _names_ceiling_height) all read these two; no module keeps its own copy.
#: What a ceiling is printed as: CEILING(S), CLG, CLG.
CEILING_PATTERN = r"(?:ceilings?|clgs?\.?)"
CEILING_WORD = re.compile(r"(?<![A-Za-z])" + CEILING_PATTERN + r"(?![A-Za-z])", re.I)
#: What a height is printed as (Roy's item 22: CLG, HT, HGT and AFF count).
HEIGHT_WORD = re.compile(r"(?<![A-Za-z])(?:heights?|hights?|hgt\.?|ht\.?|high|clear(?:ance)?|"
                         r"a\.?\s?f\.?\s?f\.?)(?![A-Za-z])", re.I)
_CEILING, _HEIGHT = CEILING_WORD, HEIGHT_WORD
#: A floor-to-floor, by name.
_FLOOR_TO_FLOOR = re.compile(
    r"(?<![A-Za-z])(?:floor[\s\-]*to[\s\-]*floor|f\.?\s?t\.?\s?f\.?|flr[\s\-.]*to[\s\-]*flr\.?|"
    r"stor(?:e?y|ies)\s+heights?)(?![A-Za-z])", re.I)
#: The elevation is printed to 0.01 ft: the two columns of a mark agree when
#: they differ by less than that, in inches.
_TOL_IN = Fraction(12, 100)
#: A section, by its title.
_SECTION = re.compile(r"\bSECTIONS?\b", re.I)


def is_level_record(r: Dict[str, Any]) -> bool:
    return (r or {}).get("record_type") == RECORD_TYPE


def marks(text: str) -> List[Dict[str, Any]]:
    """Every level mark `text` prints: name, elevation (feet), height above
    the datum (inches), and the mark as printed."""
    out = []
    for m in LEVEL_MARK.finditer(text or ""):
        f = _dims.find(m.group("rel"))
        if not f or not f[0].dims or f[0].dims[0].unit != "in":
            continue
        rel = Fraction(f[0].dims[0].value) * (-1 if m.group("sign") == "-" else 1)
        name = re.sub(r"\s+", " ", m.group("name")).strip().upper()
        out.append({"name": name, "token": level_token(name),
                    "elevation_ft": Fraction(m.group("elev")), "height_in": rel,
                    "text": re.sub(r"\s+", " ", m.group(0)).strip()})
    return out


# ── the other two ways a drawing prints the same mark ─────────────────────
#
# A level schedule / section legend is read by the table finder as ROWS, one
# cell per column, in any column order ("TABLE 2ND FLOOR | +114.893 |
# '(+10' - 4")", or "TABLE | | 2ND FLOOR | (+ | 10' - 4") | | +114.893'"), and
# a section's own labels are separate pieces of text ("3RD FLOOR (+20' - 8")"
# beside a bare "+125.227'"). Neither is the one-string form above. Both are
# read here under the SAME proof: a mark is a name, an elevation and a height
# above the datum, and the two numbers must agree (`derive` checks every
# interval; the split form checks it before it pairs anything).

_ELEV_TOKEN = r"[+\-]?\s*\d{2,4}\.\d{3}\s*'?"
_ELEV_FIND = re.compile(r"(?<![\d.])[+\-]?\s*(?P<e>\d{2,4}\.\d{3})\s*'?(?![\d.])")
_ELEV_ONLY = re.compile(r"\s*(?P<sg>[+\-]?)\s*(?P<e>\d{2,4}\.\d{3})\s*'?\s*")
_REL_BODY = r"\d{1,3}\s*'\s*-\s*\d{1,2}(?:\s+\d{1,2}/\d{1,2})?\s*\""
_REL_PAREN = re.compile(r"\(\s*(?P<sign>[+\-±])\s*(?P<rel>" + _REL_BODY + r")\s*\)")
_NAME_ONLY = re.compile(r"[A-Z0-9][A-Z0-9.&/\-]*(?:\s+[A-Z0-9][A-Z0-9.&/\-]*)*")
#: Query text (Mongo) for the rows these forms live in.
LEVEL_FORM_QUERY = (r"\(\s*[+\-]\s*(\|\s*)?\d+\s*'\s*-\s*\d+|"
                    r"^\s*[+\-]?\s*\d{2,4}\.\d{3}\s*'?\s*$|"
                    r"^\s*EL\.?\s*\d{1,4}\.\d{2,3}\s*'\s*$")
#: the other rows of a page that prints "EL." marks: its level names and its dimension strings (a name in capitals or not, "2nd FLOOR",
#: as positional_marks reads it)
POSITIONAL_CONTEXT_QUERY = r"^\s*(\d{1,3}'\s*-\s*\d{1,2}\"|[A-Za-z0-9][A-Za-z0-9 .&/\-]{0,30})\s*$"
_EL_ONLY = re.compile(r"\s*EL\.?\s*(?P<e>\d{1,4}\.\d{2,3})\s*'\s*")
_DIM_ONLY = re.compile(r"\s*(?P<ft>\d{1,3})'\s*-\s*(?P<in>\d{1,2})\"\s*")
#: how far the elevation is printed under its level's name, and how far to the side
_UNDER_PT, _ASIDE_PT = 12.0, 12.0
#: the thickest floor a section's dimension column is read as drawing
_MAX_DRAWN_FLOOR_IN = 24
#: A name that is not a level of the set (a title, a note) is not a mark; the
#: datums and the pit a section prints between levels are named here.
_DATUM_NAMES = {"BASE PLANE", "BASEPLANE", "ELEVATOR PIT", "PIT", "SUB-CELLAR", "SUBCELLAR", "PENTHOUSE"}
#: Names that are a datum or a pit, not a storey: never named as a level the model lacks.
NOT_A_STOREY = {"BASE PLANE", "BASEPLANE", "ELEVATOR PIT", "PIT", "SUB-CELLAR", "SUBCELLAR"}


def _is_level_name(name: str) -> bool:
    return bool(name) and _NAME_ONLY.fullmatch(name) is not None and (
        level_token(name) is not None or name in _DATUM_NAMES)


def _rel_inches(sign: str, rel: str) -> Optional[Fraction]:
    f = _dims.find(rel)
    if not f or not f[0].dims or f[0].dims[0].unit != "in":
        return None
    return Fraction(f[0].dims[0].value) * (-1 if sign == "-" else 1)


def _mark(name: str, elev: Fraction, sign: str, rel: str) -> Optional[Dict[str, Any]]:
    h = _rel_inches(sign, rel)
    if h is None:
        return None
    rel_txt = re.sub(r"\s+", " ", rel).strip()
    return {"name": name, "token": level_token(name), "elevation_ft": elev, "height_in": h,
            "text": f"{name} {float(elev):.3f}' ({sign or '+'}{rel_txt})"}


def table_marks(text: str) -> List[Dict[str, Any]]:
    """The mark a level-schedule ROW prints (the table finder's `TABLE a | b
    | c` text): one name, one decimal-feet elevation and one parenthesised
    feet-inches height, in any column order. A row with two of anything is
    not read (it is two marks run together, and which goes with which is not
    printed)."""
    t = str(text or "")
    if not t.startswith("TABLE"):
        return []
    t = re.sub(r"\s+", " ", t[5:].replace("|", " "))
    es = list(_ELEV_FIND.finditer(t))
    rs = list(_REL_PAREN.finditer(t))
    if len(es) != 1 or len(rs) != 1:
        return []
    spans = sorted([(es[0].start(), es[0].end()), (rs[0].start(), rs[0].end())])
    if spans[0][1] > spans[1][0]:
        return []
    rest = t[:spans[0][0]] + " " + t[spans[0][1]:spans[1][0]] + " " + t[spans[1][1]:]
    name = re.sub(r"\s+", " ", re.sub(r"['\"]", " ", rest)).strip().upper()
    if not _is_level_name(name):
        return []
    m = _mark(name, Fraction(es[0].group("e")), rs[0].group("sign"), rs[0].group("rel"))
    return [m] if m else []


def _split_read(pieces: Sequence[Tuple[int, str]]) -> Tuple[List[Dict[str, Any]], List[Tuple[Fraction, str]]]:
    """(marks, unread): the marks `split_marks` proves, and every printed level
    the page shows that it did NOT read - a bare elevation no label landed on
    that lies between two read levels, and a label whose name is not a level
    word but whose height lands on a printed elevation. [(elevation, text)]."""
    labels: List[Tuple[str, str, str, bool]] = []               # name, sign, rel, a known level name
    ps = sorted(pieces, key=lambda p: p[0])
    by_ord = {o: str(t or "").strip() for o, t in ps}
    for o, t in ps:
        t = str(t or "").strip()
        m = re.fullmatch(r"(?P<n>.+?)\s*" + _REL_PAREN.pattern, t)
        if m:
            n = m.group("n").strip().upper()
            if _NAME_ONLY.fullmatch(n):
                labels.append((n, m.group("sign"), m.group("rel"), _is_level_name(n)))
            continue
        m = _REL_PAREN.fullmatch(t)
        prev = by_ord.get(o - 1)
        if m:
            pn = (prev or "").upper()
            named = bool(prev) and _NAME_ONLY.fullmatch(pn) and not _ELEV_ONLY.fullmatch(prev)
            labels.append((pn if named else "", m.group("sign"), m.group("rel"), bool(named) and _is_level_name(pn)))
    elevs = sorted({Fraction(m.group("e")) * (-1 if m.group("sg") == "-" else 1)
                    for o, t in ps for m in [_ELEV_ONLY.fullmatch(str(t or ""))] if m})
    labels = list(dict.fromkeys(labels))
    known = [(n, s_, r) for n, s_, r, k in labels if k]
    if len(known) < 2 or not elevs:
        return [], []
    heights = [(n, s_, r, _rel_inches(s_, r)) for n, s_, r in known]
    if any(h[3] is None for h in heights):
        return [], []

    def landed(base: Fraction) -> Optional[List[Fraction]]:
        out = []
        for _n, _s, _r, h in heights:
            hit = [e for e in elevs if abs((e - base) * 12 - h) < _TOL_IN]
            if len(hit) != 1:
                return None
            out.append(hit[0])
        return out

    bases = {e - heights[0][3] / 12 for e in elevs}
    good = [(b, got) for b in sorted(bases) for got in [landed(b)] if got is not None]
    if len(good) != 1:
        return [], []
    base, got = good[0]
    out = []
    for (n, s_, r, _h), e in zip(heights, got):
        m = _mark(n, e, s_, r)
        if m:
            out.append(m)
    if not out:
        return [], []
    read = {m["elevation_ft"] for m in out}
    lo, hi = min(read), max(read)
    unread: Dict[Fraction, str] = {}
    for n, s_, r, k in labels:
        if k:
            continue
        h = _rel_inches(s_, r)
        if h is None:
            continue
        hit = [e for e in elevs if abs((e - base) * 12 - h) < _TOL_IN]
        if len(hit) == 1 and hit[0] not in read:
            unread[hit[0]] = n or "an unnamed level"
    for e in elevs:
        if lo < e < hi and e not in read:
            unread.setdefault(e, "an unlabelled elevation")
    return out, sorted(unread.items())


def split_marks(pieces: Sequence[Tuple[int, str]]) -> List[Dict[str, Any]]:
    """The marks a section prints as SEPARATE pieces of text: each level's
    label with its height ("3RD FLOOR (+20' - 8")", or the name and the
    "(+72' - 4")" as neighbours) and the elevations as bare numbers
    ("+125.227'"). `pieces`: (ordinal, text) of one page.

    Nothing is paired by position. The labels and the elevations are matched
    by the arithmetic the two columns must obey: ONE datum elevation B such
    that every label's height above B lands on a printed elevation (within
    the 0.01 ft the elevation is printed to) and on one only. No such B, or
    two, and nothing is read: a section whose labels and numbers do not
    reconcile is not guessed at. A printed level it could not read is
    reported by `page_gaps`, and `derive` then refuses any floor-to-floor
    that would span it."""
    return _split_read(pieces)[0]


def is_bare_height(text: str) -> bool:
    """A piece of text that is only a height in parentheses, "(+72' - 4")":
    its level's name is the piece before it."""
    return _REL_PAREN.fullmatch(str(text or "").strip()) is not None


def _box(r: Dict[str, Any]) -> Optional[Sequence[float]]:
    b = r.get("bbox")
    return b if b and len(b) == 4 else None


_LENGTH_ONLY = re.compile(r"\s*(\d{1,3})\s*['\u2019\u2032]\s*-?\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\s*[\"\u201d\u2033]\s*")


def dimension_inches(text: Any) -> Optional[Fraction]:
    """The inches of a text that is one feet-and-inches dimension and nothing else (12' - 6", 7'-4 1/2"); None otherwise."""
    m = _LENGTH_ONLY.fullmatch(str(text or ""))
    if not m or int(m.group(2)) > 11 or (m.group(4) and not 0 < int(m.group(3)) < int(m.group(4))):
        return None
    return int(m.group(1)) * 12 + int(m.group(2)) + (Fraction(int(m.group(3)), int(m.group(4))) if m.group(4) else 0)


def dimension_rows(rows: Sequence[Dict[str, Any]]) -> List[Tuple[Fraction, Dict[str, Any]]]:
    """(inches, row) for every row that prints one feet-and-inches dimension and nothing else, with its place."""
    out = []
    for r in rows or []:
        m = _DIM_ONLY.fullmatch(str(r.get("quote") or ""))
        if m and _box(r):
            out.append((Fraction(int(m.group("ft")) * 12 + int(m.group("in"))), r))
    return out


def positional_marks(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The marks a section prints as a level's name with "EL. 36.93'" directly under it. The height above the lowest is the
    difference of the elevations, so the check is the page's own dimension strings: every step between neighbouring marks must be
    printed as a dimension on the page, or nothing is read."""
    found: Dict[str, Fraction] = {}
    for r in rows or []:
        m = _EL_ONLY.fullmatch(str(r.get("quote") or ""))
        b = _box(r)
        if not m or not b:
            continue
        for n in rows:
            nb = _box(n)
            name = str(n.get("quote") or "").strip().upper()
            if nb and abs(nb[0] - b[0]) <= _ASIDE_PT and 0 <= b[1] - nb[1] <= nb[3] - nb[1] + _UNDER_PT and _is_level_name(name):
                e = Fraction(m.group("e"))
                if found.setdefault(name, e) != e:
                    return []
    if len(found) < 2:
        return []
    order = sorted(found.items(), key=lambda kv: kv[1])
    printed = {d for d, _r in dimension_rows(rows)}
    if any(not any(abs((b - a) * 12 - d) < _TOL_IN for d in printed) for (_n, a), (_m, b) in zip(order, order[1:])):
        return []
    base = order[0][1]
    return [{"name": n, "token": level_token(n), "elevation_ft": e, "height_in": Fraction(round((e - base) * 12)),
             "text": f"{n} EL. {float(e):.2f}'"} for n, e in order]


def drawn_floor(rows: Sequence[Dict[str, Any]], storey_in: Fraction) -> Optional[Tuple[Fraction, Dict[str, Any]]]:
    """(inches, row) the floor a section draws inside a storey of `storey_in`: a dimension column that alternates two strings
    adding up to it (1'-0", 9'-0"), at least twice, always the same two. The smaller is the floor. None otherwise."""
    columns: Dict[int, List[Tuple[Fraction, Dict[str, Any]]]] = {}
    for d, r in dimension_rows(rows):
        x = _box(r)[0]
        key = next((k for k in columns if abs(k - x) <= 3), round(x))
        columns.setdefault(key, []).append((d, r))
    got = []
    for col in columns.values():
        col.sort(key=lambda t: _box(t[1])[1])
        pairs = [(a, b) for a, b in zip(col, col[1:]) if a[0] + b[0] == storey_in and a[0] != b[0]]
        if len(pairs) >= 2:
            got += [min(p, key=lambda t: t[0]) for p in pairs]
    if not got or len({d for d, _r in got}) != 1 or got[0][0] > _MAX_DRAWN_FLOOR_IN:
        return None
    return got[0]


def page_marks(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every mark ONE page's records print, in any of the three forms: the
    one-string mark (`marks`), the schedule row (`table_marks`) and the
    section's separate pieces (`split_marks`). `rows`: that page's records
    (quote, ordinal)."""
    out: List[Dict[str, Any]] = []
    pieces = []
    for r in rows or []:
        q = str(r.get("quote") or "")
        out += marks(q)
        out += table_marks(q)
        if r.get("ordinal") is not None and not q.startswith("TABLE"):
            pieces.append((int(r["ordinal"]), q))
    return out + split_marks(pieces) + positional_marks(rows)


def page_gaps(rows: Sequence[Dict[str, Any]]) -> List[Tuple[Fraction, str]]:
    """The levels ONE page prints that no form above read, [(elevation, what)]:
    what `derive` must not let a floor-to-floor span."""
    pieces = [(int(r["ordinal"]), str(r.get("quote") or "")) for r in rows or []
              if r.get("ordinal") is not None and not str(r.get("quote") or "").startswith("TABLE")]
    _marks, unread = _split_read(pieces)
    got = [m["elevation_ft"] for m in page_marks(rows)]
    return [(e, w) for e, w in unread if not any(abs((e - g) * 12) < _TOL_IN for g in got)]


def level_token(name: str) -> Optional[str]:
    """The set's level token for a mark's name (#891's vocabulary,
    lib.plans.level_suggestion): SECOND FLOOR -> FLOOR_2. None when the name
    is not exactly one level (BASE PLANE is a datum, not a level)."""
    toks = tokens_in(name or "", field_is_a_level=True)[0]
    return toks[0] if len(toks) == 1 else None


def level_label(token: Optional[str]) -> str:
    """#891's label for a level token: "Mezzanine", "2nd Floor"."""
    if not token:
        return ""
    n = floor_number(token)
    if n is None:
        return LABELS.get(token, token)
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix} Floor"


def is_level_mark_record(r: Dict[str, Any]) -> bool:
    """A record that prints a level mark (and is not the derived row)."""
    return not is_level_record(r) and bool(marks(str((r or {}).get("quote") or "")))


def is_level_evidence(r: Dict[str, Any]) -> bool:
    return is_level_record(r) or is_level_mark_record(r)


def feet_inches(inches: Fraction) -> str:
    """120 -> 10'-0"; 125.5 -> 10'-5 1/2"."""
    sign = "-" if inches < 0 else ""
    inches = abs(Fraction(inches))
    ft, rest = divmod(inches, 12)
    whole = int(rest)
    frac = rest - whole
    tail = f" {frac.numerator}/{frac.denominator}" if frac else ""
    return f"{sign}{int(ft)}'-{whole}{tail}\""


def derive(page_marks: Sequence[Dict[str, Any]],
           gaps: Sequence[Tuple[Fraction, str]] = ()) -> Dict[str, Any]:
    """{"levels", "intervals", "why"} for the marks of ONE page. `why` is
    None when every interval is derived; otherwise nothing is derived.
    `gaps`: [(elevation, what)] the page prints but no mark was read for
    (`page_gaps`). A floor-to-floor between two read levels is stated ONLY
    when none lies between them; otherwise that pair alone is refused, by
    name, in `unread` and no interval is stated for it."""
    by_name: Dict[str, Dict[str, Any]] = {}
    for m in page_marks:
        prev = by_name.get(m["name"])
        if prev and (prev["elevation_ft"] != m["elevation_ft"]
                     or prev["height_in"] != m["height_in"]):
            return {"levels": [], "intervals": [], "unread": [],
                    "why": f"{m['name']} is marked twice: {prev['text']} and {m['text']}"}
        by_name[m["name"]] = m
    levels = sorted(by_name.values(), key=lambda m: m["elevation_ft"])
    if len(levels) < 2:
        return {"levels": levels, "intervals": [], "unread": [], "why": "fewer than two level marks"}
    intervals, unread = [], []
    for lo, hi in zip(levels, levels[1:]):
        between = [(e, w) for e, w in gaps or []
                   if lo["elevation_ft"] < e < hi["elevation_ft"]
                   and abs((e - lo["elevation_ft"]) * 12) >= _TOL_IN and abs((e - hi["elevation_ft"]) * 12) >= _TOL_IN]
        if between:
            what = ", ".join(f"{w}, +{float(e):.3f}'" for e, w in between)
            unread.append({"from": lo["name"], "to": hi["name"],
                           "why": f"a level between them ({what}) could not be read"})
            continue
        by_height = hi["height_in"] - lo["height_in"]
        by_elev = (hi["elevation_ft"] - lo["elevation_ft"]) * 12
        if by_height <= 0 or abs(by_height - by_elev) >= _TOL_IN:
            return {"levels": levels, "intervals": [], "unread": [],
                    "why": (f"{lo['text']} to {hi['text']}: the elevations differ by "
                            f"{float(by_elev / 12):.2f}' and the heights by "
                            f"{feet_inches(by_height)}")}
        intervals.append({"from": lo["name"], "to": hi["name"], "inches": by_height,
                          "from_token": lo.get("token"), "to_token": hi.get("token"),
                          "text": feet_inches(by_height)})
    return {"levels": levels, "intervals": intervals, "unread": unread, "why": None}


def conflicts(derived: Dict[str, Any], others: Iterable[Tuple[str, Dict[str, Any]]]
              ) -> List[str]:
    """Every mark another page prints under a level name the derivation has,
    that says something else. `others`: (where, mark)."""
    known = {m["name"]: m for m in derived.get("levels") or []}
    out = []
    for where, m in others:
        k = known.get(m["name"])
        if k and (k["elevation_ft"] != m["elevation_ft"] or k["height_in"] != m["height_in"]):
            out.append(f"{where} prints {m['text']}, the section {k['text']}")
    return out


def choose_section(pages: Sequence[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The page the floor-to-floor is read from: a SECTION by its title,
    with the most marks, the lowest sheet number on a tie. `pages`: each
    {"sheet_number", "sheet_title", "marks", ...}. None when no section
    prints two marks."""
    cands = [p for p in pages if _SECTION.search(str(p.get("sheet_title") or ""))
             and len({m["name"] for m in p.get("marks") or []}) >= 2]
    if not cands:
        return None
    return sorted(cands, key=lambda p: (-len({m["name"] for m in p["marks"]}),
                                        str(p.get("sheet_number") or "")))[0]


# ── the question and the clause ────────────────────────────────────────────

def names_ceiling(text: str) -> bool:
    return bool(_CEILING.search(text or ""))


def names_floor_to_floor(text: str) -> bool:
    return bool(_FLOOR_TO_FLOOR.search(text or ""))


def is_level_subject(subject: str, attribute: str = "") -> bool:
    """A question the floor-to-floor answers or must be told apart from: a
    ceiling's height, or a floor-to-floor / storey height by name."""
    text = f"{subject or ''} {attribute or ''}"
    return (names_ceiling(text) and bool(_HEIGHT.search(text))) or names_floor_to_floor(text)


def names_ceiling_and_height(naming: str) -> bool:
    """Does the text name a ceiling AND a height (CEILING HEIGHT, CLG HT,
    CEILING A.F.F.)? The record-side test both the warrant here and #894's
    ceiling-height subject rule (plan_search._names_ceiling_height) apply."""
    return bool(CEILING_WORD.search(naming or "") and HEIGHT_WORD.search(naming or ""))


def names_a_ceiling_height(naming: str, value_texts: Sequence[str]) -> bool:
    """Does one part of a record (plan_search.value_parts: the text naming
    it, the texts its values are read from) name a ceiling AND a height and
    print a dimension? The warrant for "not shown" is that no part does.
    CLG and HT count here although no table of this set defines them: the
    wider the count, the rarer "not shown"."""
    if not names_ceiling_and_height(naming):
        return False
    return any(f.dims for t in value_texts
               for f in _dims.find(_dims.unreverse(_dims.mask_quotation_marks(t or ""))))


# ── the derived row ────────────────────────────────────────────────────────

_CITE = ("project_id", "company_id", "file_id", "file_hash", "file_name", "page_id",
         "page_number", "sheet_number", "sheet_title", "discipline", "issued_date",
         "filing_id", "floors")


def level_record(section: Dict[str, Any], derived: Dict[str, Any],
                 conflicting: Sequence[str], agreeing: Sequence[str],
                 ceiling_asked: bool, ceiling_heights_printed: Optional[int],
                 asked_levels: Sequence[str] = (), named: bool = False) -> Dict[str, Any]:
    """The row search_plans returns: cited to the section, quoting its marks
    as printed, carrying the floor-to-floor intervals - or why there are
    none. `ceiling_heights_printed`: how many current record parts name a
    ceiling height with a dimension (None: not counted). `asked_levels`: the
    set's level tokens the question named, as #891 mapped them
    (search_plans `interp["levels"]`). `named`: the marks are a name and an elevation only (lib.plan_named_levels), and a `why`
    says what is short of their proof."""
    why = derived.get("why") or (("level marks disagree: " + "; ".join(conflicting[:3]))
                                 if conflicting else None)
    rec = {k: section.get(k) for k in _CITE if section.get(k) is not None}
    rec.update({
        "record_type": RECORD_TYPE, "source": SOURCE, "tier": "text_layer",
        "ordinal": -1, "label": None, "subject_terms": [],
        "quote": " | ".join(m["text"] for m in derived.get("levels") or []),
        "payload": {
            "levels": [{"name": m["name"], "token": m.get("token"),
                        "elevation_ft": float(m["elevation_ft"]),
                        "height": feet_inches(m["height_in"])}
                       for m in derived.get("levels") or []],
            "floor_to_floor": ([] if why else
                               [{"from": i["from"], "to": i["to"], "text": i["text"],
                                 "from_token": i.get("from_token"), "to_token": i.get("to_token"),
                                 "inches": float(i["inches"])} for i in derived["intervals"]]),
            "unread_between": list(derived.get("unread") or []),
            "asked_levels": [t for t in asked_levels or [] if t],
            "why": why,
            "same_marks_on": list(agreeing),
            **({"named_only": True} if named else {}),
            "ceiling_asked": bool(ceiling_asked),
            "ceiling_heights_printed": ceiling_heights_printed,
        },
    })
    return rec


def _intervals(r: Dict[str, Any]) -> List[Dict[str, Any]]:
    p = r.get("payload") if isinstance(r.get("payload"), dict) else {}
    return [] if p.get("why") else list(p.get("floor_to_floor") or [])


def stated_floor_to_floor(records: Sequence[Dict[str, Any]]) -> List[Fraction]:
    """The floor-to-floor figures a derived row states (inches) - what a
    clause naming a floor-to-floor may say."""
    out = []
    for r in records or []:
        if is_level_record(r):
            out += [Fraction(i["inches"]).limit_denominator(64) for i in _intervals(r)]
    return sorted(set(out))


def floor_to_floor_in(records: Sequence[Dict[str, Any]]) -> List[Fraction]:
    """Every floor-to-floor the records carry or imply (inches): the derived
    rows' figures, and the intervals between the level marks any one
    returned page prints. What a ceiling height may never be."""
    out = set(stated_floor_to_floor(records))
    by_page: Dict[str, List[Dict[str, Any]]] = {}
    for r in records or []:
        if is_level_mark_record(r):
            by_page.setdefault(str(r.get("page_id") or id(r)), []).extend(
                marks(str(r.get("quote") or "")))
    for ms in by_page.values():
        d = derive(ms)
        out.update(i["inches"] for i in d["intervals"])
    return sorted(out)


def figure_texts(records: Sequence[Dict[str, Any]]) -> List[str]:
    """The figures a derived row states and the heights its marks print, as
    text: what an instrument puts to the gate as a value of the subject."""
    out = []
    for r in records or []:
        if is_level_record(r):
            p = r.get("payload") or {}
            out += [i["text"] for i in _intervals(r)]
            out += [lv["height"] for lv in p.get("levels") or []]
    return sorted(set(out))


# ── what is said ───────────────────────────────────────────────────────────

def _where(r: Dict[str, Any]) -> str:
    return str(r.get("sheet_number") or r.get("file_name") or "the section")


def storeys_named(ivs: Sequence[Dict[str, Any]], asked: Sequence[str],
                  marked: Sequence[Optional[str]]) -> List[Dict[str, Any]]:
    """The intervals the question's levels name, bottom to top. `asked`: the
    set's level tokens #891 mapped the question to; `marked`: the tokens of
    the marks the section prints.

    A level with a mark of its own: the interval from that mark up.

    A NUMBERED FLOOR THE MARKS DO NOT PRINT: the storey directly beneath the
    next floor's mark, when that storey starts at a datum (a mark with no
    level token). A-300.00's lowest mark is BASE PLANE and it prints no FIRST
    FLOOR; "1st floor" (#891: FLOOR_1) is the storey BASE PLANE to SECOND
    FLOOR - named as the marks print it, never renamed (#900 questions 3 and
    4, Roy's items 17 and 18, both accepted: "The first storey is BASE PLANE
    to SECOND FLOOR"; "Never rename BASE PLANE to FIRST FLOOR"; "When #891
    maps the question to a level, the answer names that storey"; RULED 48,
    accept: a "1st floor" with no FIRST FLOOR mark gives the storey BASE
    PLANE to SECOND FLOOR, named as printed). When a
    level token stands at the foot of that storey
    instead, it is some other level, and nothing is guessed: every storey is
    said."""
    picked = set()
    for t in asked or []:
        own = [k for k, i in enumerate(ivs) if i.get("from_token") == t]
        n = floor_number(t)
        if not own and t not in set(marked or []) and n is not None:
            own = [k for k, i in enumerate(ivs)
                   if i.get("to_token") == f"FLOOR_{n + 1}" and not i.get("from_token")]
        picked.update(own)
    return [i for k, i in enumerate(ivs) if k in picked]


def answer_line(r: Dict[str, Any]) -> str:
    """The answer, as the operator ruled it: `Ceiling height not shown;
    floor-to-floor 10'-0" (A-300.00)`. Storeys that differ are named one by
    one; marks that disagree state no figure."""
    p = r.get("payload") or {}
    lead = ("Ceiling height not shown; " if p.get("ceiling_asked")
            and p.get("ceiling_heights_printed") == 0 else "")
    where = _where(r)
    if p.get("why"):
        body = f"floor-to-floor not stated - {p['why']} ({where})"
    else:
        ivs = _intervals(r)
        if not ivs:
            return ""
        # THE STOREY THE QUESTION NAMED (#891: "5th floor" = the mezzanine on
        # this set): the answer names that storey (#900 question 4, Roy's
        # item 18: accepted). See `storeys_named`.
        mine = storeys_named(ivs, p.get("asked_levels") or [],
                             [lv.get("token") for lv in p.get("levels") or []])
        ivs = mine or ivs
        # THE FIGURE BEFORE THE STOREY, every time: each clause after the
        # first then has nothing before its value, and so stays a
        # floor-to-floor clause for the gate (plan_search._level_kinds).
        groups: Dict[str, List[str]] = {}
        for i in ivs:
            groups.setdefault(i["text"], []).append(f"{i['from']} to {i['to']}")
        if len(groups) == 1 and not mine:
            body = f"floor-to-floor {ivs[0]['text']} ({where})"
        else:
            body = "floor-to-floor " + ", ".join(
                f"{t} {' and '.join(spans)}" for t, spans in groups.items()) + f" ({where})"
    for u in p.get("unread_between") or []:
        body += f"; not stated from {u['from']} to {u['to']} ({u['why']})"
    line = lead + body
    return line[0].upper() + line[1:]


def render_level_evidence(records: Sequence[Dict[str, Any]]) -> str:
    """The derived row as the model is shown it: the marks, the intervals,
    the rule, and the sentence to answer with."""
    rows = [r for r in records or [] if is_level_record(r)]
    if not rows:
        return ""
    lines = []
    for r in rows:
        p = r.get("payload") or {}
        where = _where(r)
        marks_txt = ", ".join(f"{lv['name']} {lv['height']}" for lv in p.get("levels") or [])
        lines.append(f"Levels ({where}'s level marks, bottom to top): {marks_txt}.")
        if p.get("why"):
            lines.append(f"Floor-to-floor is NOT stated: {p['why']}.")
        else:
            lines.append("Floor-to-floor, the distance between consecutive marks: "
                         + "; ".join(f"{i['from']} to {i['to']} {i['text']}"
                                     for i in _intervals(r)) + ".")
        lines.append("A floor-to-floor is NOT a ceiling height (the slab and ceiling lie "
                     "between them): never state it, or any level's height, as a ceiling height.")
        if p.get("ceiling_asked"):
            if p.get("ceiling_heights_printed") == 0:
                lines.append("No current sheet prints a ceiling height (checked: no record "
                             "names a ceiling and a height beside a dimension).")
            line = answer_line(r)
            if line:
                lines.append(f"Answer a ceiling-height question with exactly: {line}")
    return "\n".join(lines)


__all__ = ["RECORD_TYPE", "LEVEL_MARK", "LEVEL_MARK_QUERY", "marks", "table_marks", "split_marks", "page_marks", "page_gaps", "is_bare_height", "LEVEL_FORM_QUERY", "derive", "conflicts",
           "level_token", "level_label",
           "choose_section", "is_level_record", "is_level_mark_record", "is_level_evidence",
           "names_ceiling", "names_floor_to_floor", "is_level_subject",
           "CEILING_PATTERN", "CEILING_WORD", "HEIGHT_WORD", "names_ceiling_and_height",
           "names_a_ceiling_height", "level_record", "stated_floor_to_floor", "storeys_named",
           "floor_to_floor_in", "figure_texts", "answer_line", "render_level_evidence",
           "feet_inches", "dimension_inches"]
