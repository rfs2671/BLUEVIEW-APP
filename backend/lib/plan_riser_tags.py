"""WHICH RISERS A PRINTED TAG NAMES, AND WHETHER TWO TAGS ARE ONE RISER. The only place that opens a riser's tag.

A tag is a name of its own ("P-1", "P-13.A", "P-A"), a list ("P 1,4", "P-1/4", "P 1 & 4", "P 1-3,9": the pipe those risers run together into), or two numbers with a dash
between them ("P-1-4"). That last one is a range on one set and a name of its own on another, and the tag does not say which: it is UNSURE, and every user of this module gets to know that.

    of(tag)                    Named: `whole` (the tag as it is known again: P-01, P 1 and P-1 are one), `sure` (the risers it names), `maybe` (those it names if it is a range)
    relation(a, b, apart)      SAME, LISTED, MAYBE, TAIL or None: how two tags (or two lots of them) go together
    same(a, b)                 they are one tag: what a proof, a size or a pair of floors may rest on. A list is the pipe its risers run together into, and no proof of any one of them
    may_be(a, b, apart)        they may be one riser: what a doubt or a sign against something rests on. An unsure tag always may be
    number(tag), sure(tags)    the key a tag is looked up by; the risers that are surely named by any of several tags
    split(joined)              the tags of a pipe that has more than one, written as one ("P-1/P-4")
    letters(tag), family(tag)  "V"; ("V", {13, ..., 17}) of V-13-17
    Spelled(tags)              one spelling for the tags of one riser

A letter after the number ("P-1A" beside "P-1") may be a part of that riser or a riser beside it. Where one drawing prints both names they are two risers (`apart`)."""
from __future__ import annotations

import functools
import re
from typing import Any, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple, Union

#: a range longer than this is no list of risers
MOST = 60
SAME, LISTED, MAYBE, TAIL = "same", "listed", "maybe", "tail"

_ONE = r"\d{1,3}(?:-\d{1,3})?"
LIST = re.compile(rf"{_ONE}(?:,{_ONE})+")
_PIECE = re.compile(r"(?:([A-Z]{1,6})[-. ]*(?=\d|[A-Z]))?(.+)")
_TAILED = re.compile(r"(.+-\d+)(?:-[A-Z]+|\.\d+)")


def members(printed: str) -> Optional[List[int]]:
    """"11-17,19" -> [11, ..., 17, 19]; None when it is no list that goes up."""
    if not LIST.fullmatch(str(printed or "")):
        return None
    out: List[int] = []
    for part in printed.split(","):
        a, _dash, b = part.partition("-")
        lo, hi = int(a), int(b or a)
        if hi < lo or hi - lo > MOST or (b and hi == lo) or (out and lo <= out[-1]):
            return None
        out += range(lo, hi + 1)
    return out


class Named(NamedTuple):
    whole: str
    sure: FrozenSet[str]
    maybe: FrozenSet[str]
    letters: str


def _span(lo: int, hi: int) -> Iterable[int]:
    return range(lo, hi + 1) if lo <= hi <= lo + MOST else (lo, hi)


def _body(text: str) -> Tuple[str, List[str], List[str]]:
    """(the number as it is known again, [what it surely is], [what it may be]) of one piece of a tag without its letters."""
    t = text.strip(" -.")
    m = re.fullmatch(r"(\d+)(?:[-. ]?([A-Z]{1,3})|\.(\d+))?", t)
    if m:
        k = str(int(m.group(1))) + (f"-{m.group(2)}" if m.group(2) else f".{int(m.group(3))}" if m.group(3) else "")
        return k, [k], []
    if re.fullmatch(r"[A-Z]{1,6}", t):
        return t, [t], []
    k = "-".join(str(int(p)) if p.isdigit() else p for p in re.findall(r"\d+|[A-Z]+", t))
    m = re.fullmatch(r"(\d+) ?(?:-|TO|THRU) ?(\d+)", t)
    if m:
        k = f"{int(m.group(1))}-{int(m.group(2))}"
        return k, [k], [str(n) for n in _span(int(m.group(1)), int(m.group(2)))]
    # more than two numbers, or numbers with letters between: each of them may be meant, with its letter and without
    return k, [k], [x for n, tail in re.findall(r"(\d+)[-. ]?([A-Z]{1,2}(?![A-Z]))?", t) for x in ([f"{int(n)}-{tail}"] if tail else []) + [str(int(n))]]


