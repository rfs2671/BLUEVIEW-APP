"""WHICH RISERS A PRINTED TAG NAMES, AND WHETHER TWO TAGS ARE ONE RISER. The only place that opens a riser's tag.

THE GRAMMAR IS CLOSED. A tag names risers SURELY only where the whole of it is one of these, each of which can be read in one way:
    one riser          "P-1", "P 01", "P-1A", "P-13.A", "P-1.2", "P-A"
    a plain list       "P 1,4", "P-1/4", "P 1 & 4", "P-1/P-4", "P-1A,1B": every number whole, and a letter or a decimal at each of them or at none
    a spelled range    "P-1 THRU 4", "P-1 TO 4", going up
Everything else names risers PERHAPS, in every way it can be read: "P-1-4" and "P-4-1" are a range on one set and a name of their own on another, "P-1A/B" is 1A and 1B or 1A and B. Where
the ways cannot be counted out it may be any riser of its letters, and of its number when it prints one number only (`open`). What a tag names perhaps is never proof: it is a doubt.

    of(tag)                    Named: `whole` (the tag as it is known again: P-01, P 1 and P-1 are one), `sure` (the risers it names), `maybe` (those it may name), `open` (see above)
    relation(a, b, apart)      SAME, LISTED, MAYBE, TAIL or None: how two tags (or two lots of them) go together
    same(a, b)                 they are one tag: what a proof, a size or a pair of floors may rest on. A list is the pipe its risers run together into, and no proof of any one of them
    surely(a, b)               one tag, or one is a list that surely names the other's riser
    may_be(a, b, apart)        they may be one riser: what a doubt or a sign against something rests on
    number(tag), sure(tags)    the key a tag is looked up by; the risers that are surely named by any of several tags, and the tags themselves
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
_TAILED = re.compile(r"(.+-\d+)(?:-[A-Z]+|\.\d+)")
#: one riser: its letters, and a number with one letter or a decimal, or one letter alone
_LETTERS, _SEP = r"(?P<l>[A-Z]{1,6})", r"(?:\. |[-. ])"
_NUMBER = r"(?P<n>\d{1,4})(?:[-. ]?(?P<t>[A-Z])|\.(?P<d>\d{1,2}))?"
_FULL = re.compile(rf"{_LETTERS}(?:{_SEP}?{_NUMBER}|{_SEP}(?P<a>[A-Z]))")
_SHORT = re.compile(_NUMBER)
_SPELLED_RANGE = re.compile(rf"{_LETTERS}{_SEP}?(?P<lo>\d{{1,4}}) ?(?:THRU|TO) ?(?:(?P=l){_SEP}?)?(?P<hi>\d{{1,4}})")
_DASHED = re.compile(rf"{_LETTERS}{_SEP}?(?P<lo>\d{{1,4}})-(?P<hi>\d{{1,4}})")
#: what is printed beside a tag and is no part of it
_ASIDE = re.compile(r"\((?:TYP|TYPICAL|EXISTING|EXIST|EXTG|EX|NEW)\.?\)|#(?= ?\d)|\bNO\.? ?(?=\d)")
_JOINS = {"THRU", "TO", "AND", "NO", "TYP"}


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
    open: FrozenSet[Tuple[str, str]] = frozenset()           # {(letters, number)}: any riser of them; "" is any


_NOTHING = Named("", frozenset(), frozenset(), "")
_key = lambda a, k: f"{a}-{k}" if a else k                                                                    # noqa: E731


def _one(m: "re.Match") -> str:
    """The number of a riser as it is known again: 01 -> 1, 1A, 1.A and 1-A -> 1-A, 1.02 -> 1.2."""
    g = m.groupdict()
    if g.get("a"):
        return g["a"]
    return str(int(g["n"])) + (f"-{g['t']}" if g.get("t") else f".{int(g['d'])}" if g.get("d") else "")


def _list(t: str) -> Optional[List[Tuple[str, str]]]:
    """[(letters, number)] of a tag that is one riser or a plain list, and can be read in no other way; else None."""
    out: List[Tuple[str, str]] = []
    shape = None                                             # what stands after the numbers of this group: a letter, a decimal or nothing
    for p in t.split(","):
        full = _FULL.fullmatch(p.strip())
        short = None if full or not out else _SHORT.fullmatch(p.strip())
        m = full or short
        if not m:
            return None
        its = tuple(bool(m.groupdict().get(k)) for k in ("t", "d", "a"))
        if short and its != shape:                           # 1A/4: 4, or 4A; A/1: what the 1 belongs to is not known
            return None
        out.append((m.group("l") if full else out[-1][0], _one(m)))
        shape = its
    return out if len(set(out)) == len(out) else None


@functools.lru_cache(maxsize=8192)
def _of(tag: str) -> Named:
    t = re.sub(r"[\u2010-\u2015\u2212]", "-", tag.upper())
    t = re.sub(r"\s*([-,&/+;])\s*", r"\1", re.sub(r"\bAND\b", ",", re.sub(r"\s+", " ", _ASIDE.sub(" ", t))))
    t = re.sub(r"\s+", " ", re.sub(r"[&/+;]", ",", t)).strip()
    if not re.search(r"[A-Z0-9]", t):
        return _NOTHING
    got = _list(t)
    if got:
        a = got[0][0]
        return Named(",".join([_key(a, got[0][1])] + [k if b == a else _key(b, k) for b, k in got[1:]]), frozenset(_key(b, k) for b, k in got), frozenset(), a)
    m = _SPELLED_RANGE.fullmatch(t)
    if m and 0 < int(m.group("hi")) - int(m.group("lo")) <= MOST:
        a, lo, hi = m.group("l"), int(m.group("lo")), int(m.group("hi"))
        return Named(f"{a}-{lo} TO {hi}", frozenset(f"{a}-{n}" for n in range(lo, hi + 1)), frozenset(), a)
    return _perhaps(t)


def _perhaps(t: str) -> Named:
    """Everything a tag may name that is not one of the forms of the closed grammar."""
    first = re.match(r"[A-Z]+", t)
    lets = list(dict.fromkeys([*([first.group()] if first else []), *re.findall(r"([A-Z]+)[-. ]*(?=\d)", t)]))
    a = lets[0] if lets else ""
    lead = lambda x: re.sub(r"\d+", lambda n: str(int(n.group())), x)                                         # noqa: E731
    m = _DASHED.fullmatch(t)
    if m and abs(int(m.group("hi")) - int(m.group("lo"))) <= MOST:       # a name of its own, or a range: nothing else
        lo, hi = sorted((int(m.group("lo")), int(m.group("hi"))))
        whole = f"{a}-{int(m.group('lo'))}-{int(m.group('hi'))}"
        return Named(whole, frozenset(), frozenset([whole, *(f"{a}-{n}" for n in range(lo, hi + 1))]), a)
    nums = list(dict.fromkeys(int(n) for n in re.findall(r"\d+", t)))
    tails = ["", *dict.fromkeys([f"-{x}" for x in re.findall(r"(?<=[\d\-., ])([A-Z])(?![A-Z])", t)] + [f".{int(d)}" for d in re.findall(r"\.(\d+)", t)])]
    span = {n for lo, hi in re.findall(r"(\d+) ?(?:-|TO|THRU) ?(?=(\d+))", t) if 0 < abs(int(hi) - int(lo)) <= MOST for n in range(*sorted((int(lo), int(hi))))}
    alone = re.findall(r"(?<![A-Z])([A-Z])(?![A-Z])", t[len(first.group()) if first else 0:])
    may = {_key(b, f"{n}{x}") for b in lets or [""] for n in (*nums, *span) for x in tails} | {_key(b, x) for b in lets for x in alone} | (set() if nums else {_key(a, lead(t[len(a):].strip(" .-,")))} if t != a else {a, f"{a[:-1]}-{a[-1]}"[a[1:] == "":]})
    whole = lead(re.sub(rf"^{re.escape(a)}[-. ]*(?=\d)", f"{a}-", t) if a else t)
    # the number is without letters of its own, or the one that stands first in the tag is: whose it is, is not known
    nobody = not lets or lets[0] in _JOINS or bool(re.match(r"\d", t))
    return Named(whole, frozenset(), frozenset(may), a, frozenset((b, str(nums[0]) if len(nums) == 1 else "") for b in [*lets, *([""] if nobody else [])]))


def of(tag: Any) -> Named:
    return _of("" if tag is None else str(tag))


def number(tag: Any) -> str:
    """A riser's number as it is known again: P-01, P 1 and P-1 are one; "" of no tag."""
    return of(tag).whole


