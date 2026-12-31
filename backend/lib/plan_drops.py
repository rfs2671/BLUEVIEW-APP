"""A PIPE THAT DROPS TO ITS FIXTURE AND ENDS THERE: one answer for the sleeves, the takeoff, the clash check and the 3D view.

HW DROP or CW DROP beside a riser: the pipe runs in the ceiling of that floor and drops inside the wall to the fixture. It ends there and needs no hole in the
slab. DN is a pipe that goes on through the slab. Some notes say DROP of a pipe that does go on; then another drawing shows it:
  - the plan of the floor below, where the same riser (by its tag, or at the same place) has a pipe of that service going UP;
  - a riser diagram, where the pipe of that tag and service is drawn through the line of this floor.
Only water and gas come to a fixture from above. The DROP of a drain runs from the fixture down, through the slab, and is left as it was.

    settle(S)  -> the rows of the set take the answer with them: "drops_end" (the lines that end here: lib.plan_sleeve_sizes reads no way in them) and "drops_on"
                  (the lines whose pipe goes on, and what shows it). Returns every drop, with what was looked at.

Pure: a set of rows in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_sleeve_sizes as Z

#: what comes to its fixtures from the ceiling
SUPPLY = ("cold water", "hot water", "hot water return", "gas")
_DROP = re.compile(r"\bDROPS?\b")
#: words behind which a drop is said to go on
_ON = re.compile(r"\b(?:DN|DOWN|UP|BELOW|ABOVE|RISE)\b")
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
    """[(the line as it is known again, the service)]: the lines of a note that say DROP of a water or gas pipe, and nothing of where it goes on to."""
    out = []
    for p in Z.note_lines({k: v for k, v in row.items() if k != "drops_end"}):
        sv = p["service"] or row.get("tag_system")
        if sv in SUPPLY and tuple(p["ways"]) == (Z.DOWN,) and _DROP.search(p["text"]) and not _ON.search(p["text"]):
            out.append((p["text"], sv))
    return list(dict.fromkeys(out))


def _up(row: Dict[str, Any], service: str) -> Optional[str]:
    """The line of a note that sends a pipe of this service up."""
    return next((p["text"] for p in Z.note_lines(row) if Z.UP in p["ways"] and (p["service"] or row.get("tag_system")) == service), None)


class Diagrams:
    """What the riser diagrams of a set draw of a pipe at a floor's line."""

    def __init__(self, readings: Optional[Sequence[dict]]):
        self.by: Dict[Tuple[str, str], List[Tuple[str, dict]]] = defaultdict(list)
        self.bare: List[Tuple[str, List[str], List[str]]] = []
        for r in readings or ():
            for d in r.get("diagrams") or ():
                for q in d.get("risers") or ():
                    if q.get("service"):
                        self.by[(str(q["tag"]), q["service"])].append((str(r.get("sheet")), q))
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


def settle(S, readings: Optional[Sequence[dict]] = None, tag_of=None, reach_in: float = 6.0) -> List[Dict[str, Any]]:
    """Every DROP of the set S (lib.plan_sleeve_places._Set): [{"floor", "sheet", "page", "note_at", "tags", "service", "line", "ends", "shown", "stops", "no_numbers"}].
    `readings`: lib.plan_riser_sizes.read of the riser sheets. `tag_of(mark)`: the numbers a riser is known by."""
    D = Diagrams(readings)
    tag_of = tag_of or (lambda m: list(m.tags or ()) or ([m.read_tag] if getattr(m, "read_tag", None) else []))
    out: List[Dict[str, Any]] = []
    done: Dict[tuple, Dict[str, Any]] = {}

    def of_row(floor, r, mates, tags):
        k = (floor, str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or r.get("stack_at") or ()), tuple(sorted(tags)))
        if k not in done:
            ends, on = [], {}
            for line, sv in lines_of(r):
                low = _below(S, floor, mates, tags, sv, reach_in, tag_of)
                through = sorted({s for t in tags for s in D.passes(t, sv, floor)})
                x = {"floor": floor, "sheet": r.get("plumbing_sheet"), "page": str(r.get("plumbing_page_id")), "note_at": list(r.get("tag_at") or ()), "tags": sorted(tags), "service": sv, "line": line,
                     "ends": not low and not through, "shown": {"plan": low, "diagrams": through}, "stops": sorted({s for t in tags for s, _h in D.stops(t, sv, floor)}),
                     "no_numbers": D.without_numbers(sv, floor), "at": [list(m.at) for m in mates if m.at]}
                out.append(x)
                if x["ends"]:
                    ends.append(line)
                else:
                    on[line] = x
            done[k] = {**({"drops_end": ends} if ends else {}), **({"drops_on": on} if on else {})}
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
                m.drop_stops = sorted({s for x in out if x["ends"] and x["floor"] == floor and x["sheet"] == m.sheet and set(x["tags"]) == set(tag_of(m)) for s in x["stops"]})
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