@functools.lru_cache(maxsize=8192)
def _of(tag: str) -> Named:
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", tag.upper())
    t = re.sub(r"\([^)]*\)|#|\bNO\.?(?=\s*\d)|[\"']", " ", t)
    t = re.sub(r"\s+", " ", re.sub(r"\s*-\s*", "-", re.sub(r"\bAND\b|[&/+;]", ",", t))).strip(" ,.-")
    parts = [p.strip() for p in t.split(",") if p.strip()]
    if not parts:
        return Named("", frozenset(), frozenset(), "")
    letters, names, sure, maybe, bare = "", [], [], [], []
    first, short = None, False
    for p in parts:
        m = _PIECE.fullmatch(p)
        own, rest = (m.group(1), m.group(2)) if m else (None, p)
        if own and not re.search(r"\d", rest) and not (first is None and re.match(rf"{own}[-. ]", p)):     # letters alone: "CW" of "CW/HW-1", "B" of "P-A,B"
            own, rest = None, p
        if own is None and re.fullmatch(r"[A-Z]{1,6}", rest) and first is None:
            bare.append(rest)
            continue
        letters = own or letters
        first = first or letters or ""
        k, s, q = _body(rest)
        names.append((letters, k, s, q))
        short = short or own is None                         # a number without letters of its own: this is one tag that lists, not two tags written as one
    if not names:                                            # nothing but letters
        whole = "-".join(bare)
        return Named(whole, frozenset([whole]), frozenset(), bare[0])
    key = lambda a, k: f"{a}-{k}" if a else k                                                                 # noqa: E731
    many = len(names) > 1
    for a, _k, s, q in names:
        listed = short and many and len(q) > 1 and re.fullmatch(r"(\d+)-(\d+)", s[0]) and members(f"{s[0]},999") is not None        # in a list a dash is a range that goes up
        sure += [key(a, x) for x in (q if listed else [] if q and many else s)]
        maybe += [key(a, x) for x in ([] if listed else s + q if many and q else q)]
        maybe += [key(b, x) for b in bare for x in s + q]
    if not many and letters and re.search(r"[A-Z]+[- ]?\d", names[0][1]):          # a word before the number: "RISER P-1"
        maybe += [key(b, str(int(n))) for b, n in re.findall(r"([A-Z]{1,6})[- ]?(\d+)", t)]
    a = names[0][0]
    whole = key(a, names[0][1]) if not many else ",".join([key(a, names[0][1])] + [k if b == a else key(b, k) for b, k, _s, _q in names[1:]])
    return Named("/".join([*bare, whole]), frozenset(sure), frozenset(maybe) - frozenset(sure), a or (bare or [""])[0])


def of(tag: Any) -> Named:
    return _of("" if tag is None else str(tag))


def number(tag: Any) -> str:
    """A riser's number as it is known again: P-01, P 1 and P-1 are one; "" of no tag."""
    return of(tag).whole


Tags = Union[None, str, Iterable[Any]]


def _all(tags: Tags) -> List[Named]:
    return [n for n in map(of, [tags] if isinstance(tags, str) or tags is None else tags) if n.whole]


def sure(tags: Tags) -> Set[str]:
    """Every riser that is surely named by one of the tags."""
    return {x for n in _all(tags) for x in (n.whole, *n.sure)}


def relation(a: Tags, b: Tags, *apart: Iterable[str]) -> Optional[str]:
    """How two tags, or two lots of them, go together: SAME (one tag), LISTED (one is a list that names the other's riser), MAYBE (an unsure tag among them may name the other's), TAIL (P-1A beside P-1), None.
    Each of `apart`: the numbers (`sure`) of one drawing. Where one of them prints both names with a tag each, a letter more is another riser; that one drawing says P-1 and another P-1A
    tells nothing."""
    one, two = _all(a), _all(b)
    if not one or not two:
        return None
    if {n.whole for n in one} & {n.whole for n in two}:
        return SAME
    if {x for n in one for x in n.sure} & {x for n in two for x in n.sure}:
        return LISTED
    one, two = ({x for n in ns for x in n.sure | n.maybe} for ns in (one, two))
    if one & two:
        return MAYBE
    for x, y in ((one, two), (two, one)):
        for t in x:
            m = _TAILED.fullmatch(t)
            if m and m.group(1) in y and not any(t in names and m.group(1) in names for names in apart):
                return TAIL
    return None


def same(a: Tags, b: Tags) -> bool:
    return relation(a, b) == SAME


def may_be(a: Tags, b: Tags, *apart: Iterable[str]) -> bool:
    return relation(a, b, *apart) is not None


def split(joined: Any) -> List[str]:
    return [t for t in re.split(r"/(?=[A-Za-z]+[-. ]?[0-9A-Za-z])", str(joined or "")) if t]


def letters(tag: Any) -> str:
    return of(tag).letters


def family(tag: Any) -> Tuple[str, Set[int]]:
    """V-13-17 -> ("V", {13, ..., 17}); ("V", {13}) of V-13. A number with a letter more is none of them."""
    n = of(tag)
    got = {m.group(1) for x in n.sure | n.maybe for m in [re.fullmatch(rf"{re.escape(n.letters)}-(\d+)", x)] if m}
    return n.letters, {int(x) for x in got}


def printed(tag: Any) -> Set[str]:
    """The risers whose own number stands in the tag: of a range its two ends, of a list all of it."""
    n = of(tag)
    said = {int(x) for x in re.findall(r"\d+", n.whole)}
    return {x for x in n.sure | n.maybe if n.maybe and x != n.whole and int((re.findall(r"\d+", x) or [-1])[0]) in said} or set(n.sure)


class Spelled:
    """One spelling for each riser: that of the first tag of it that was seen."""

    def __init__(self, tags: Iterable[Any] = ()):
        self._as: Dict[str, str] = {}
        for t in tags:
            self(t)

    def __call__(self, tag: Any) -> Any:
        return self._as.setdefault(number(tag), str(tag)) if tag else tag


__all__ = ["SAME", "LISTED", "MAYBE", "TAIL", "Named", "Spelled", "family", "letters", "may_be", "members", "number", "of", "printed", "relation", "same", "split", "sure"]