Tags = Union[None, str, Iterable[Any]]


def _all(tags: Tags) -> List[Named]:
    return [n for n in map(of, [tags] if isinstance(tags, str) or tags is None else tags) if n.whole]


def sure(tags: Tags) -> Set[str]:
    """Every riser that is surely named by one of the tags, and each tag as it is known again."""
    return {x for n in _all(tags) for x in (n.whole, *n.sure)}


def _opens(one: Iterable[Named], two: Iterable[Named]) -> bool:
    """Whether a tag among `one` that may be any riser of its letters may be one that `two` names."""
    for letters_, n in {o for x in one for o in x.open}:
        for y in two:
            for name in y.sure | y.maybe:
                b, _dash, k = name.partition("-") if re.match(r"[A-Z]", name) else ("", "", name)
                if letters_ in ("", b) and (not n or re.match(rf"{n}(?!\d)", k)):
                    return True
            if any("" in (letters_, b) or letters_ == b for b, k in y.open if not n or not k or n == k):
                return True
    return False


def relation(a: Tags, b: Tags, *apart: Iterable[str]) -> Optional[str]:
    """How two tags, or two lots of them, go together: SAME (one tag), LISTED (one is a list that surely names the other's riser), MAYBE (an unsure tag among them may name the other's),
    TAIL (P-1A beside P-1), None. Each of `apart`: the numbers (`sure`) of one drawing. Where one of them prints both names with a tag each, a letter more is another riser; that one
    drawing says P-1 and another P-1A tells nothing."""
    one, two = _all(a), _all(b)
    if not one or not two:
        return None
    if {n.whole for n in one} & {n.whole for n in two}:
        return SAME
    if {x for n in one for x in n.sure} & {x for n in two for x in n.sure}:
        return LISTED
    x1, x2 = ({x for n in ns for x in n.sure | n.maybe} for ns in (one, two))
    if x1 & x2 or _opens(one, two) or _opens(two, one):
        return MAYBE
    for x, y in ((x1, x2), (x2, x1)):
        for t in x:
            m = _TAILED.fullmatch(t)
            if m and m.group(1) in y and not any(t in names and m.group(1) in names for names in apart):
                return TAIL
    return None


