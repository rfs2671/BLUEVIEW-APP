"""A PIPE THAT DROPS TO ITS FIXTURE AND ENDS THERE: one answer for the sleeves, the takeoff, the clash check and the 3D view.

HW DROP or CW DROP beside a riser: the pipe runs in the ceiling of that floor and drops inside the wall to the fixture. It ends there and needs no hole in the
slab. DN is a pipe that goes on through the slab. Some notes say DROP of a pipe that does go on. So a drop is one of four things:
  "through"   another drawing shows it going on: the plan of the floor below has a pipe of that service going UP at the same riser (by its tag, or its place), or a
              riser diagram takes it through the line of this floor. It has its hole, and the engineer is told of the label;
  "ends"      a riser diagram ends it on this floor, or the plan of the floor below was read whole and draws nothing of it there (water only). No hole;
  "called"    a plain water drop, and no riser diagram was found that shows its end. No hole, and it stands in the list to be checked;
  "open"      everything else: its hole stays as it was and is marked to confirm. A note that says any more than a plain drop (`plain`: only words that are
              known), a gas drop no diagram ends, a riser whose diagram is there and could not be read, and every drop of a reading that was made before the
              riser diagrams were kept with it.
Only water and gas come to a fixture from above. The DROP of a drain runs from the fixture down, through the slab, and is left as it was.

    settle(S)  -> the rows of the set take the answer with them: "drops_end" (the lines without a hole: lib.plan_sleeve_sizes reads no way in them), "drops_said"
                  ({line: the words for it}) and "drops_open" ({line: why its hole is to be confirmed}). Returns every drop, with what was looked at.

Pure: a set of rows in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_sleeve_sizes as Z
from lib.plan_sleeve_tails import FIXTURES, tail

#: what comes to its fixtures from the ceiling
SUPPLY = ("cold water", "hot water", "hot water return", "gas")
_DROP = re.compile(r"\bDROPS?\b")
GAS = "gas"
#: what a drop without a hole is called
NO_HOLE = ("ends", "called")
#: the plan of the ground under the lowest slab, as lib.plan_stacks names it
BELOW_SLAB = "BELOW_SLAB"
#: every word a plain drop is made of: its size, what it carries, DROP, a fixture it goes to, a count, TYP.
_SIZE = r"(?:(?:\d{1,2}\s*[-\s]\s*)?\d{1,2}/\d{1,2}|\d{1,2})\s*(?:\"|''|IN\b\.?|INCH(?:ES)?\b)\s*[\u00d8\u00f8\u03a6]?"
_CARRIES = r"(?:" + "|".join(sorted((r"\.?\s?".join(w) for w in Z._SERVICE), key=len, reverse=True)) + r")\b\.?"
_AND = r"\s*(?:&|/|\+|,|\bAND\b)\s*"
_FIXTURE = (r"(?:THE\s+)?(?:KITCHEN SINKS?|WATER CLOSETS?|WASHING MACHINES?|CLOTHES WASHERS?|HOSE BIBB?S?|ICE MAKERS?|(?:MOP|SERVICE|SLOP|UTILITY|LAUNDRY|BAR|HAND) SINKS?|BATH TUBS?|"
            + "|".join(sorted((r"\.?".join(w) + r"\.?" if len(w) < 4 else w for w in FIXTURES - {"BATH", "LAUNDRY", "CLOSET", "MOP", "SLOP", "FIX"}), key=len, reverse=True)) + r")(?![A-Z])\.?")
_COUNT = r"\(\d{1,2}\)"
_TYP = r"\(?\s*TYP(?:ICAL|\b)\.?(?:\s*(?:(?:OF|FOR)\s*)?\(?\d{1,2}\)?)?\s*\)?"
_PIPES = rf"(?:{_SIZE}\s*)?{_CARRIES}(?:{_AND}(?:{_SIZE}\s*)?{_CARRIES})*"
_PLAIN = re.compile(rf"[-\u2013\s]*(?:{_COUNT}\s*)?(?:(?:{_PIPES}|{_SIZE})\s*)?(?:{_SIZE}\s*)?DROPS?\b\.?(?:\s*(?:(?:DN|DOWN)\.?\s+)?TO\s+{_FIXTURE}(?:{_AND}{_FIXTURE})*)?(?:\s*{_COUNT})?(?:\s*{_TYP})?[\s.]*")
#: a line of the note for another pipe, or for a size alone
_ONE_WAY = r"(?:UP|DN|DOWN|RISE|VTR|(?:FROM|TO)\s+(?:ABOVE|BELOW)|THRU\s+ROOF)\b\.?"
_OTHER = re.compile(rf"[-\u2013\s]*(?:{_COUNT}\s*)?{_PIPES}\s*(?:RISERS?\b|STACKS?\b)?\s*(?:{_ONE_WAY}(?:(?:{_AND}|\s+){_ONE_WAY})*)?(?:\s*{_TYP})?[\s.]*")
_BESIDE = re.compile(rf"[-\u2013\s]*(?:{_SIZE}|{_TYP})[\s.]*")
#: "CW & HW DROP": two pipes on one line, that go the same way
_TWO = re.compile(r"^\s*([A-Z]{1,5})\s*(?:&|/|\+|\bAND\b)\s*([A-Z]{1,5})\s+((?:UP|DN|DOWN|RISE|DROP)\b.*)$")
#: "(2) HW DROP": so many of one pipe
_MANY = re.compile(r"^\s*\((\d)\)\s*(\S.*)$")


def apart(row: Dict[str, Any]) -> Dict[str, Any]:
    """A row of circles whose note names two pipes on one line, with a line for each: only when it then has as many lines as the row has circles."""
    n, ls = int(row.get("row_size") or 0), row.get("note_lines")
    if row.get("record_type") != "stack" or n < 2 or not ls or len(ls) >= n:
        return row
    out = _one_each(ls)
    return dict(row, note_lines=out, note_printed=[str(x) for x in ls]) if len(out) == n else row


def pipes_named(ls: Sequence[str]) -> int:
    """How many pipes the lines of a note name."""
    return len(_one_each(ls))


def _one_each(ls: Sequence[str]) -> List[str]:
    out: List[str] = []
    for t in map(str, ls):
        two, many = _TWO.match(t.upper()), _MANY.match(t)
        if two and all((Z.parse_line(f"{w} {two.group(3)}") or {}).get("service") for w in two.groups()[:2]):
            out += [f"{w} {two.group(3)}" for w in two.groups()[:2]]
        else:
            out += [many.group(2)] * int(many.group(1)) if many and int(many.group(1)) > 0 else [t]
    return out


def lines_of(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """[(the line as it is known again, the service)]: the lines of a note that say DROP of a water or gas pipe, whatever else they say."""
    out = []
    for p in Z.note_lines({k: v for k, v in row.items() if k != "drops_end"}):
        sv = p["service"] or row.get("tag_system")
        if sv in SUPPLY and Z.DOWN in p["ways"] and _DROP.search(p["text"]):
            out.append((p["text"], sv))
    return list(dict.fromkeys(out))


def note_of(row: Dict[str, Any]) -> List[str]:
    """Every line printed beside the tag, read or not."""
    sides = [str(x) for _s, ls in sorted((row.get("note_strokes") or {}).items()) for x in ls or ()]
    return [t for t in [*sides, *map(str, row.get("note_printed") or row.get("note_lines") or ())] if t.strip()]


def plain(row: Dict[str, Any]) -> bool:
    """Whether the note says nothing but a drop: every one of its lines is a plain drop, or the line of another pipe, in known words only. A line of a second
    pipe of the same service stands for a pipe of its own only where a circle is drawn for each."""
    ls = [Z._plain(t) for t in note_of(row)]
    drops = [t for t in ls if _PLAIN.fullmatch(t)]
    others = [t for t in ls if t not in drops and _OTHER.fullmatch(t)]
    if not drops or any(t not in drops and t not in others and not _BESIDE.fullmatch(t) for t in ls):
        return False
    of = lambda ts: {p["service"] for t in ts for p in [Z.parse_line(t) or Z.group_line(t)] if p}                      # noqa: E731
    ocr = re.findall(r"[A-Z]{2,}", " ".join(str(v) for v in (row.get("note_ocr") or {}).values() if v).upper())
    known = set(re.findall(r"[A-Z]{2,}", " ".join(ls)))
    if any(w in _GOES_ON and w not in known for w in ocr):                       # the letters' other reading has a word of a pipe that goes on
        return False
    return not of(drops) & of(others) or int(row.get("row_size") or 1) >= len(drops) + len(others)


_GOES_ON = frozenset("DN DOWN BELOW THRU THROUGH CONT CONTINUE CONTINUED CONTINUES CELLAR BASEMENT SLAB SEE FLOOR FLR FL".split())


def _up(row: Dict[str, Any], service: str) -> Optional[str]:
    """The line of a note that sends a pipe of this service up."""
    return next((p["text"] for p in Z.note_lines(row) if Z.UP in p["ways"] and (p["service"] or row.get("tag_system")) == service), None)


def together(said: Sequence[str]) -> List[str]:
    """What is said of more drops of one note, once where it is the same for them: "CW DROP and HW DROP on P-1: called a drop ..."."""
    by: Dict[str, List[str]] = defaultdict(list)
    for t in dict.fromkeys(said):
        line, _on, rest = t.partition(" on ")
        by[rest].append(line)
    return [f"{_and(ls)} on {rest}" for rest, ls in by.items()]


class Diagrams:
    """What the riser diagrams of a set draw of a pipe at a floor's line."""

    def __init__(self, readings: Optional[Sequence[dict]]):
        self.by: Dict[Tuple[str, str], List[Tuple[str, dict]]] = defaultdict(list)
        self.bare: List[Tuple[str, List[str], List[str]]] = []
        self.unread: Dict[str, List[Tuple[str, List[str], List[str]]]] = defaultdict(list)            # a diagram prints the riser's number, and its pipe there was not read
        for r in readings or ():
            for d in r.get("diagrams") or ():
                for q in d.get("risers") or ():
                    if q.get("service"):
                        self.by[(str(q["tag"]), q["service"])].append((str(r.get("sheet")), q))
                    else:
                        self.unread[str(q["tag"])].append((str(r.get("sheet")), list(d.get("services") or ()), list(d.get("floors") or ())))
                if not d.get("risers"):
                    self.bare.append((str(r.get("sheet")), list(d.get("services") or ()), list(d.get("floors") or ())))

    def stops(self, tag: Optional[str], service: str, floor: str) -> List[Tuple[str, str]]:
        """[(sheet, "above" | "at" the floor's line)] when every diagram that draws this pipe at this floor ends it here."""
        here = [(s, q) for s, q in self.by.get((str(tag), service), ()) if floor in (q.get("lines") or {})]
        got = [(s, e["how"]) for s, q in here for e in q.get("stops") or () if e["floor"] == floor and e["how"] != "one"]
        return got if got and len(got) == len(here) else []

    def one_stops(self, tag: Optional[str], service: str, floor: str) -> bool:
        """Whether a diagram ends one of the pipes it draws side by side under this tag here, and takes another on, without telling which is this one."""
        return any(e["floor"] == floor and e["how"] == "one" for _s, q in self.by.get((str(tag), service), ()) for e in q.get("stops") or ())

    def passes(self, tag: Optional[str], service: str, floor: str) -> List[str]:
        return [] if self.stops(tag, service, floor) else sorted({s for s, q in self.by.get((str(tag), service), ()) if floor in (q.get("passes") or ())})

    def none_for(self, tags: Sequence[str], service: str, floor: str) -> str:
        """Why no diagram answers for a pipe: none was found for it, or the one that draws it does not show its end here."""
        drawn = sorted({s for t in tags for s, _q in self.by.get((str(t), service), ())})
        bare = self.without_numbers(service, floor)
        if drawn:
            return f"riser diagram {_and(drawn)} does not show where it ends"
        return "no riser diagram was found for it" + (f" ({_and(bare)} print{'' if len(bare) > 1 else 's'} no riser numbers)" if bare else "")

    def not_read(self, tags: Sequence[str], service: str, floor: str) -> List[str]:
        """The diagrams of this service that print the riser's number, and whose pipe there the app could not read."""
        return sorted({s for t in tags for s, sv, fl in self.unread.get(str(t), ()) if service in sv and floor in fl})

    def without_numbers(self, service: str, floor: str) -> List[str]:
        return sorted({s for s, sv, fl in self.bare if service in sv and floor in fl})


