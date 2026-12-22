"""Which levels a sheet's TITLE names. One parser, no dependency on the deck, clash or takeoff code.

    parse("5TH-7TH FLOOR FRAMING PLAN")  ->  {"status": "named", "tokens": ["FLOOR_5", "FLOOR_6", "FLOOR_7"], ...}

`status`
    named     the title names levels we model; `tokens` lists them: FLOOR_n ascending, then ROOF, then BULKHEAD
    other     it names only a level we do not model (CELLAR, MEZZANINE, PENTHOUSE, a LOW ROOF): a correct "no floor"
    typical   a bare "TYPICAL FLOOR ...": it covers the floors no other sheet names (see `derive_typical`)
    unparsed  it clearly names a level but the words cannot be read into floors (a backwards range, a roof with an unknown
              qualifier, "2ND FLOOR TO ROOF"): `tokens` is [], and a caller must SAY so, never treat it as "no floors"
    none      it names no level at all (a schedule, a detail sheet)

The grammar (each rule has a test):
  * a floor is a suffixed ordinal (1ST, 2ND, FIRST ...) that is followed by FLOOR/FLR/FL/LEVEL, a plan word (FRAMING, PLAN,
    SLAB, STRUCTURAL), or a separator; or a number written right after the word FLOOR/LEVEL ("FLOORS 3 & 5-7", "LEVEL 02")
  * a number that is not one of those is NOT a floor: "BUILDING 1 - 6TH FLOOR", "TOWER 2", "PHASE 3 - ...", "AREA 4",
    "S-102", "EAST 176TH STREET" are not floors 1, 2, 3, 4
  * "," "&" "AND" "/" "+" list floors; "-" "TO" "THRU" "THROUGH" make an INCLUSIVE range whether the floor word is written
    once or on both ends ("2ND FLOOR THRU 6TH FLOOR", "2ND FL.-6TH FL.")
  * "(4TH-6TH SIMILAR)", "(4TH SIM.)", "TYP. 3RD-6TH" add those floors
  * ROOF is the main roof when nothing but a DESCRIBING word stands next to it (STRUCTURAL, TYPICAL, PARTIAL, MAIN, "AT ROOF",
    a plan word); BULKHEAD, LOW, UPPER, MECH, PENTHOUSE, ELEVATOR ... mean their OWN level; a word on neither list is "unparsed"
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence

MAX_FLOOR = 60

_ORD_WORDS = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5, "SIXTH": 6, "SEVENTH": 7, "EIGHTH": 8,
              "NINTH": 9, "TENTH": 10, "ELEVENTH": 11, "TWELFTH": 12, "THIRTEENTH": 13, "FOURTEENTH": 14, "FIFTEENTH": 15}

#: words that stand next to ROOF and describe it: it is still THE roof
DESCRIBING = frozenset({"STRUCTURAL", "TYPICAL", "TYP", "PARTIAL", "MAIN", "THE", "AT", "ON", "OVER", "OF", "FOR", "AND", "TOP",
                        "ENTIRE", "OVERALL", "NEW", "EXISTING", "PROPOSED", "ENLARGED", "FRAMING", "PLAN", "PLANS", "SLAB",
                        "DECK", "LEVEL", "FLOOR", "SIMILAR", "SIM", "ALL", "BUILDING", "SCHEDULE", "DETAILS", "DETAIL",
                        "SECTION", "SECTIONS", "AREA", "CONCRETE", "STEEL", "METAL", "FRAME", "EAST", "WEST", "NORTH", "SOUTH"})
#: words that make a roof (or floor) a DIFFERENT level from the one we model; it is named in `other_levels`, never asserted
OWN_LEVEL = frozenset({"LOW", "LOWER", "UPPER", "HIGH", "HIGHER", "MECH", "MECHANICAL", "PENTHOUSE", "PH", "ELEVATOR", "ELEV",
                       "STAIR", "SETBACK", "TERRACE", "MEZZANINE", "MEZZ", "CELLAR", "BASEMENT", "ATTIC", "GROUND", "UNDERGROUND",
                       "SUB", "SUBCELLAR", "PIT", "PODIUM", "GARAGE", "AMENITY", "BALCONY", "CANOPY", "PARAPET", "TOWER",
                       "ROOFTOP"})
#: a word before ROOF that says it is ANOTHER building's roof (a name we cannot match to the section's levels)
NOT_THIS_ROOF = frozenset({"BUILDING", "BLDG", "WING", "ANNEX", "ADDITION", "PHASE", "AREA", "ZONE", "PART", "BLOCK", "HOUSE"})
#: a word before a number that numbers something other than a floor
NOT_FLOOR_NOUNS = frozenset({"BUILDING", "BLDG", "TOWER", "PHASE", "AREA", "UNIT", "WING", "ZONE", "PART", "SHEET", "TYPE", "NO",
                             "NUMBER", "ANNEX", "BLOCK", "LOT", "SECTION", "DETAIL", "GRID", "LINE", "SCHEME", "OPTION", "REV",
                             "REVISION", "BAY", "SUITE", "APT", "APARTMENT", "ROOM", "STAIR", "ELEVATOR", "SK"})
#: levels we do not model, named on their own
LEVEL_NOUNS = frozenset({"CELLAR", "BASEMENT", "MEZZANINE", "PENTHOUSE", "PH", "GROUND", "UNDERGROUND", "ATTIC", "PODIUM", "SUBCELLAR"})
#: words after a floor ordinal that keep it a floor
_AFTER_ORD = frozenset({"FRAMING", "STRUCTURAL", "SLAB", "PLAN", "PLANS", "SIMILAR", "SIM", "TYPICAL", "TYP", "FLOORS", "SLABS"})

_NORM = [
    (re.compile(r"[\u2013\u2014\u2212]"), "-"),
    (re.compile(r"@"), " AT "),
    # a drawing scale is not a floor: 3/16" = 1'-0", 1/8"=1'-0", N.T.S.
    (re.compile(r"\b\d+\s*/\s*\d+\s*[\"\u201d]?\s*=\s*\d+\s*['\u2019]\s*(?:-?\s*\d+\s*[\"\u201d]?)?"), " "),
    (re.compile(r"\b\d+\s*[\"\u201d]\s*=\s*\d+\s*['\u2019]\s*(?:-?\s*\d+\s*[\"\u201d]?)?"), " "),
    (re.compile(r"\bN\.?\s?T\.?\s?S\.?\b"), " "),
    (re.compile(r"\bSCALE\b.*$"), " "),
    # a sheet number is not a floor (S-102, A-301.00); FL-2 / LVL-2 are floors, not sheets
    (re.compile(r"\b(?!FLR?-|LVL-|FL-)[A-Z]{1,3}-\d{1,3}(?:\.\d{1,2})?\b"), " "),
    (re.compile(r"\bFLRS?\b\.?"), " FLOOR "),
    (re.compile(r"\bFLOORS?\b"), " FLOOR "),
    (re.compile(r"\bFL\b\.?"), " FLOOR "),
    (re.compile(r"\bLEVELS?\b|\bLVLS?\b\.?"), " FLOOR "),
]

_TOK = re.compile(
    r"(?P<ord>(?<!\d)\d{1,2})\s*(?P<suf>ST|ND|RD|TH)\b"
    r"|(?P<wordord>\b(?:" + "|".join(_ORD_WORDS) + r")\b)"
    r"|(?P<num>(?<![\d./])\d{1,2}(?![\d/'\"\u2019\u201d]))"
    r"|(?P<floor>\bFLOOR\b)"
    r"|(?P<roof>\bROOF\b)"
    r"|(?P<bulk>\bBULKHEADS?\b|\bBULKEAD\b)"
    r"|(?P<range>\b(?:THROUGH|THRU|TO)\b|-)"
    r"|(?P<list>,|&|\bAND\b|/|\+)"
    r"|(?P<lp>\()|(?P<rp>\))"
    r"|(?P<word>[A-Z]+)")


def _tokens(title: Any) -> List[tuple]:
    t = re.sub(r"\s+", " ", str(title or "").upper()).strip()
    for rx, rep in _NORM:
        t = rx.sub(rep, t)
    out: List[tuple] = []
    for m in _TOK.finditer(t):
        k = m.lastgroup
        if m.group("ord") is not None:
            out.append(("ord", int(m.group("ord")), True))
        elif m.group("wordord"):
            out.append(("ord", _ORD_WORDS[m.group("wordord")], True))
        elif m.group("num") is not None:
            out.append(("ord", int(m.group("num")), False))
        elif k == "suf":
            continue
        else:
            out.append((k, m.group(k)))
    return out


def _read_chain(toks: Sequence[tuple], i: int, plain_ok: bool):
    """A chain of floors starting at toks[i] (an "ord"): (floors|None, next_index, valid). `floors` None: a range that cannot
    be read (backwards, past MAX_FLOOR)."""
    n = len(toks)
    vals: List[tuple] = []          # (value, is_range_to_this)
    j = i
    pending_range = False
    plain_after_floor = plain_ok
    bad = False
    while j < n:
        k = toks[j][0]
        if k == "ord":
            suffixed = toks[j][2]
            prev_floor = j > 0 and toks[j - 1][0] == "floor"
            if not suffixed and not (plain_ok or plain_after_floor or prev_floor):
                break
            v = toks[j][1]
            if not 1 <= v <= MAX_FLOOR:
                bad = True
            vals.append((v, pending_range))
            pending_range = False
            j += 1
            # an optional floor word after the number
            if j < n and toks[j][0] == "floor":
                plain_after_floor = True
                j += 1
            # a separator then another floor?
            k2 = j
            seps = []
            while k2 < n and toks[k2][0] in ("list", "range"):
                seps.append(toks[k2][0])
                k2 += 1
            if seps and k2 < n and (toks[k2][0] == "ord" or (toks[k2][0] == "floor" and k2 + 1 < n and toks[k2 + 1][0] == "ord")):
                if toks[k2][0] == "floor":
                    plain_after_floor = True
                    k2 += 1
                nxt = toks[k2]
                if not nxt[2] and not (plain_ok or plain_after_floor or toks[k2 - 1][0] == "floor"):
                    break
                pending_range = seps[-1] == "range" and len(seps) == 1
                j = k2
                continue
            break
        else:
            break
    if bad or not vals:
        return None, j, False
    out = {vals[0][0]}
    for idx in range(1, len(vals)):
        v, rng = vals[idx]
        if rng:
            if v < vals[idx - 1][0]:
                return None, j, False
            out |= set(range(vals[idx - 1][0], v + 1))
        else:
            out.add(v)
    return sorted(out), j, True


def parse(title: Any) -> Dict[str, Any]:
    toks = _tokens(title)
    floors: set = set()
    roof = False
    bulk = False
    other: List[str] = []
    unparsed: List[str] = []
    typical = any(t[0] == "word" and t[1] in ("TYPICAL", "TYP") for t in toks)
    levelish = False
    i = 0
    n = len(toks)
    while i < n:
        t = toks[i]
        k = t[0]
        if k == "ord":
            start_floor = i > 0 and toks[i - 1][0] == "floor"
            lp_floor = (i > 1 and toks[i - 1][0] == "lp" and toks[i - 2][0] == "floor")
            if not (t[2] or start_floor or lp_floor):
                # "3-7 FLOORS", "3 & 5 FLOOR PLAN": plain numbers that END at a floor word. Never after a noun that numbers
                # something else (BUILDING 1, TOWER 2), and never a chain that mixes in a suffixed ordinal ("BUILDING 1 - 6TH FLOOR")
                prev = toks[i - 1] if i > 0 else None
                tail_of_skipped = (prev and prev[0] in ("range", "list") and i > 1 and toks[i - 2][0] == "ord")   # "TOWER 3-7 FLOORS"
                if not tail_of_skipped and not (prev and prev[0] == "word" and prev[1] in NOT_FLOOR_NOUNS):
                    got, j, ok = _read_chain(toks, i, plain_ok=True)
                    if got is not None and ok and toks[j - 1][0] == "floor" and not any(
                            x[0] == "ord" and x[2] for x in toks[i:j]):
                        floors |= set(got)
                        levelish = True
                        i = max(j, i + 1)
                        continue
                i += 1
                continue
            if t[2] or start_floor or lp_floor:
                got, j, ok = _read_chain(toks, i, plain_ok=(start_floor or lp_floor))
                nxt = toks[j] if j < n else None
                follows_ok = (nxt is None or nxt[0] != "word" or nxt[1] in _AFTER_ORD
                              or (j > i and toks[j - 1][0] == "floor") or start_floor or lp_floor)
                if t[2] and nxt is not None and nxt[0] == "word" and nxt[1] not in _AFTER_ORD and toks[j - 1][0] != "floor":
                    follows_ok = False
                levelish_before = levelish
                levelish = True
                if got is None:
                    unparsed.append("range")
                elif not follows_ok:
                    # "FIRST UNDERGROUND FLOOR" names a level we cannot place; "4TH STREET" or "first written above" names none
                    if any(x[0] == "floor" for x in toks[j:]):
                        unparsed.append("ordinal followed by " + str(nxt[1]))
                    else:
                        levelish = levelish_before
                else:
                    floors |= set(got)
                i = max(j, i + 1)
                continue
            i += 1
            continue
        if k == "floor" and i + 1 < n and toks[i + 1][0] == "ord":
            i += 1
            continue
        if k == "roof":
            levelish = True
            prev = toks[i - 1] if i > 0 else None
            nxt = toks[i + 1] if i + 1 < n else None
            pw = prev[1] if prev and prev[0] == "word" else None
            nw = nxt[1] if nxt and nxt[0] == "word" else None
            if prev and prev[0] == "bulk":
                pass                                               # "BULKHEAD ROOF": the bulkhead's own
            elif pw in OWN_LEVEL:
                other.append(f"{pw} ROOF")
            elif nw in OWN_LEVEL and nw not in ("TOWER",):
                other.append(f"ROOF {nw}")
            elif pw is not None and (pw in NOT_THIS_ROOF or len(pw) == 1):
                unparsed.append(f"{pw} ROOF")
            else:
                # "ROOF TO ..." / "... TO ROOF": a range into a roof is not a list of floors
                if prev and prev[0] == "range" and i > 1 and toks[i - 2][0] in ("ord", "floor"):
                    unparsed.append("range to roof")
                else:
                    roof = True
            i += 1
            continue
        if k == "bulk":
            levelish = True
            bulk = True
            i += 1
            continue
        if k == "word" and t[1] in LEVEL_NOUNS:
            other.append(t[1])
        i += 1
    tokens = [f"FLOOR_{x}" for x in sorted(floors)] + (["ROOF"] if roof else []) + (["BULKHEAD"] if bulk else [])
    if unparsed:
        status, tokens_out = "unparsed", []
    elif tokens:
        status, tokens_out = "named", tokens
    elif other:
        status, tokens_out = "other", []
    elif typical and any(t[0] == "floor" for t in toks):
        status, tokens_out = "typical", []
    elif levelish:
        status, tokens_out = "unparsed", []
    else:
        status, tokens_out = "none", []
    return {"status": status, "tokens": tokens_out, "other_levels": sorted(set(other)), "unparsed": unparsed,
            "partial_tokens": tokens if unparsed else []}


def tokens_of(title: Any) -> List[str]:
    """The levels a title names, [] unless the title is fully read (status 'named')."""
    return list(parse(title)["tokens"])


def derive_typical(parsed: Dict[Any, Dict[str, Any]], storey_tokens: Iterable[str]) -> Dict[Any, Optional[List[str]]]:
    """For every sheet whose title is a bare TYPICAL FLOOR: the storeys no other sheet names individually, or None when that
    cannot be derived (every storey is named elsewhere, or nothing is named elsewhere). `parsed`: key -> parse(title)."""
    storeys = [t for t in storey_tokens if str(t).startswith("FLOOR_")]
    named = set()
    for p in parsed.values():
        if p["status"] == "named":
            named |= {t for t in p["tokens"] if t.startswith("FLOOR_")}
    left = [t for t in storeys if t not in named]
    out: Dict[Any, Optional[List[str]]] = {}
    for key, p in parsed.items():
        if p["status"] == "typical":
            out[key] = left if (left and named) else None
    return out