def _pure(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The drop a placed circle is by itself: a pipe of its own, whose whole note is one DROP."""
    ls = Z.note_lines({k: v for k, v in row.items() if k != "drops_end"})
    got = lines_of(row)
    one = row.get("record_type") == "stack" and row.get("footprint_arch") and row.get("tag_id") and int(row.get("row_size") or 1) == 1
    return got if one and len(got) == 1 and all(p["text"] == got[0][0] or not p["ways"] for p in ls) else []


def stamp(rows: Sequence[Dict[str, Any]], risers: Any = None) -> List[Dict[str, Any]]:
    """The rows of the pipe step, with "drop" on a circle that is SHOWN to end at its fixture: {"line", "service", "why"}. The clash check and the 3D view go by it:
    such a pipe runs from the ceiling of its floor to the fixture, and through no slab. Nothing is stamped for want of proof: the plan of the floor below was read
    and has the riser there without a pipe of this service going up, or a riser diagram ends it here; and no diagram takes it through.
    `risers()`: lib.plan_riser_sizes.read of the riser sheets, asked for only when a drop is there."""
    from lib import plan_floor_order as FO
    todo = [(i, r, d[0]) for i, r in enumerate(rows) for d in [_pure(r)] if d]
    if not todo:
        return list(rows)
    D = Diagrams(risers() if callable(risers) else risers)
    stacks = [r for r in rows if r.get("record_type") == "stack" and r.get("tag_id")]
    key = lambda r: str(r.get("level") or "").replace("FLOOR_", "").lower()                         # noqa: E731
    out = list(rows)
    for i, r, (line, sv) in todo:
        f, tr = key(r), r.get("track")
        order = FO.ordered([k for k in {key(q) for q in stacks if q.get("track") == tr} if k and k != "below_slab"])
        n = order.index(f) if f in order else 0
        low = order[n - 1] if n and all(FO.placed(k) for k in order) and not (f.isdigit() and order[n - 1].isdigit() and int(f) - int(order[n - 1]) != 1) else None
        under = [q for q in stacks if low and q.get("track") == tr and key(q) == low and q["tag_id"] == r["tag_id"]]
        if D.passes(r["tag_id"], sv, f) or any(_up(q, sv) for q in under):
            continue
        ends = [s for s, _h in D.stops(r["tag_id"], sv, f)]
        read = bool(under) and all(Z.note_lines(q) for q in under)
        if ends or read:
            by = [f"{under[0].get('plumbing_sheet')}, the floor below, has no {sv} going up at this riser"] if read else []
            by += [f"{_and(sorted(set(ends)))} ends it on this floor"] if ends else []
            out[i] = dict(r, drop={"line": line, "service": sv, "why": f"{r.get('plumbing_sheet')} says \"{line}\", and {' and '.join(by)}: it comes down from the ceiling and ends at the fixture"})
    return out


def said(x: Dict[str, Any]) -> str:
    """Why a drop has no hole."""
    more = f"; {' and '.join(x['stops'])} ends it on this floor too" if x["stops"] else ""
    return f"{x['line']} on {x['sheet']}: ends at the fixture, so no hole" + more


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
        if x["ends"] or x["floor"] != floor:
            continue
        near = [s for s in sleeves if s["source"]["sheet"] == x["sheet"] and (set(str(s.get("tag") or "").split("/")) & set(x["tags"]) or any(math.dist(s["at_pt"], p) <= 0.5 for p in x["at"]))]
        mine = [s for s in near if s["service"] == x["service"]] or [s for s in near if x["service"] in str(s["service"])]
        if mine:
            out.append({"ids": [s["id"] for s in mine], "kind": "label", "text": mislabeled(x)})
    return out


__all__ = ["settle", "stamp", "Diagrams", "ended", "ended_words", "for_the_engineer", "apart", "lines_of", "said", "mislabeled", "SUPPLY"]