def _below(S, floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Optional[Dict[str, Any]]:
    """What the plan of the floor below draws going up at this riser: {"sheet", "line", "by": "tag" | "place"}."""
    low = S.below(floor)
    if not low:
        return None
    found = []
    for q in S.marks.get(low, ()):
        line = next((t for r in q.rows for t in [_up(r, service)] if t), None) if q.rows and (q.service in (None, service)) else None
        if not line:
            continue
        if tags & set(tag_of(q)):
            found.append({"sheet": q.sheet, "line": line, "by": "tag"})
            continue
        if tags and tag_of(q):                                # both are named, and not alike: another riser
            continue
        ppi = S.scales.get(str(mates[0].page)) if mates else None
        sh = S.shift(mates[0].page, q.page) if ppi and q.page else None
        if sh and min(math.dist(m.at, (q.at[0] - sh["dx"], q.at[1] - sh["dy"])) for m in mates) <= (reach_in + sh["err_in"]) * ppi:
            found.append({"sheet": q.sheet, "line": line, "by": "place"})
    for x in S.loose.get(low, ()):
        r = x["row"]
        if r.get("record_type") == "stack" and r.get("tag_id") in tags and (line := _up(r, service)):
            found.append({"sheet": r.get("plumbing_sheet"), "line": line, "by": "tag"})
    return min(found, key=lambda f: f["by"] != "tag", default=None)


def _nothing_below(S, floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Optional[str]:
    """The sheets of the floor below, when they were read whole, draw the pipes of water, and draw nothing at this riser or at its place that could be this pipe."""
    low = S.below(floor)
    sheets = S.sheets.get(low) if low and low != BELOW_SLAB else None
    if not sheets or not mates or any(sh["why_not"] or pid not in S.looked.get(low, ()) for pid, sh in sheets.items()):
        return None
    alike = {service} | ({"hot water", "hot water return"} if service.startswith("hot water") else set())
    may_be = lambda sv, group: not alike.isdisjoint(group or ()) or not group and (sv is None or sv in alike)          # noqa: E731
    marks = S.marks.get(low, ())
    if not any(m.service in SUPPLY[:3] or set(m.group or ()) & set(SUPPLY[:3]) for m in marks):
        return None

    def near(page, at):
        for m in mates:
            ppi, sh = S.scales.get(str(m.page)), S.shift(m.page, page) if page else None
            if not ppi or not sh or not at:
                return None
            if math.dist(m.at, (at[0] - sh["dx"], at[1] - sh["dy"])) <= (reach_in + sh["err_in"]) * ppi:
                return True
        return False
    for q in marks:
        if may_be(q.service, q.group) and (tags & set(tag_of(q)) or near(q.page, q.at) is not False):
            return None
    for x in S.loose.get(low, ()):
        r = x["row"]
        if may_be(x.get("service") or r.get("tag_system"), r.get("group_systems")) and (not r.get("tag_id") or r["tag_id"] in tags) \
                and not (x.get("at_arch") and near(_arch_page(r), x["at_arch"]) is False):
            return None
    return _and(sorted({str(sh["sheet"]) for sh in sheets.values()}))


def _arch_page(row: Dict[str, Any]) -> Optional[str]:
    v = row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id")
    return str(v) if v else None


def _judged(x: Dict[str, Any], row: Dict[str, Any], D: "Diagrams", kept: bool, below: Callable[[], Optional[str]]) -> Dict[str, Any]:
    """{"state", "said"}: the one rule (see the head of this file). `kept`: whether the reading opened the riser diagrams. `below()`: _nothing_below."""
    sheet, line = x["sheet"], x["line"]
    if x["shown"]["plan"] or x["shown"]["diagrams"]:
        return {"state": "through", "said": None}
    if not x["plain"]:
        return {"state": "open", "said": f"the note on {sheet} says \"{' / '.join(note_of(row)[:6])}\": more than a plain drop to a fixture, so whether the pipe ends on this floor or goes on through the slab is not certain"}
    if x["stops"]:
        return {"state": "ends", "said": f"{line} on {sheet}: ends at the fixture, so no hole; riser diagram {_and(x['stops'])} ends it on this floor"}
    if not kept and (tail(line) or ("",))[0] == "fixture":                        # such a note named its fixture before there was a rule for drops: as it was
        return {"state": "as_before", "said": None}
    if not kept:
        return {"state": "open", "said": f"{line} on {sheet}: called a drop on the plan, and the riser diagrams were not kept with this reading: whether it ends at the fixture is not known"}
    unread = D.not_read(x["tags"], x["service"], x["floor"])
    if unread:                                                                    # the diagram decides, and it is there: nothing is taken away before it was read
        return {"state": "open", "unread": unread, "said": f"{line} on {sheet}: called a drop on the plan. Riser diagram {_and(unread)} shows this riser, and the app could not read its pipe there: look at it, whether the pipe ends on this floor or goes on"}
    none = D.none_for(x["tags"], x["service"], x["floor"])
    if x["service"] == GAS:
        return {"state": "open", "said": f"{line} on {sheet}: a gas pipe called a drop on the plan; {none}, so whether it ends on this floor is not known"}
    low = below()
    if low:
        return {"state": "ends", "said": f"{line} on {sheet}: ends at the fixture, so no hole; {low}, the floor below, draws no {x['service']} pipe there"}
    return {"state": "called", "said": f"{line} on {sheet}: called a drop on the plan; {none}, so check"}


def settle(S, readings: Optional[Sequence[dict]] = None, tag_of=None, reach_in: float = 6.0) -> List[Dict[str, Any]]:
    """Every DROP of the set S (lib.plan_sleeve_places._Set): [{"floor", "sheet", "page", "note_at", "tags", "service", "line", "plain", "state", "said", "shown",
    "stops", "no_numbers"}]. `readings`: lib.plan_riser_sizes.read of the riser sheets, None when the reading did not keep them. `tag_of(mark)`: the numbers a riser
    is known by."""
    D = Diagrams(readings)
    tag_of = tag_of or (lambda m: list(m.tags or ()) or ([m.read_tag] if getattr(m, "read_tag", None) else []))
    out: List[Dict[str, Any]] = []
    done: Dict[tuple, Dict[str, Any]] = {}

    def of_row(floor, r, mates, tags):
        k = (floor, str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or r.get("stack_at") or ()), tuple(sorted(tags)))
        if k not in done:
            ends, said_, called, open_ = [], {}, [], {}
            for line, sv in lines_of(r):
                low = _below(S, floor, mates, tags, sv, reach_in, tag_of)
                through = sorted({s for t in tags for s in D.passes(t, sv, floor)})
                x = {"floor": floor, "sheet": r.get("plumbing_sheet"), "page": str(r.get("plumbing_page_id")), "note_at": list(r.get("tag_at") or ()), "tags": sorted(tags), "service": sv, "line": line,
                     "plain": plain(r), "shown": {"plan": low, "diagrams": through}, "stops": sorted({s for t in tags for s, _h in D.stops(t, sv, floor)}),
                     "no_numbers": D.without_numbers(sv, floor), "at": [list(m.at) for m in mates if m.at]}
                x.update(_judged(x, r, D, readings is not None, lambda: _nothing_below(S, floor, mates, tags, sv, reach_in, tag_of)))
                out.append(x)
                if x["state"] in NO_HOLE:
                    ends.append(line)
                    said_[line] = x["said"]
                    called += [line] if x["state"] == "called" else []
                elif x["state"] == "open":
                    open_[line] = x["said"]
            done[k] = {**({"drops_end": ends, "drops_said": said_, "drops_called": called} if ends else {}), **({"drops_open": open_} if open_ else {})}
        return done[k]

    for floor, ms in S.marks.items():
        rows = defaultdict(list)
        for m in ms:
            for r in m.rows or ():
                rows[(str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))].append(m)
        for m in ms:
            if not any(lines_of(r) for r in m.rows or ()):
                continue
            m.rows = [dict(r, **of_row(floor, r, rows[(str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))] if r.get("tag_at") else [m], set(tag_of(m)))) for r in m.rows]
            if any(r.get("drops_end") for r in m.rows):
                ways = [Z.ways_of(r, m.service) for r in m.rows]
                m.ways = next((w for w in ways if w), None)
                if m.group:
                    m.some = Z.row_ways(m.rows[0])[1]
    for floor, xs in S.loose.items():
        for x in xs:
            r = x["row"]
            if r.get("record_type") == "stack" and lines_of(r):
                x["row"] = dict(r, **of_row(floor, r, [], {r["tag_id"]} if r.get("tag_id") else set()))
    return out