def same(a: Tags, b: Tags) -> bool:
    return relation(a, b) == SAME


def surely(a: Tags, b: Tags) -> bool:
    return relation(a, b) in (SAME, LISTED)


def may_be(a: Tags, b: Tags, *apart: Iterable[str]) -> bool:
    return relation(a, b, *apart) is not None


def split(joined: Any) -> List[str]:
    return [t for t in re.split(r"/(?=[A-Za-z]+[-. ]?[0-9A-Za-z])", str(joined or "")) if t]


def letters(tag: Any) -> str:
    return of(tag).letters


def family(tag: Any) -> Tuple[str, Set[int]]:
    """V-13-17 -> ("V", {13, ..., 17}); ("V", {13}) of V-13. A number with a letter more is none of them, and a tag that may be anybody's has none."""
    n = of(tag)
    got = {m.group(1) for x in n.sure | n.maybe for m in [re.fullmatch(rf"{re.escape(n.letters)}-(\d+)", x)] if m} if not n.open else set()
    return n.letters, {int(x) for x in got}


def printed(tag: Any) -> Set[str]:
    """The risers whose own number stands in the tag: of a range its two ends, of a list all of it; the tag itself where it may be anybody's."""
    n = of(tag)
    if n.sure or n.open:
        return set(n.sure) or {n.whole}
    return {f"{n.letters}-{x}" for x in re.findall(r"\d+", n.whole)} or ({n.whole} if n.whole else set())


class Spelled:
    """One spelling for each riser: that of the first tag of it that was seen."""

    def __init__(self, tags: Iterable[Any] = ()):
        self._as: Dict[str, str] = {}
        for t in tags:
            self(t)

    def __call__(self, tag: Any) -> Any:
        return self._as.setdefault(number(tag), str(tag)) if tag else tag


__all__ = ["SAME", "LISTED", "MAYBE", "TAIL", "Named", "Spelled", "family", "letters", "may_be", "members", "number", "of", "printed", "relation", "same", "split", "sure", "surely"]