def floors_of(row: Dict[str, Any]) -> List[str]:
    """The floors a stored row of the pipe step is of, as the floors are named everywhere: "2", "cellar", "below_slab". The row itself has no level but the ground's: it
    says the floors of a typical plan it is for, and else its architect's plan is titled for its floor."""
    from lib import plan_sleeve_titles as N
    if row.get("level"):
        return [BELOW_SLAB] if row["level"] == BELOW_SLAB else [re.sub(r"^FLOOR_", "", str(row["level"])).lower()]
    of = row.get("floors") or row.get("typical_floors")
    return [re.sub(r"^FLOOR_", "", str(f)).lower() for f in of] if of else list(N.floor_keys((row.get("a_sheet") or {}).get("sheet_title")))


def _pure(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The drop a placed circle is by itself: a pipe of its own, whose whole note is one DROP."""
    one = row.get("record_type") == "stack" and row.get("footprint_arch") and row.get("tag_id")
    return lines_of(row) if one and only_drop(row) and plain(row) else []


def only_drop(row: Dict[str, Any]) -> Optional[str]:
    """The DROP line of a circle that stands alone, when no other line of its note says a way: a note of more pipes does not tell which of them the circle is."""
    ls = Z.note_lines({k: v for k, v in row.items() if k != "drops_end"})
    got = lines_of(row)
    return got[0][0] if len(got) == 1 and int(row.get("row_size") or 1) == 1 and all(p["text"] == got[0][0] or not p["ways"] for p in ls) else None


def stamp(rows: Sequence[Dict[str, Any]], risers: Any = None) -> List[Dict[str, Any]]:
    """The rows of the pipe step, with "drop" on a circle that is SHOWN to end at its fixture: {"line", "service", "why"}. The clash check and the 3D view go by it:
    such a pipe runs from the ceiling of its floor to the fixture, and through no slab. Shown on every floor the row is for: a riser diagram ends it there, or (water)
    the plan of the floor below has this riser, with a note that was read whole and names no pipe of this service. No diagram takes it through or shows it without being read, no plan sends it up.
    `risers()`: lib.plan_riser_sizes.read of the riser sheets, asked for only when a drop is there."""
    from lib import plan_floor_order as FO
    todo = [(i, r, d[0]) for i, r in enumerate(rows) for d in [_pure(r)] if d]
    if not todo:
        return list(rows)
    D = Diagrams(risers() if callable(risers) else risers)
    stacks = [(r, floors_of(r)) for r in rows if r.get("record_type") == "stack" and r.get("tag_id")]
    out = list(rows)
    for i, r, (line, sv) in todo:
        tr, own, by = r.get("track"), floors_of(r), []
        order = FO.ordered([k for k in {f for q, fs in stacks if q.get("track") == tr for f in fs} if k != BELOW_SLAB])
        for f in own:
            n = order.index(f) if f in order else 0
            low = order[n - 1] if n and all(FO.placed(k) for k in order) and not (f.isdigit() and order[n - 1].isdigit() and int(f) - int(order[n - 1]) != 1) else None
            under = [q for q, fs in stacks if low and q.get("track") == tr and low in fs and q["tag_id"] == r["tag_id"]]
            ends = sorted({s for s, _h in D.stops(r["tag_id"], sv, f)})
            if D.passes(r["tag_id"], sv, f) or any(_up(q, sv) for q in under):
                break
            if ends:
                by.append(f"riser diagram {_and(ends)} ends it on this floor")
            elif sv != GAS and under and not D.not_read([r["tag_id"]], sv, f) and not any(_may_name(q, sv) for q in under):
                by.append(f"{under[0].get('plumbing_sheet')}, the floor below, has no {sv} pipe at this riser")
            else:
                break
        if own and len(by) == len(own):
            out[i] = dict(r, drop={"line": line, "service": sv, "why": f"{r.get('plumbing_sheet')} says \"{line}\", and {' and '.join(dict.fromkeys(by))}: it comes down from the ceiling and ends at the fixture"})
    return out


def _may_name(row: Dict[str, Any], service: str) -> bool:
    """Whether the note of a riser names a pipe of this service, or was not read whole."""
    ls = [Z._plain(t) for t in note_of(row)]
    ps = [Z.parse_line(t) or Z.group_line(t) for t in ls if not _BESIDE.fullmatch(t)]
    alike = {service} | ({"hot water", "hot water return"} if service.startswith("hot water") else set())
    return not ps or any(p is None or not p["service"] or alike & {p["service"], *(p.get("also") or ())} for p in ps) or any(not _OTHER.fullmatch(t) and not _PLAIN.fullmatch(t) for t in ls if not _BESIDE.fullmatch(t))


def mislabeled(x: Dict[str, Any]) -> str:
    """What is said to the engineer of a drop that goes on through the slab."""
    low, dia = x["shown"]["plan"], x["shown"]["diagrams"]
    at = f" at {'/'.join(x['tags'])}" if x["tags"] else ""
    by = [f"{low['sheet']}, the floor below, says \"{low['line']}\" {'at the same riser' if low['by'] == 'tag' else 'at the same place'}"] if low else []
    by += [f"{' and '.join(dia)} draw{'' if len(dia) > 1 else 's'} it through this floor"] if dia else []
    bare = [s for s in x["no_numbers"] if s not in dia]
    return (f"{x['sheet']} says \"{x['line']}\"{at}, and a drop ends at its fixture. But {', and '.join(by)}: the pipe goes through this slab, and the note should say DN"
            + (f". {' and '.join(bare)} print{'' if len(bare) > 1 else 's'} no riser numbers, so {'they' if len(bare) > 1 else 'it'} could not be matched to this riser" if bare else ""))


def _and(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _key(tag: str) -> tuple:
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", str(tag)))


def ended(D: "Diagrams", tags: Sequence[str], service: Optional[str], floor: str) -> Optional[Dict[str, Any]]:
    """{"tag", "sheets", "how"} when the riser diagrams end this pipe on this floor."""
    for t in tags or ():
        got = D.stops(t, service, floor) if service else []
        if got:
            return {"tag": t, "sheets": sorted({s for s, _h in got}), "how": "at" if any(h == "at" for _s, h in got) else "above"}
    return None


def ended_words(e: Dict[str, Any], service: str, plans: Sequence[str]) -> str:
    """The doubt at a hole the plans show and a riser diagram does not."""
    where = "at this floor's line" if e["how"] == "at" else "above this floor's line"
    return f"{_and(plans)} show{'s' if len(plans) == 1 else ''} this {service} pipe going through the slab, and riser diagram {_and(e['sheets'])} ends it {where}"


def for_the_engineer(drops: Sequence[dict], D: "Diagrams", sleeves: Sequence[dict], floor: str) -> List[Dict[str, Any]]:
    """[{"ids": the holes it is about, "kind", "text"}]: what the sheets say against one another about the pipes of a floor, one item for a service. No hole is dropped by it."""
    from lib import plan_sleeve_titles as N
    here = N.said(floor)
    out: List[Dict[str, Any]] = []
    by: Dict[str, List[dict]] = defaultdict(list)
    for s in sleeves:
        if s.get("ended"):
            by[s["service"]].append(s)
    for sv, ss in sorted(by.items()):
        plans = sorted({p for s in ss for p in (s["source"]["sheet"], s["source"].get("below_sheet")) if p})
        dia = sorted({x for s in ss for x in s["ended"]["sheets"]})
        tag = lambda how: sorted({s["ended"]["tag"] for s in ss if s["ended"]["how"] == how}, key=_key)       # noqa: E731
        over, at = tag("above"), tag("at")
        open_ = sorted({t for s in sleeves if str(s["service"]).startswith("one of ") and sv in str(s["service"]) for t in str(s.get("tag") or "").split("/") if t and t not in over + at and ended(D, [t], sv, floor)}, key=_key)
        name = f"Riser{'s' if len(over + at) > 1 else ''} {_and(sorted(over + at, key=_key))}"
        from_above = sv in SUPPLY and all(s["passes"]["basis"] == "both_floors" for s in ss)
        text = (f"{name}: the riser diagrams ({_and(dia)}) feed the {sv} from above and end it on the {here}; the plans ({_and(plans)}) feed it from below. Which is right? If the diagrams are, these risers need no hole in the {here} slab"
                if from_above else
                f"{name}: {_and(plans)} show{'s' if len(plans) == 1 else ''} the {sv} going through the {here} slab, and riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} end{'s' if len(dia) == 1 else ''} it "
                + (f"above the floor{f' (at {_and(at)} exactly at the floor line)' if at else ''}" if over else "exactly at the floor line") + f". Which is right? If the diagram is, these risers need no {sv} hole in the {here} slab")
        if open_:
            text += f". The same holds for {_and(open_)}, where the plan does not tell which pipe of the row is the {sv}"
        half = sorted({t for s in sleeves if s["service"] == sv for t in str(s.get("tag") or "").split("/") if t and D.one_stops(t, sv, floor)}, key=_key)
        if half:
            text += f". At {_and(half)} the diagram ends one of the pipes side by side here and takes the other on: which one is the {sv} could not be read"
        out.append({"ids": [s["id"] for s in ss], "kind": "diagram", "text": text})
    for x in drops:
        if x["state"] != "through" or not x["plain"] or x["floor"] != floor:
            continue
        near = [s for s in sleeves if s["source"]["sheet"] == x["sheet"] and (set(str(s.get("tag") or "").split("/")) & set(x["tags"]) or any(math.dist(s["at_pt"], p) <= 0.5 for p in x["at"]))]
        mine = [s for s in near if s["service"] == x["service"]] or [s for s in near if x["service"] in str(s["service"])]
        if mine:
            out.append({"ids": [s["id"] for s in mine], "kind": "label", "text": mislabeled(x)})
    return out + _unread_said(drops, sleeves, floor)


def _unread_said(drops: Sequence[dict], sleeves: Sequence[dict], floor: str) -> List[Dict[str, Any]]:
    """One item for the drops whose riser a diagram shows and could not be read at: the same words on every floor, with every riser and every floor of it."""
    from lib import plan_floor_order as FO
    from lib import plan_sleeve_titles as N
    by: Dict[tuple, List[dict]] = defaultdict(list)
    for x in drops:
        if x.get("unread"):
            by[(x["service"], tuple(x["unread"]))].append(x)
    out = []
    for (sv, dia), xs in sorted(by.items()):
        here = [x for x in xs if x["floor"] == floor]
        ids = [s["id"] for s in sleeves if any(s["source"]["sheet"] == x["sheet"] and set(str(s.get("tag") or "").split("/")) & set(x["tags"]) for x in here) and sv in str(s["service"])]
        if not ids:
            continue
        on: Dict[str, set] = defaultdict(set)
        for x in xs:
            on["/".join(x["tags"])].add(x["floor"])
        alike: Dict[tuple, List[str]] = defaultdict(list)
        for tag in sorted(on, key=_key):
            alike[tuple(FO.ordered(on[tag]))].append(tag)
        where = _and([f"{_and(tags)} ({_and(['the ' + N.said(f) for f in fs])})" for fs, tags in alike.items()])
        plans, words, many = sorted({str(x["sheet"]) for x in xs}), list(dict.fromkeys(f'"{x["line"]}"' for x in xs)), len(on) > 1
        out.append({"ids": ids, "kind": "diagram", "text":
                    f"{_and(plans)} say{'s' if len(plans) == 1 else ''} {_and(words)} at {'risers' if many else 'riser'} {where}; riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} show{'s' if len(dia) == 1 else ''} "
                    f"{'these risers' if many else 'this riser'}, but the app could not read where the {sv} ends. Does it go through the floor?"})
    return out


__all__ = ["settle", "stamp", "Diagrams", "ended", "ended_words", "for_the_engineer", "apart", "lines_of", "plain", "note_of", "floors_of", "mislabeled", "SUPPLY", "NO_HOLE"]
