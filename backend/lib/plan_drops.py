"""A PIPE THAT DROPS TO ITS FIXTURE AND ENDS THERE: one answer for the sleeves, the takeoff, the clash check and the 3D view.

HW DROP or CW DROP beside a riser: the pipe runs in the ceiling of that floor and drops inside the wall to the fixture. It ends there and needs no hole in the
slab. DN is a pipe that goes on through the slab. Some notes say DROP of a pipe that does go on.

NOTHING THAT IS MARKED DROP LEAVES THE PAPER. It is a hole, to confirm, or a thin broken ring "DROP, no hole" with the sheets that prove it, in a table of its own
(lib.plan_sleeve_drop_sheet): a proof that is wrong can be seen. A drop loses its hole in two ways: a person says that it ends (one question for all the drops of a
set that stay open: `question`), or `proofs` gives a whole list of what shows it, each with its sheet.
  the plan      the whole note is a plain drop in known words (`plain`), read from the drawing's own letters, no other note, mark or riser number stands at the pipe, and its
                number stands at no second place of the floor;
  the floor under it    sends no riser of another number up at the place;
  and one of
  "ends"        the riser diagram, read for this pipe (this floor's line, the riser's number, its service, one pipe and no more), ends it on this floor, and no diagram takes a
                riser of its service through the floor whose number the floor's plans do not have;
  "ends"        for water, no diagram of the set may show it another way, and the plan of the floor below was read whole and draws nothing there that could be it;
  "called"      for water, the set has no riser diagram for it at all, and nothing unknown stands there on the floor below, or the set has no plan of that floor.
                It has no hole, and is to be checked.
What is missing of that keeps the hole. A few words at the hole say what (`short_of`), and the list says it whole, once. Where a drawing shows the pipe going on ("through":
the plan of the floor below sends a pipe of that service UP at the same riser, by its tag or its place, or the riser diagram takes it through this floor's line) the
engineer is told of the label.
Only water and gas come to a fixture from above. The DROP of a drain runs from the fixture down, through the slab, and is left as it was.

    settle(S)  -> the rows of the set take the answer with them: "drops_end" (the lines without a hole: lib.plan_sleeve_sizes reads no way in them), "drops_said"
                  ({line: the words for it}), "drops_open" ({line: why its hole is to be confirmed}), "drops_short" ({line: the same in a few words}), "drops_by" ({line: the sheets that
                  show its end}), "drops_on" ({line: what shows that it goes on through the slab}), "drops_drawn" ({line: the riser diagrams that alone take it through}) and "drops_ask" (the lines a person can settle). Returns every drop, with what was looked at.

Pure: a set of rows in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_riser_tags as RT
from lib import plan_sleeve_sizes as Z
from lib.plan_sleeve_tails import FIXTURES

#: what comes to its fixtures from the ceiling
SUPPLY = ("cold water", "hot water", "hot water return", "gas")
_DROP = re.compile(r"\bDROPS?\b")
GAS = "gas"
#: what a drop without a hole is called
NO_HOLE = ("ends", "called")
#: another mark within this of the pipe's own middle stands at its place, and one without a name nearer than `SAME_IN` is the pipe itself, drawn or read twice (inches)
AT_PLACE_IN, SAME_IN = 3.0, 1.0
#: a riser of the floor below that nothing stands over on this floor may be the drop within this (inches): a pipe jogs in its wall, and a number may be wrong
JOGS_IN = 36.0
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


def with_unopened(readings: Optional[Sequence[dict]], names: Sequence[str], titles: Optional[Dict[str, str]] = None) -> Optional[List[dict]]:
    """The readings of the riser diagrams, with the riser sheets of the set (`names`) that none of them is of: each could show any pipe, and none was seen on it."""
    if readings is None:
        return None
    had = {str(r.get("sheet")) for r in readings}
    return list(readings) + [{"sheet": str(n), "title": (titles or {}).get(str(n)), "diagrams": [], "why": "it could not be opened"} for n in dict.fromkeys(map(str, names or ())) if n not in had]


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


def drops_of(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """`lines_of`, or the DROP that only the word reader read."""
    return lines_of(row) or from_picture(row)


def note_of(row: Dict[str, Any]) -> List[str]:
    """Every line printed beside the tag, read or not."""
    sides = [str(x) for _s, ls in sorted((row.get("note_strokes") or {}).items()) for x in ls or ()]
    return [t for t in [*sides, *map(str, row.get("note_printed") or row.get("note_lines") or ())] if t.strip()]


def plain(row: Dict[str, Any]) -> bool:
    """Whether the note says nothing but a drop, in known words only. A line that is no drop (HW DN under CW DROP) stands for another pipe only where a circle is
    drawn for every line; at one circle it is more than a plain drop."""
    ls = [Z._plain(t) for t in note_of(row)]
    drops = [t for t in ls if _PLAIN.fullmatch(t)]
    others = [t for t in ls if t not in drops and _OTHER.fullmatch(t)]
    if not drops or any(t not in drops and t not in others and not _BESIDE.fullmatch(t) for t in ls):
        return False
    if picture_adds(row):                                                        # the letters' other reading has a word the note does not
        return False
    return not others or int(row.get("row_size") or 1) >= len(drops) + len(others)


def _picture(row: Dict[str, Any]) -> List[str]:
    """What the word reader made of the picture of the note (`note_ocr`), side by side."""
    v = row.get("note_ocr")
    return [str(t).strip() for t in (v.values() if isinstance(v, dict) else [v]) if t and str(t).strip()]


def picture_adds(row: Dict[str, Any]) -> bool:
    """Whether the word reader read a word at the note that its letters do not have."""
    words = lambda ts: set(re.findall(r"[A-Z]{2,}", " ".join(Z._plain(t) for t in ts)))                                # noqa: E731
    return bool(words(_picture(row)) - words(note_of(row)))


def from_picture(row: Dict[str, Any]) -> List[Tuple[str, str]]:
    """[(the line, the service)]: the DROP of water or gas that only the word reader read, where the letters of the note say nothing that is understood."""
    if Z.note_lines({k: v for k, v in row.items() if k != "drops_end"}):
        return []
    out = []
    for t in _picture(row):
        p = Z.parse_line(t)
        sv = (p or {}).get("service") or row.get("tag_system")
        if sv in SUPPLY and _DROP.search(t.upper()):
            out.append((t, sv))
    return list(dict.fromkeys(out))


def read_by_picture(row: Dict[str, Any]) -> Optional[str]:
    """How the word reader's DROP is quoted, for whoever says what a plan says."""
    got = from_picture(row)
    return f'"{" / ".join(_picture(row))}" (as the word reader read it)' if got else None


def _drop_too(rows: Optional[Sequence[Dict[str, Any]]], service: str) -> bool:
    """Whether all that a pipe's notes say of this service is DROP: it comes from the ceiling of its own floor as well, and is asked about like the one over it."""
    ls = [p for r in rows or () for p in Z.note_lines({k: v for k, v in r.items() if k != "drops_end"}) if (p["service"] or r.get("tag_system")) == service and p["ways"]]
    return bool(ls) and all(_DROP.search(p["text"]) and Z.UP not in p["ways"] for p in ls)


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
    """What the riser diagrams of a set draw of a pipe at a floor's line. `rank(floor)`: where a floor stands, so that the lowest line of a diagram is known."""

    def __init__(self, readings: Optional[Sequence[dict]], rank=None):
        from lib import plan_floor_order as FO
        self.kept, self.rank = readings is not None, rank or FO.rank
        self.by: Dict[Tuple[str, str], List[Tuple[str, dict]]] = defaultdict(list)
        self.bare: List[Tuple[str, List[str], List[str]]] = []
        self.sheets: List[Tuple[str, dict, List[dict]]] = []
        for r in readings or ():
            self.sheets.append((str(r.get("sheet")), r, list(r.get("diagrams") or ())))
            for d in r.get("diagrams") or ():
                for q in d.get("risers") or ():
                    if q.get("service"):
                        self.by[(RT.number(q["tag"]), q["service"])].append((str(r.get("sheet")), q))
                if not d.get("risers"):
                    self.bare.append((str(r.get("sheet")), list(d.get("services") or ()), list(d.get("floors") or ())))

    def stops(self, tag: Optional[str], service: str, floor: str) -> List[Tuple[str, str]]:
        """[(sheet, "above" | "at" the floor's line)] when every diagram that draws this pipe at this floor ends it here."""
        here = [(s, q) for s, q in self.by.get((RT.number(tag), service), ()) if floor in (q.get("lines") or {})]
        got = [(s, e["how"]) for s, q in here for e in q.get("stops") or () if e["floor"] == floor and e["how"] != "one"]
        return got if got and len(got) == len(here) else []

    def one_stops(self, tag: Optional[str], service: str, floor: str) -> bool:
        """Whether a diagram ends one of the pipes it draws side by side under this tag here, and takes another on, without telling which is this one."""
        return any(e["floor"] == floor and e["how"] == "one" for _s, q in self.by.get((RT.number(tag), service), ()) for e in q.get("stops") or ())

    def without_numbers(self, service: str, floor: str) -> List[str]:
        return sorted({s for s, sv, fl in self.bare if service in sv and floor in fl})

    def strangers(self, service: str, floor: str, have: set) -> Dict[str, List[str]]:
        """{sheet: [riser]}: the risers of this service a diagram takes through this floor and whose number the floor's plans do not have (`have`). One of them may be the pipe
        the plan calls by another number."""
        out: Dict[str, set] = defaultdict(set)
        for (_n, sv), qs in self.by.items():
            for s, q in qs if sv == service else ():
                if floor in (q.get("passes") or ()) and RT.sure([q["tag"]]).isdisjoint(have):
                    out[s].add(str(q["tag"]))
        return {s: sorted(v, key=_key) for s, v in sorted(out.items())}

    def passing_without_a_number(self, service: str, floor: str) -> List[str]:
        """The sheets that take a pipe of this service through this floor and print no number at it."""
        return sorted({sheet for sheet, _r, ds in self.sheets for d in ds for q in d.get("loose") or () if q.get("service") == service and floor in (q.get("passes") or ())})

    def shows(self, tags: Sequence[str], service: str, floor: str, have: Optional[set] = None) -> Dict[str, Any]:
        """{"state", "sheets", "why", "short", "riser"} of a pipe at a floor's line, one of DIAGRAM. `why`: what of the diagram is missing or what it shows, in words; `short`: the same in a
        few. `riser`: a diagram draws this very riser. `have`: the numbers the floor's plans have. What a diagram says against the pipe's end goes before what another says for
        it; an end that is shown goes before a sheet that could not be read, unless it is the lowest line of its diagram: the pipe may go on on the other sheet. What speaks
        against the pipe's end is not told by the state, which stops at what could not be read: `against` goes through all of it."""
        if not self.kept:
            return {"state": "not_kept", "sheets": [], "why": "the riser diagrams were not kept with this reading", "short": "The riser diagrams were not read", "riser": False}
        from lib import plan_riser_sizes as RS
        tags, lone = [str(t) for t in tags], defaultdict(list)
        mine_, note = {RT.number(t) for t in tags}, lambda state, sheet, why="", riser=False, short="", low=False: lone[state].append((sheet, why, riser, short or f"{sheet} could not be read at this riser", low))      # noqa: E731
        here, seen = f"the {_said(floor)}", set()
        for sheet, r, ds in self.sheets:
            may = RS.draws(r.get("title")) if r.get("title") else ()
            if not ds:
                if not may or service in may:
                    note("unread", sheet, str(r.get("why") or "it could not be read"), short=f"{sheet} could not be read")
                continue
            for d in ds:
                named = list(d.get("services") or ())
                qs = [q for q in d.get("risers") or () if RT.same(q.get("tag"), tags)]
                seen |= {RT.number(q["tag"]) for q in qs}
                mine = [q for q in qs if q.get("service") == service]
                if named and service not in named and not mine:
                    continue
                on = floor in (d.get("floors") or ())
                for q in mine:
                    ends = [e for e in q.get("stops") or () if e["floor"] == floor]
                    pipes = {e.get("pipes") for e in ends}
                    lines = set(q.get("lines") or ()) | set(d.get("floors") or ())
                    if any(e["how"] == "one" for e in ends):
                        note("one", sheet, f"draws two pipes side by side at this riser: one ends on {here} and the other goes on, and which of them is the {service} could not be told", True,
                             f"{sheet} ends one pipe here, not both")
                    elif floor not in (q.get("lines") or {}):
                        lower = [f for f in {*(q.get("passes") or ()), *(e["floor"] for e in q.get("stops") or ())} if self.rank(f) < self.rank(floor)]
                        if lower:
                            note("partly", sheet, f"has no line of {here} that could be read, and draws this pipe on the {_said(max(lower, key=self.rank))}", True, f"{sheet} draws it on a lower floor")
                        else:
                            note("elsewhere", sheet, f"has no line of {here} that could be read", True, f"{sheet} has no line of this floor")
                    elif not ends:
                        note(*(("goes_on", sheet) if floor in (q.get("passes") or ()) else ("partly", sheet, f"shows this riser, and not where its {service} ends", True, f"{sheet} does not show its end")))
                    elif q.get("goes_on"):
                        note("partly", sheet, f"takes this pipe on under {_and(q['goes_on'])}", True, f"{sheet} takes it on under {_and(q['goes_on'])}")
                    elif pipes != {1}:
                        note("partly", sheet, f"draws {max(pipes)} pipes of this riser side by side there, and which is the {service} could not be told" if None not in pipes else
                             "was read before the app counted the pipes it draws side by side at this riser", True, f"{sheet} draws more pipes there" if None not in pipes else "")
                    else:
                        note("ends", sheet, "ends it on this floor", True, low=not any(self.rank(f) < self.rank(floor) for f in lines))
                for q in qs if not mine else [q for q in qs if not q.get("service")]:
                    if q.get("service"):
                        note("partly", sheet, f"shows this riser, and which of its pipes is the {service} could not be told", True)
                    elif not on:
                        note("elsewhere", sheet, f"has no line of {here} that could be read", True, f"{sheet} has no line of this floor")
                    elif named:
                        note("partly", sheet, "shows this riser, and the app could not read its pipe there", True)
                    else:
                        note("partly", sheet, "shows this riser, and its title does not say which pipes it draws", True)
                if qs:
                    continue
                like = sorted({str(q["tag"]) for q in d.get("risers") or () if RT.may_be(q.get("tag"), tags)}, key=_key)
                joined = any(RT.may_be(_joint(g), tags) for g in d.get("together") or ())
                lost = [str(u.get("read") or "?") for u in d.get("unread_tags") or () if not u.get("services") or service in u["services"]]
                w = lambda state, why, short: note(state, sheet, why, short=short)                                    # noqa: E731
                w(*(("unread", "prints no riser numbers", f"{sheet} prints no riser numbers") if not d.get("risers") else
                    ("unread", "has a title that does not say which pipes it draws", f"{sheet} does not say which pipes it draws") if not named else
                    ("unread", "was not searched, because the plan's own riser number is not known", "Its riser number could not be read") if not tags else
                    ("unread", "has a riser number that could not be read (" + _and([f'"{t}"' for t in dict.fromkeys(lost)][:3]) + ")", f"{sheet} has an unread riser number") if lost else
                    ("unread", "draws this riser together with others", f"{sheet} draws it together with others") if joined else
                    ("unread", f"shows {_and(like)} and not {_and(tags)}", f"{sheet} shows {_and(like[:2])}, not {_and(tags[:2])}") if like else
                    ("not_on_it", f"shows no {service} at riser {_and(tags)}", f"{sheet} does not show it")))
        say = lambda got: "; ".join(f"riser diagram {_and(on)}: {w}" if w.startswith(("no ", "it ", "its ")) else f"riser diagram {_and(on)} {w}"                            # noqa: E731
                                    for w in dict.fromkeys(x[1] for x in got) for on in [sorted({x[0] for x in got if x[1] == w})])
        more_ = self.strangers(service, floor, have) if have is not None else {}
        bare_ = self.passing_without_a_number(service, floor)
        told = [f"riser diagram {_and(sorted(more_))} takes the {service} of {_and(names_[:8])}{' and more' if len(names_) > 8 else ''} through this floor, and no plan of the floor has {'those numbers' if len(names_) > 1 else 'that number'}"
                for names_ in [sorted({t for v in more_.values() for t in v}, key=_key)] if names_] + ([f"riser diagram {_and(bare_)} takes a {service} pipe without a number through this floor"] if bare_ else [])
        out = lambda state, got: {"state": state, "sheets": sorted({x[0] for x in got}), "riser": any(x[2] for x in got), "short": got[0][3], "why": "; ".join([say(got), *(told if state in ("partly", "elsewhere", "unread", "not_on_it") else [])])}                          # noqa: E731
        for state in ("one", "goes_on", "partly", "ends", "elsewhere", "unread", "not_on_it"):
            got = lone.get(state)
            if not got:
                continue
            if state == "ends" and lone.get("unread") and all(x[4] for x in got):
                more, at = lone["unread"], _and(sorted({x[0] for x in got}))
                return dict(out("unread", more), riser=True, why=f"riser diagram {at} ends it on the lowest line it draws, and it may go on on another: {say(more)}", short=f"It may go on on {min(x[0] for x in more)}, not read")
            if state == "ends" and mine_ - seen:                 # it has two numbers on the plan, and the diagrams draw one of them
                other = _and(sorted((t for t in tags if RT.number(t) not in seen), key=_key))
                return dict(out("partly", got), why=f"{say(got)}, and no diagram shows {other}, its other number", short=f"No diagram shows {other}, its other number")
            if state in ("ends", "not_on_it") and have is not None:
                lost_ = self.strangers(service, floor, have)
                if lost_:
                    names = sorted({t for v in lost_.values() for t in v}, key=_key)
                    many = len(names) > 1
                    return dict(out("stranger", got), sheets=sorted(lost_), short=f"{sorted(lost_)[0]} " + (f"also has {names[0]}, not on this plan" if not many else "has other riser numbers than this plan"),
                                why=(say(got) + ", but " if state == "ends" else say(got) + ", and ") + f"riser diagram {_and(sorted(lost_))} takes the {service} of {_and(names[:8])}{' and more' if len(names) > 8 else ''} through this floor, and "
                                f"no plan of the floor has {'those numbers' if many else 'that number'}: one of the numbers may be wrong")
            return out("partly" if state == "elsewhere" else state, got)
        return {"state": "absent", "sheets": [], "why": "no riser diagram was found for it", "short": "No riser diagram was found for it", "riser": False}

    def against(self, tags: Sequence[str], service: str, floor: str, have: Optional[set] = None) -> List[Dict[str, Any]]:
        """Everything on any diagram that speaks against a pipe's end at this floor, whatever else of the diagrams could not be read (`against`)."""
        at, out = self.rank(floor), []
        both = [*(RT.sure(q.get("tag") for d in ds for q in d.get("risers") or ()) for _s, _r, ds in self.sheets), have or set()]      # P-1 and P-1A with a tag each on one of them are two risers
        through, past = defaultdict(set), defaultdict(set)     # the risers whose number no plan of the floor has: {riser: [sheet]}, by whether this floor's line shows it
        name = lambda f: f"the {_said(f)}"                                                                           # noqa: E731

        def add(sheet, says, short, weight=2, known=()):
            out.append({"why": f"riser diagram {sheet} {says}", "known": (says, *known), "short": f"{sheet} {short}", "weight": weight})
        for sheet, _r, ds in self.sheets:
            for d in ds:
                named, rs = list(d.get("services") or ()), d.get("risers") or ()
                own = any(RT.same(q.get("tag"), tags) and q.get("service") == service for q in rs)
                for q in rs:
                    sv, passes, stops = q.get("service"), list(q.get("passes") or ()), list(q.get("stops") or ())
                    drawn, sizes = {*passes, *(e["floor"] for e in stops)}, [*((z, True) for z in q.get("sizes") or ()), *((z, False) for z in q.get("doubt") or ())]
                    if sv is None and named and service not in named:
                        continue
                    how = RT.relation(q.get("tag"), tags, *both)
                    if how is None:
                        if have is not None and sv in (None, service) and RT.sure([q.get("tag")]).isdisjoint(have):
                            floors = drawn | {f for z, sure in sizes if sure for f in (z.get("from"), z.get("to")) if f}
                            if floor in passes:
                                through[str(q["tag"])].add(sheet)
                            elif _past(floors, floor, self.rank):
                                past[str(q["tag"])].add(sheet)
                        continue
                    if sv != service and (own and sv is not None or sv not in {None, *_same_kind(service)}):
                        continue
                    ends = [e for e in stops if e["floor"] == floor]
                    lower = [f for f in drawn if self.rank(f) < at]
                    # a tag that names this riser with others, or may name it ("P-1-4"), is a sign like its own, and is called by its name
                    this, here_ = ("this riser", "it") if how == RT.SAME else (_maybe_this(q.get("tag"), how), str(q.get("tag")))
                    if floor in passes:
                        add(sheet, "takes a pipe of this number through this floor" if how == RT.SAME else f"takes {this} through this floor", f"takes {here_} through this floor", known=(f"riser diagram {sheet} draws two pipes side by side at this riser", f"{sheet} takes the {service} of {q.get('tag')} through this floor"))
                    if any(e["how"] == "one" for e in ends):
                        add(sheet, f"draws two pipes side by side at {this}", "ends one pipe here, not both")
                    elif len(ends) > 1 or any((e.get("pipes") or 1) > 1 for e in ends):
                        add(sheet, f"draws {max([len(ends), *(e.get('pipes') or 1 for e in ends)])} pipes of {this} side by side there", "draws more pipes there")
                    if sv == service and not ends and floor not in passes and floor in (q.get("lines") or {}):
                        add(sheet, f"shows {this.rstrip(',')}, and not where its {service} ends", "does not show its end")
                    if lower:
                        add(sheet, f"draws {'this pipe' if sv == service and how == RT.SAME else f'a pipe of {this}'} on {name(max(lower, key=self.rank))}", f"draws {here_} on a lower floor")
                    under = [(z, sure) for z, sure in sizes if (z.get("from") is None or self.rank(z["from"]) < at) and z.get("to") and self.rank(z["to"]) <= at]
                    for z, sure in sorted(under, key=lambda x: not x[1])[:1]:
                        add(sheet, f"prints {z.get('text') or 'a size'} at {this} " + (f"between {name(z['from'])} and {name(z['to'])}" if z.get("from") else f"under {name(z['to'])}"),
                            "prints its size under this floor", 2 if sure else 1)
                    # this floor's line was not read on the diagram: a size between the line under it and the one over it may stand on either side of the floor
                    for z, _sure in [x for x in sizes if x[0].get("from") and x[0].get("to") and _past((x[0]["from"], x[0]["to"]), floor, self.rank)][:1] if not under else ():
                        add(sheet, f"prints {z.get('text') or 'a size'} at {this} between {name(z['from'])} and {name(z['to'])}, and has no line of {name(floor)} that could be read", "may print its size under this floor", 1)
                    if q.get("goes_on"):
                        add(sheet, f"takes {'this pipe' if how == RT.SAME else this} on under {_and(q['goes_on'])}", f"takes {here_} on under {_and(q['goes_on'])}")
                for g in d.get("together") or ():              # "P 1,4": the pipe this riser runs into together with others stands in a storey under this floor
                    if g.get("service") in (None, service) and g.get("storey") and all(self.rank(f) <= at for f in g["storey"]) and RT.may_be(_joint(g), tags, *both):
                        add(sheet, f"runs this riser together with others ({_joint(g)}) under this floor", "runs it on with others below")
                for q in d.get("loose") or ():
                    passes = q.get("passes") or ()
                    if q.get("service") in (None, service) and (floor in passes or _past(passes, floor, self.rank)):
                        add(sheet, f"takes a {service} pipe without a number {'through' if floor in passes else 'past'} this floor", "has a pipe without a number", 0)
        for got, how in ((through, "through"), (past, "past")):
            if got:
                names, sheets = sorted(got, key=_key), sorted({x for v in got.values() for x in v})
                add(_and(sheets), f"takes the {service} of {_and(names[:8])}{' and more' if len(names) > 8 else ''} {how} this floor, and no plan of the floor has {'those numbers' if len(names) > 1 else 'that number'}",
                    f"also has {names[0]}, not on this plan" if len(names) == 1 else "has other riser numbers than this plan")
        return out


def _maybe_this(tag: Any, how: str) -> str:
    return f"{tag}, which names this riser with others," if how == RT.LISTED else f"{tag}, which may be this riser,"


def _joint(g: Dict[str, Any]) -> str:
    """A diagram's tag of several risers as it is printed: "P 1,4"."""
    return f"{g.get('letters')} {','.join(str(n) for n in g.get('numbers') or ())}"


def _past(floors: Iterable[str], floor: str, rank) -> bool:
    """Whether a pipe drawn on these floors goes by this one, whose own line does not show it: it is drawn over it and under it."""
    at = [rank(f) for f in floors]
    return bool(at) and min(at) < rank(floor) < max(at)


# ── what the plans show of a place ─────────────────────────────────────────

class _Own(list):
    """The circles of a row that one of its pipes is, and the others of the row (`rest`)."""

    def __init__(self, own: Sequence[Any], rest: Sequence[Any]):
        super().__init__(own)
        self.rest = list(rest)


def _near(S, mates: Sequence[Any], page: Optional[str], at, reach_in: float) -> Optional[bool]:
    """Whether a point of a plan stands within reach of the pipe; None when that cannot be told. What stands under another circle of its row, nearer to that one by more than the two
    plans can be off, is that one's."""
    for m in mates:
        ppi, sh = S.scales.get(str(m.page)), S.shift(m.page, page) if m.page and page else None
        if not ppi or not sh or not at:
            return None
        p = (at[0] - sh["dx"], at[1] - sh["dy"])
        d = math.dist(m.at, p)
        if d <= (reach_in + sh["err_in"]) * ppi and not any(o.page == m.page and math.dist(o.at, p) + 2 * sh["err_in"] * ppi < d for o in getattr(mates, "rest", ())):
            return True
    return False if mates else None


def _others(S, floor: str) -> List[Tuple[str, Optional[str], Optional[Sequence[float]]]]:
    """[(sheet, architect's page, place)]: the round marks of a floor's plans that are no pipe the app knows; the place is None where the reading kept none."""
    out: List[Tuple[str, Optional[str], Optional[Sequence[float]]]] = []
    for r in S.plumbing:
        pid = str(r.get("plumbing_page_id"))
        if r.get("record_type") != "pipe_symbols" or pid not in S.sheets.get(floor, {}):
            continue
        a, turned = S.sheets[floor][pid]["a_page"], {(round(t["x"], 1), round(t["y"], 1)) for t in r.get("turned") or ()}
        if a != _arch_page(r):                                # a typical sheet: this row is of another floor's plan
            continue
        rest = [u for u in r.get("other_at") or () if (round(u["x"], 1), round(u["y"], 1)) not in turned]
        out += [(str(r.get("plumbing_sheet")), a, u.get("at_arch")) for u in rest]
        out += [(str(r.get("plumbing_sheet")), a, None)] * max(int(r.get("other_round") or 0) - len(rest) - len(turned), 0)
    return out


def _away(S, mates: Sequence[Any], page: Optional[str], at) -> Optional[float]:
    """How far (inches) a point of a plan stands from the pipe; None when that cannot be told."""
    out = []
    for m in mates:
        ppi, sh = S.scales.get(str(m.page)), S.shift(m.page, page) if m.page and page else None
        if ppi and sh and at:
            out.append(math.dist(m.at, (at[0] - sh["dx"], at[1] - sh["dy"])) / ppi)
    return min(out) if out else None


def _same_kind(service: str) -> set:
    return {service} | ({"hot water", "hot water return"} if service.startswith("hot water") else set())


def _may_be(service: str, sv: Optional[str], group: Optional[Sequence[str]]) -> bool:
    alike = _same_kind(service)
    return not alike.isdisjoint(group or ()) or not group and (sv is None or sv in alike)


def numbers_on(S, floor: str, tag_of) -> set:
    """Every riser number the plans of a floor print, at a pipe or beside one that was not found."""
    return RT.sure([t for m in S.marks.get(floor, ()) for t in printed(m, tag_of)] + [_loose_tag(x) for x in S.loose.get(floor, ())])


def printed(m: Any, tag_of) -> List[str]:
    """Everything the tag of a pipe prints: its own number, or several ("P 1,4"). What a riser is looked for by; `tag_of` is what it is called."""
    many = getattr(m, "list_tag", None)
    return [*tag_of(m), *([many] if many else [])]


def _loose_tag(x: Dict[str, Any]) -> Optional[str]:
    """The same of a tag whose pipe was not found."""
    return x["row"].get("tag_id") or x.get("printed")


def _place(S, floor: str, mates: Sequence[Any], tags: set, service: str, tag_of, row: Dict[str, Any], of_row: Sequence[Any] = (), have: Optional[set] = None) -> Dict[str, Any]:
    """{"state", "why", "short"} of the pipe's own place on its plan, one of PLACE. `of_row`: the circles of its tag, when only one of them (`mates`) is its own."""
    is_own = lambda q: any(q is m for m in (*mates, *of_row))                                                 # noqa: E731
    sheet = row.get("plumbing_sheet")
    if not mates:
        return {"state": "unplaced", "why": "the pipe of its tag was not found on the plan", "short": "Its pipe was not found on the plan"}
    if any(not S.scales.get(str(m.page)) for m in mates):
        return {"state": "unplaced", "why": "the scale of the plan could not be read", "short": "The plan's scale could not be read"}
    other = lambda what, short: {"state": "other", "why": f"{what} at the same place", "short": f"{short} stands at this place"}                  # noqa: E731
    beside = lambda page, at: _near(S, mates, page, at, AT_PLACE_IN) and not _near(S, mates, page, at, SAME_IN)       # noqa: E731
    have = numbers_on(S, floor, tag_of) if have is None else have
    for q in S.marks.get(floor, ()):
        if not is_own(q) and (_near(S, mates, q.page, q.at, AT_PLACE_IN) if printed(q, tag_of) else beside(q.page, q.at)) and (q.sheet == sheet or q.service in (None, service)):
            names = printed(q, tag_of)
            return other(f"{q.sheet} draws " + (f"riser {'/'.join(names)}" if names else f"another {q.service} pipe" if q.service else "another pipe it does not name"),
                         f"Riser {'/'.join(names)} also" if names else "Another pipe")
    for x in S.loose.get(floor, ()):
        r = x["row"]
        if x.get("at_arch") and beside(_arch_page(r), x["at_arch"]) and x.get("service") in (None, service):
            return other(f"{r.get('plumbing_sheet')} draws a mark that could not be read", "An unread mark")
        if r.get("record_type") == "stack" and RT.may_be(_loose_tag(x), tags, have) and (x.get("service") or service) == service:
            said = " / ".join(note_of(r)[:4])
            return {"state": "other", "why": f"{r.get('plumbing_sheet')} has another tag {_loose_tag(x)}{f' that says {chr(34)}{said}{chr(34)}' if said else ''}, and its pipe was not found",
                    "short": f"{r.get('plumbing_sheet')} has a second {_loose_tag(x)}, pipe not found"}
    for sh, page, at in _others(S, floor):
        if at and beside(page, at):
            return other(f"{sh} draws a round mark that could not be told", "An unknown round mark")
    # one number at two places of a floor: one of them has a wrong number, or the drop is a branch of a riser that stands elsewhere. What a diagram says of the number may be said of the other
    for q in S.marks.get(floor, ()):
        same = [t for t in printed(q, tag_of) if RT.may_be(t, tags, have)]
        if same and not is_own(q) and _may_be(service, q.service, q.group) and (d := _away(S, mates, q.page, q.at)) is not None:
            from lib.plan_sleeve_places import feet
            says = next((" / ".join(note_of(r)[:4]) for r in q.rows or () if note_of(r)), None)
            if not RT.same(same[0], tags):                     # P-1-2 beside P-1-1: another tag, which names this riser too or may name it
                may = "names" if RT.surely(same[0], tags) else "may name"
                return {"state": "twice", "why": f"{q.sheet} has {same[0]}, which {may} this riser too, {feet(d)} away{f', with {chr(34)}{says}{chr(34)}' if says else ''}: what the riser diagram and the plan below say of this riser may be said of that one",
                        "short": f"{same[0]} {may} this riser too"}
            return {"state": "twice", "why": f"{q.sheet} has {same[0]} at a second place of this floor, {feet(d)} away{f', with {chr(34)}{says}{chr(34)}' if says else ''}: what the riser diagram and the plan below say of {same[0]} may be said of that one",
                    "short": f"{same[0]} stands at two places on this floor"}
    # a pipe of its service without a number stands by it: a pipe jogs in its wall, and that one may be this one's own riser. It takes no proof away, and nobody is asked in common
    bare = next((q for q in S.marks.get(floor, ()) if not is_own(q) and not printed(q, tag_of) and (q.service == service or service in (q.group or ())) and (_away(S, mates, q.page, q.at) or 0.0) <= JOGS_IN), None)
    return {"state": "alone", "why": "", "short": "", **({"bare": f"{bare.sheet} draws another {service} pipe without a number beside it"} if bare else {})}


def _up_below(S, low: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Optional[Dict[str, Any]]:
    """What the plan of the floor below draws going up at this riser: {"sheet", "line", "by": "tag" | "place"}."""
    found = []
    for q in S.marks.get(low, ()):
        line = next((t for r in q.rows for t in [_up(r, service)] if t), None) if q.rows and (q.service in (None, service)) else None
        if not line:
            continue
        near = mates and _near(S, mates, q.page, q.at, reach_in)
        if RT.same(tags, tag_of(q)):
            found.append({"sheet": q.sheet, "line": line, "by": "tag", **({"here": True} if near else {})})
        elif near and (not tags or not printed(q, tag_of) or RT.may_be(tags, printed(q, tag_of))):          # both named, and not alike: another riser
            found.append({"sheet": q.sheet, "line": line, "by": "place", "here": True})
    for x in S.loose.get(low, ()):
        r = x["row"]
        if r.get("record_type") == "stack" and RT.same(_loose_tag(x), tags) and (line := _up(r, service)):
            found.append({"sheet": r.get("plumbing_sheet"), "line": line, "by": "tag"})
    return min(found, key=lambda f: (f["by"] != "tag", not f.get("here")), default=None)


def _riser_under(S, floor: str, low: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Optional[Dict[str, Any]]:
    """A riser of another number (or of none) that the plan of the floor below sends up at this place, or near it with nothing on this floor over it: {"sheet", "tag", "line", "away"}."""
    from lib import plan_sleeve_places as P
    have, found = None, []
    for q in S.marks.get(low, ()):
        if not q.rows or q.service not in (None, service) or RT.same(tag_of(q), tags):
            continue
        line, d = next((t for r in q.rows for t in [_up(r, service)] if t), None), _away(S, mates, q.page, q.at)
        if not line or d is None or d > JOGS_IN:
            continue
        if not _near(S, mates, q.page, q.at, reach_in):               # it stands off: only one that has no pipe of this floor over it, and no number this floor's plans have
            have = numbers_on(S, floor, tag_of) if have is None else have
            sh = {m.page: S.shift(q.page, m.page) for m in S.marks.get(floor, ())}
            over = [m for m in S.marks.get(floor, ()) if not any(m is x for x in mates) and _may_be(service, m.service, m.group) and sh.get(m.page) and S.scales.get(str(q.page))
                    and math.dist(q.at, (m.at[0] - sh[m.page]["dx"], m.at[1] - sh[m.page]["dy"])) <= (P.SAME_PIPE_IN + sh[m.page]["err_in"]) * S.scales[str(q.page)]]
            if over or RT.sure(printed(q, tag_of)) & have and not RT.may_be(printed(q, tag_of), tags, have):          # (a tag that names another riser of this floor may name this one too)
                continue
        found.append({"sheet": q.sheet, "tag": "/".join(printed(q, tag_of)) or None, "line": line, "away": d})
    return min(found, key=lambda f: f["away"], default=None)


def _low_plan(low: str, sheets: str) -> str:
    """"The 2nd floor plan on P-302.00": the plan of the floor below, by its floor."""
    return f"the underground plan on {sheets}" if low == BELOW_SLAB else f"the {_said(low)} plan on {sheets}"


def _no_plan_below(S, floor: str) -> Dict[str, Any]:
    """The floor below when no plan of it can be looked at: "absent" only when the set has none, "unread" when one may be there."""
    from lib import plan_sleeve_ducts as DU
    i = S.storeys.index(floor) if floor in S.storeys else 0
    low = S.storeys[i - 1] if i else None
    maybe = _maybe_plans(S, low, DU.BELOW_ONLY)
    name = lambda u: f"{u.get('sheet') or 'a sheet without a number'}{f' ({chr(34)}' + str(u['title']).strip() + f'{chr(34)})' if str(u.get('title') or '').strip() else ''}"         # noqa: E731
    may = f"{_and([name(u) for u in maybe[:3]])}{f' and {len(maybe) - 3} more' if len(maybe) > 3 else ''} {'was' if len(maybe) == 1 else 'were'} not used, and may be it" if maybe else ""
    un = lambda why, short: {"state": "unread", "sheets": [str(u.get("sheet")) for u in maybe], "why": why, "short": short, "up": None}                                         # noqa: E731
    if low is not None:
        return un(f"no plumbing plan of the {_said(low)} was read" + (f": {may}" if may else ""), f"No plan of the {_said(low)} was read")
    if maybe:
        return un(f"no plan of the floor below was read: {may}", "The floor below was not read")
    return {"state": "absent", "sheets": [], "why": "the set has no plan of the floor below", "short": "There is no plan of the floor below", "up": None}


def _maybe_plans(S, low: Optional[str], but: str = "") -> List[dict]:
    """The plumbing sheets no floor was read from that may be the plan of the floor `low`: those whose title names it, and those whose title names no floor."""
    out = []
    for u in getattr(S, "unused", None) or S.unnamed or ():
        fs = _floors_named(u)
        if (not but or u.get("why") != but) and (not fs or low is None or low in fs):
            out.append(u)
    return out


def _below(S, floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of, have: Optional[set] = None) -> Dict[str, Any]:
    """{"state", "sheets", "why", "short", "up"} of this riser's place on the plan of the floor below, one of BELOW."""
    low = S.below(floor)
    sheets = S.sheets.get(low) if low else None
    if not sheets:
        return _no_plan_below(S, floor)
    names, have = _and(sorted({str(sh["sheet"]) for sh in sheets.values()})), numbers_on(S, floor, tag_of) if have is None else have

    def got(state, why, short="", sheet=None, up=None):
        return {"state": state, "sheets": [sheet or names], "why": f"{_low_plan(low, sheet or names)} {why}", "short": f"{sheet or names} below {short}" if short else "", "up": up}
    up = _up_below(S, low, mates, tags, service, reach_in, tag_of)
    if up:
        up = dict(up, plan=_low_plan(low, up["sheet"]))
        return got("up", f"says \"{up['line']}\" at the same {'riser' if up['by'] == 'tag' else 'place'}", "sends it up", up["sheet"], up)
    under = _riser_under(S, floor, low, mates, tags, service, reach_in, tag_of)
    if under:
        from lib.plan_sleeve_places import feet
        who, me = f"riser {under['tag']}" if under["tag"] else "a riser without a number", f", and this one is {'/'.join(sorted(tags, key=_key))}" if tags else ""
        off = under["away"] > reach_in
        return dict(got("riser", f"sends {who} up {'at this place' if not off else feet(under['away']) + ' from this place, with nothing on this floor over it'} (\"{under['line']}\"){me}",
                        f"sends {under['tag'] or 'a riser'} up {'here' if not off else 'near here'}", under["sheet"]), riser=dict(under, plan=_low_plan(low, under["sheet"]), here=not off))
    lost = "could not be laid under this plan", "could not be lined up"
    for pid, sh in sheets.items():
        if sh["why_not"] or mates and _near(S, mates, sh["a_page"], (0.0, 0.0), 0.0) is None:          # "there" can be said only of a plan that lies under this one
            return got("unread", *lost, str(sh["sheet"]))
        if pid not in S.looked.get(low, ()):
            return got("unread", "was not searched for pipes without a tag", "was not read whole", str(sh["sheet"]))
    marks, there = S.marks.get(low, ()), None
    for q in marks:
        if not _may_be(service, q.service, q.group):
            continue
        same, close = RT.may_be(printed(q, tag_of), tags, have), _near(S, mates, q.page, q.at, reach_in)
        if not same and close is None:
            return got("unread", *lost, q.sheet)
        if (same or close) and not q.service and not q.group:
            return got("unknown", "draws a pipe there that could not be named", "has an unnamed pipe", q.sheet)
        if same or close:
            there = there or got("there", f"draws a pipe there that may be this one ({'/'.join(printed(q, tag_of)) or q.service}), and does not say that it goes up", "draws a pipe there", q.sheet)
    for x in S.loose.get(low, ()):
        r = x["row"]
        if _may_be(service, x.get("service") or r.get("tag_system"), r.get("group_systems")) and (not _loose_tag(x) or RT.may_be(_loose_tag(x), tags, have)) \
                and not (x.get("at_arch") and _near(S, mates, _arch_page(r), x["at_arch"], reach_in) is False):
            if x.get("at_arch") and _near(S, mates, _arch_page(r), x["at_arch"], reach_in) is None:
                return got("unread", *lost, str(r.get("plumbing_sheet")))
            return got("unknown", "draws a mark that could not be read" + (" there" if x.get("at_arch") else ", and where it stands is not known"), "has an unread mark", str(r.get("plumbing_sheet")))
    for sheet, page, at in _others(S, low):
        close = _near(S, mates, page, at, reach_in) if at else True
        if close is None:
            return got("unread", *lost, sheet)
        if close:
            return got("unknown", "draws a round mark " + ("there that could not be told" if at else "that could not be told, and where it stands is not known"), "has an unknown mark", sheet)
    if there:
        return there
    used = {str(sh["sheet"]) for sh in sheets.values()}
    named = [u for u in [*_maybe_plans(S, low), *(getattr(S, "titled", None) or {}).get(low, ())] if low in _floors_named(u) and str(u.get("sheet")) not in used]          # a second plan of that floor is in the set: what it draws there was not seen
    silent = low == BELOW_SLAB or not any(m.service in SUPPLY[:3] or set(m.group or ()) & set(SUPPLY[:3]) for m in marks)
    maybe = named or (_maybe_plans(S, low) if silent and low != BELOW_SLAB else [])
    if maybe:
        u = maybe[0]
        return {"state": "unread", "sheets": [str(u.get("sheet"))], "why": f"{u.get('sheet') or 'a sheet without a number'} ({chr(34)}{str(u.get('title') or '').strip()}{chr(34)}) was not used, and may draw the pipes of the {_said(low)}",
                "short": f"{u.get('sheet') or 'A sheet'} was not used", "up": None}
    if silent:
        return got("silent", "draws no water pipes", "draws no water pipes")
    return got("clean", "was read whole and draws no riser mark for it there", "draws nothing there")


def _plans_against(S, floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of, have: Optional[set] = None, beside: bool = False) -> List[Dict[str, Any]]:
    """Everything on the plan of any lower floor that speaks against a pipe's end at this floor (`against`): a riser of its number, whatever its note says but a drop of its own, and on
    the floor right below what stands at the place. Also of a plan that was read in part, could not be laid under this one or was not searched for pipes without a tag.
    `beside`: other pipes of this very tag go down from here (`_others_go_down`). The tag is on the lower plans for those: where nothing there says which pipe it is of, it says nothing of this one."""
    nothing = lambda sv, group, rows: beside and not sv and not group and not any(p["service"] for r in rows or () for p in Z.note_lines(r))          # noqa: E731
    rank, have, out, next_ = S.rank, numbers_on(S, floor, tag_of) if have is None else have, [], S.below(floor)
    lows = sorted((f for f in {*S.marks, *S.loose} if rank(f) < rank(floor)), key=rank, reverse=True)

    def add(low, sheet, says, short, weight=1, known=()):
        plan = _low_plan(low, sheet)
        out.append({"why": f"{plan} {says}", "known": (f"{plan} {says}", *(f"{plan} {k}" for k in known)), "short": f"{sheet} below {short}", "weight": weight})

    def riser(low, sheet, rows, tag, own):
        """`own`: how its tag goes with this riser's (lib.plan_riser_tags.relation); None when it only stands at the place."""
        up = next((t for r in rows or () for t in [_up(r, service)] if t), None)
        note = up or next((" / ".join(note_of(r)[:4]) for r in rows or () if note_of(r)), None)
        who = "this riser" if own == RT.SAME else f"riser {_maybe_this(tag, own)}" if own else f"riser {tag} at this place" if tag else "a pipe without a number at this place"
        add(low, sheet, f"{'sends' if up else 'draws'} {who}{' up' if up else ''}" + (f' ("{note}")' if note else ""), "sends it up" if up else "draws this riser too" if own else "draws a pipe there",
            2 if up and low == lows[0] else 1, (f"draws a pipe there that may be this one ({tag or service})", f"sends riser {tag} up ", *(["draws a pipe there that could not be named"] if not tag else [])))
    for low in lows:
        for q in S.marks.get(low, ()):
            if not _may_be(service, q.service, q.group) or q.rows and _drop_too(q.rows, service):
                continue
            tag = printed(q, tag_of)
            own = RT.relation(tag, tags, have) if not nothing(q.service, q.group, q.rows) else None
            if own or low == next_ and _near(S, mates, q.page, q.at, reach_in):
                riser(low, q.sheet, q.rows, next(iter(tag), None), own)
        for x in S.loose.get(low, ()):
            r = x["row"]
            if not _may_be(service, x.get("service") or r.get("tag_system"), r.get("group_systems")) or r.get("record_type") == "stack" and _drop_too([r], service):
                continue
            own = RT.relation(_loose_tag(x), tags, have) if not nothing(x.get("service") or r.get("tag_system"), r.get("group_systems"), [r]) else None
            if own:
                riser(low, str(r.get("plumbing_sheet")), [r], str(_loose_tag(x)), own)
            elif low == next_ and x.get("at_arch") and _near(S, mates, _arch_page(r), x["at_arch"], reach_in):
                add(low, str(r.get("plumbing_sheet")), "draws a mark that could not be read there", "has an unread mark")
        for sheet, page, at in _others(S, low) if low == next_ else ():
            if at and _near(S, mates, page, at, reach_in):
                add(low, sheet, "draws a round mark there that could not be told", "has an unknown mark")
    return out


def against(S, D: "Diagrams", floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of, have: Optional[set] = None, beside: bool = False) -> List[Dict[str, Any]]:
    """EVERY SIGN THAT A DROP DOES NOT END ON ITS FLOOR, from everything that was read, on the riser diagrams and on the plans of the floors under it. What could not be read takes no part
    in it: it can hide no sign. [{"why": the sentence, "known": the words by which it is known where it was said already, "short": the same in a few,
    "weight"}]. With one of them nobody is asked in common, and the hole stays with the sign named; only with none may something unread lead to the common question. "weight": 2 holds against
    an end that a riser diagram draws too, 1 against a floor below that was read whole and draws nothing there, 0 against neither: a pipe without a number, that may be anybody's."""
    got = {s["why"]: s for s in [*D.against(sorted(tags), service, floor, have), *_plans_against(S, floor, mates, tags, service, reach_in, tag_of, have, beside)]}
    return list(got.values())


def _floors_named(u: dict) -> set:
    """The floors a sheet's title names at all; none when it may be of any."""
    from lib import plan_sleeve_titles as N
    return set(N.floor_keys(str(u.get("title") or "")) or N.floors_in(u.get("title") or "") or ())


def _arch_page(row: Dict[str, Any]) -> Optional[str]:
    v = row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id")
    return str(v) if v else None


# ── the one rule ───────────────────────────────────────────────────────────

NOTE = ("plain", "more", "picture")
PLACE = ("alone", "other", "twice", "unplaced")
DIAGRAM = ("absent", "not_kept", "unread", "partly", "one", "ends", "stranger", "goes_on", "not_on_it")
BELOW = ("absent", "unread", "unknown", "there", "riser", "silent", "clean", "up")


def proofs(service: str, note: Dict[str, Any], place: Dict[str, Any], diagram: Dict[str, Any], below: Dict[str, Any], signs: Sequence[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """{"state", "proofs": [{"by", "sheets", "why"}], "missing": [words], "short"}: THE ONLY WAY A HOLE GOES WITHOUT A PERSON. Each of the four is {"state", "sheets", "why", "short"} (NOTE, PLACE,
    DIAGRAM, BELOW). `state` is "ends" or "called" when `proofs` is whole and nothing is missing; "through" when a drawing takes the pipe on; else "open": the hole is kept, `missing` is what
    to say in the list, and `short` the first of it in a few words. `signs` (`against`): with any of them the hole stays, and it is named; against a proof only those count that
    weigh as much."""
    twice = place["state"] == "twice"                                               # what is said of its number may be said of the other place: only what stands here is said of it
    if below["state"] == "up" and (not twice or (below.get("up") or {}).get("here")) or diagram["state"] == "goes_on" and not twice:
        return {"state": "through", "proofs": [], "missing": [], "short": ""}
    lack = [x for x, good in ((note, "plain"), (place, "alone")) if x["state"] != good] + [below] * (below["state"] == "riser")
    have = [{"by": "note", "sheets": note["sheets"], "why": "called a drop on the plan"}]
    by = lambda what, x: {"by": what, "sheets": x["sheets"], "why": x["why"]}                                        # noqa: E731
    state, more = "open", []
    if below["state"] == "up" or diagram["state"] == "goes_on":
        more = [dict(x, why=x["why"] if x is below else f"riser diagram {_and(x['sheets'])} takes a pipe of this number through this floor") for x, bad in ((diagram, "goes_on"), (below, "up")) if x["state"] == bad]
    elif diagram["state"] == "ends":
        state, have = "ends", have + [by("diagram", diagram)]
    elif diagram["state"] not in ("absent", "not_on_it"):                          # it may show the pipe another way: nothing else decides
        more = [diagram]
    elif service == GAS:
        more = [dict(diagram, why=diagram["why"] + ", and only a riser diagram shows where a gas pipe ends")]
    elif below["state"] == "clean":
        state, have = "ends", have + [by("below", below)]
    elif diagram["state"] == "absent" and below["state"] in ("absent", "silent"):
        state, have = "called", have + [by("no diagram", diagram), by("below", below)]
    else:
        more = [diagram] + [below] * (below["state"] != "riser")
        if diagram["state"] == "absent" and below.get("short"):                     # that there is no diagram is the less of the two
            more[0] = dict(diagram, short=below["short"])
    first, lack = list(lack), lack + more
    signs = [s for s in signs if s["weight"] >= {"diagram": 2, "below": 1}.get(have[-1]["by"], 0)]
    if lack or signs:
        said = "; ".join(x["why"] for x in lack)
        new = [s for s in signs if not any(k in said for k in s["known"])]                       # what could not be read is said first, and then each sign once
        return {"state": "open", "proofs": [], "missing": [x["why"] for x in lack] + [s["why"] for s in new], "short": next((x["short"] for x in [*first, *new, *more] if x.get("short")), "")}
    return {"state": state, "proofs": have, "missing": [], "short": ""}


def may_ask(note: Dict[str, Any], place: Dict[str, Any], diagram: Dict[str, Any], below: Dict[str, Any], state: str, signs: Sequence[Dict[str, Any]] = ()) -> bool:
    """Whether a drop belongs in the question that is asked of all of them at once: ONLY one of which nothing is known but that a sheet is missing or could not be read. Its note is read from
    the drawing's own letters and is a plain drop, and the word reader, where it read the note, reads a drop as well; nothing else stands at its place, and no pipe of its service without
    a number beside it; its riser diagram is absent, unread or read in part; and NOTHING that was read on any riser diagram or any lower floor's plan speaks against its end (`signs`, of
    `against`). Every other one keeps its hole, to be confirmed, with what the sheets show."""
    return (not signs and state in ("open", "called") and note["state"] == "plain" and note.get("alike", True) and place["state"] == "alone" and not place.get("bare")
            and diagram["state"] in ("absent", "not_kept", "unread", "partly", "not_on_it")
            and below["state"] in ("absent", "unread", "unknown", "there", "silent", "clean"))


def said_of(line: str, sheet: str, got: Dict[str, Any]) -> Optional[str]:
    """The sentence of a drop: what shows its end, or what is missing for it."""
    if got["state"] == "through":
        return None
    if got["state"] == "ends":
        return f"{line} on {sheet}: ends at the fixture, so no hole; {got['proofs'][-1]['why']}"
    if got["state"] == "called":
        return f"{line} on {sheet}: called a drop on the plan; {got['proofs'][1]['why']}, so check"
    return f"{line} on {sheet}: called a drop on the plan, and whether it ends on this floor or goes on through the slab is not certain: {'; '.join(got['missing'])}"


#: how a note writes what a pipe carries
_LETTERS = {"cold water": "CW", "hot water": "HW", "hot water return": "HWR", GAS: "GAS"}


def short_of(service: str, got: Dict[str, Any]) -> str:
    """What stands at the hole of a drop that is not settled, in a dozen words. The list says it whole."""
    t = got.get("short") or ""
    return f"{_LETTERS.get(service, service)} DROP: may end here" + (f". {t[0].upper() + t[1:]}" if t else "")


def _note(row: Dict[str, Any], line: str) -> Dict[str, Any]:
    """{"state", "sheets", "why"} of the note, one of NOTE."""
    ls, seen, sheet = note_of(row), " / ".join(_picture(row)), str(row.get("plumbing_sheet"))
    printed = " / ".join(ls[:6])
    if line in {t for t, _s in from_picture(row)}:
        return {"state": "picture", "sheets": [sheet], "short": "Its note is hard to read", "why": (f'the letters of the note were read as "{printed}", and' if ls else "the letters of the note could not be read;") + f' the word reader reads "{seen}" there'}
    if not plain(row):
        return {"state": "more", "sheets": [sheet], "short": "Its note says more than a drop", "why": f'the note says "{printed}"' + (f', and the word reader reads "{seen}" there' if picture_adds(row) else "") + ", which is more than a plain drop to a fixture"}
    return {"state": "plain", "sheets": [sheet], "why": "", "short": "", "alike": not seen or bool(_DROP.search(seen.upper()))}


def _others_go_down(row: Dict[str, Any]) -> bool:
    """Whether the note of a drop takes another pipe of the same tag down: "CW UP & DN" over "HW DROP"."""
    ends = {t for t, _s in drops_of(row)}
    return any(Z.DOWN in p["ways"] and p["text"] not in ends for p in Z.note_lines(row))


#: what `settle` writes on a row, each time anew
_SETTLED = ("drops_on", "drops_end", "drops_said", "drops_called", "drops_by", "drops_open", "drops_short", "drops_ask", "drops_drawn")


def _own_circles(row_: Sequence[Any], r: Dict[str, Any], line: str, service: str) -> List[Any]:
    """The circles of a row that one line of its note is of, once every circle has its own; [] while that is not known: any of them may be it then."""
    from lib import plan_sleeve_rows as R
    shown = lambda m: m.group and m.shown and R.can_order(m)                                                  # noqa: E731
    if not all(m.service or shown(m) for m in row_):
        return []
    own = lambda m: R.texts(m.rows[0])[m.shown[0]] == line if shown(m) else m.service == service                   # noqa: E731
    mine = [m for m in row_ if own(m)]
    return _Own(mine, [m for m in row_ if not any(m is x for x in mine)]) if mine else []


def again(S, readings: Optional[Sequence[dict]], drops: List[Dict[str, Any]], reach_in: float) -> List[Dict[str, Any]]:
    """`drops` (of `settle`) after the order of the rows became known: a drop of such a row is looked at where its own circle stands, and no more where the circle beside it does."""
    rows: Dict[tuple, List[Any]] = defaultdict(list)
    for floor, ms in S.marks.items():
        for m in ms:
            if m.rows and m.rows[0].get("tag_at"):
                rows[(floor, str(m.rows[0].get("plumbing_page_id")), tuple(m.rows[0]["tag_at"]))].append(m)
    new = settle(S, readings, None, reach_in, only=[m for ms in rows.values() if len(ms) > 1 for m in ms if any(_own_circles(ms, r, line, sv) for r in m.rows for line, sv in drops_of(r))])
    key = lambda x: (x["floor"], x["page"], tuple(x["note_at"]), x["line"])                                     # noqa: E731
    done = {key(x) for x in new}
    return [x for x in drops if key(x) not in done] + new


def settle(S, readings: Optional[Sequence[dict]] = None, tag_of=None, reach_in: float = 6.0, told=None, only: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
    """Every DROP of the set S (lib.plan_sleeve_places._Set): [{"floor", "sheet", "page", "note_at", "tags", "service", "line", "plain", "state", "said", "proofs", "missing", "looked", "shown",
    "no_numbers"}]. `told` (lib.plan_drops_told.Told): what the finished sleeve drawing says of each, with a person's answer; it goes before what is worked out here. `readings`: lib.plan_riser_sizes.read of the riser sheets, None when the reading did not keep them. `tag_of(mark)`: the numbers a riser is known by.
    `only`: pipes that were settled before it was known which circle of their row each one is; they are settled again, each at its own place (`again`)."""
    D = Diagrams(readings, getattr(S, "rank", None))
    have: Dict[str, set] = {}
    tag_of = tag_of or (lambda m: list(m.tags or ()) or ([m.read_tag] if getattr(m, "read_tag", None) else []))
    out: List[Dict[str, Any]] = []
    done: Dict[tuple, Dict[str, Any]] = {}

    def of_row(floor, r, row_, tags, named):
        """`tags`: what the riser is called; `named`: every number its tag prints, which is what it is looked for by."""
        k = (floor, str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or r.get("stack_at") or ()), tuple(sorted(tags)), tuple(drops_of(r)))
        if k not in done:
            ends, said_, called, open_, short_, by_, ask_, drawn, notes, on_ = [], {}, [], {}, {}, {}, [], {}, {}, {}
            if floor not in have:
                have[floor] = numbers_on(S, floor, tag_of)
            beside = r["drops_beside"] if "drops_beside" in r else _others_go_down(r)          # (a row whose order is known has its own line only)
            for line, sv in drops_of(r):
                mates = _own_circles(row_, r, line, sv) or row_
                note = notes[line] = (r.get("drops_note") or {}).get(line) or _note(r, line)                # what was said of the whole note holds for a line of it
                place = _place(S, floor, mates, named, sv, tag_of, r, row_, have[floor])
                dia, low = D.shows(sorted(tags), sv, floor, have[floor]), _below(S, floor, mates, named, sv, reach_in, tag_of, have[floor])
                signs = against(S, D, floor, mates, named, sv, reach_in, tag_of, have[floor], beside)
                got = proofs(sv, note, place, dia, low, signs)
                asks = may_ask(note, place, dia, low, got["state"], signs)
                got = told.settled(got, [(m.page, m.at) for m in mates if m.at], floor, sv) if told else got
                x = {"floor": floor, "sheet": r.get("plumbing_sheet"), "page": str(r.get("plumbing_page_id")), "note_at": list(r.get("tag_at") or ()), "tags": sorted(tags), "service": sv, "line": line,
                     "plain": note["state"] == "plain", "shown": {"plan": low["up"], "diagrams": dia["sheets"] if dia["state"] == "goes_on" else []},
                     "looked": {"note": note["state"], "place": place["state"], "diagram": dia["state"], "below": low["state"]},
                     "riser": low.get("riser"),
                     "ask": asks, "signs": [s["why"] for s in signs], "now": signs[0]["short"] if signs else got["short"] or None,
                     "no_numbers": D.without_numbers(sv, floor), "at": [list(m.at) for m in mates if m.at], **got, "said": said_of(line, r.get("plumbing_sheet"), got),
                     "short": short_of(sv, got) if got["state"] == "open" else None}
                out.append(x)
                ask_ += [line] if x["ask"] else []
                if x["state"] in NO_HOLE:
                    by_[line] = list(dict.fromkeys(str(q) for pf in got["proofs"] for q in pf["sheets"]))
                    ends.append(line)
                    said_[line] = x["said"]
                    called += [line] if x["state"] == "called" else []
                elif x["state"] == "open":
                    open_[line], short_[line] = x["said"], x["short"]
                else:
                    on_[line] = on_words(x)
                    if not low["up"]:
                        drawn[line] = dia["sheets"]
            done[k] = {"drops_beside": beside, "drops_note": notes, **({"drops_end": ends, "drops_said": said_, "drops_called": called, "drops_by": by_} if ends else {}), **({"drops_open": open_, "drops_short": short_} if open_ else {}), **({"drops_ask": ask_} if ask_ else {}), **({"drops_drawn": drawn} if drawn else {}), **({"drops_on": on_} if on_ else {})}
        return done[k]

    for floor, ms in S.marks.items():
        rows = defaultdict(list)
        for m in ms:
            for r in m.rows or ():
                rows[(str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))].append(m)
        for m in ms:
            if only is not None and not any(m is x for x in only) or not any(drops_of(r) for r in m.rows or ()):
                continue
            was = any(r.get("drops_end") for r in m.rows)
            m.rows = [dict({k: v for k, v in r.items() if k not in _SETTLED}, **of_row(floor, r, rows[(str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))] if r.get("tag_at") else [m], set(tag_of(m)), set(printed(m, tag_of)))) for r in m.rows]
            if was or any(r.get("drops_end") for r in m.rows):
                ways = [Z.ways_of(r, m.service) for r in m.rows]
                m.ways = next((w for w in ways if w), None)
                if m.group:
                    m.some = Z.row_ways(m.rows[0])[1]
    for floor, xs in S.loose.items() if only is None else ():
        for x in xs:
            r = x["row"]
            if r.get("record_type") == "stack" and drops_of(r):
                mine = {t for t in [_loose_tag(x)] if t}
                x["row"] = dict(r, **of_row(floor, r, [], mine, mine))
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


def sheets_of(tracks: Sequence[Tuple[str, List[dict]]], open_page) -> Tuple[Any, Any, Dict[str, str], Dict[str, Dict[str, Any]]]:
    """What `stamp` asks of the drawings, the first two read only when a drop is there: (the riser sheets, the scale of the architect's plans, {page id: title}, {set: what
    `of_the_set` says of its sheets})."""
    pages = [p for _t, ps in tracks for p in ps]

    def scales(ids):
        from lib.plan_sleeves import plan_scales
        return plan_scales(tracks, ids, open_page)

    def risers():
        from lib.plan_riser_sizes import sheets
        return sheets(pages, open_page)
    return risers, scales, {str(p.get("page_id")): p.get("sheet_title") for p in pages}, {t: of_the_set(ps) for t, ps in tracks}


def of_the_set(pages: Sequence[dict]) -> Dict[str, Any]:
    """What the list of a set's sheets says for its drops: the floors that have a plan, and the plumbing plans, used or not. A plan nobody read is not a plan that draws nothing."""
    from lib import plan_sleeve_places as P
    return {"named": P.named_floors(pages), "unused": P.unused_sheets(pages), "titled": P.plumbing_plans(pages)}


def stamp(rows: Sequence[Dict[str, Any]], risers: Any = None, scales: Any = None, titles: Optional[Dict[str, str]] = None, sets: Optional[Dict[str, Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """The rows of the pipe step, with "drop" on a circle that has no hole on any floor the row is for: {"line", "service", "state", "why"}, "state" as `settle` says it ("ends", or "called"
    where one of its floors is), and with "drop_goes_on" (the words for it) on one that the drawings show going on through every such floor. A drop that ends runs from the ceiling of its floor to the fixture, and through no slab. This is what the drawings alone say, when they are read; what the finished
    sleeve drawing says of a pipe later, with a row's own circles and a person's answers, goes before it in the takeoff, the clash list and the 3D (lib.plan_drops_told).
    `sets`: {set: `of_the_set`}. `risers()`: lib.plan_riser_sizes.read of the riser sheets, and `scales(page ids)`: {architect's page id: points an inch}; both asked for only when a drop is there."""
    todo = [(i, r, d[0]) for i, r in enumerate(rows) for d in [_pure(r)] if d]
    if not todo:
        return list(rows)
    from lib import plan_sleeve_places as P
    read, ppi, out = risers() if callable(risers) else risers, scales({p for r in rows for p in [_arch_page(r)] if p}) if callable(scales) else scales, list(rows)
    where = lambda v: tuple(round(float(q), 2) for q in v or ())                                                      # noqa: E731
    for track in {r.get("track") for _i, r, _d in todo}:
        got: Dict[tuple, Dict[str, dict]] = defaultdict(dict)
        told = (sets or {}).get(track) or {}
        S = P._Set([r for r in rows if r.get("track") == track], [], ppi or {}, dict(titles or {}), None, None, told.get("named") or ())
        S.unused, S.titled = told.get("unused"), told.get("titled")
        for x in settle(S, read or []):
            for tag in x["tags"]:
                got[(x["page"], where(x["note_at"]), tag, x["line"])][x["floor"]] = x
        for i, r, (line, sv) in (t for t in todo if t[1].get("track") == track):
            by = got.get((str(r.get("plumbing_page_id")), where(r.get("tag_at")), r["tag_id"], line)) or {}
            if by and set(floors_of(r)) <= set(by) and all(x["state"] == "through" for x in by.values()):
                out[i] = dict(r, drop_goes_on="; ".join(dict.fromkeys(on_words(x) for x in by.values())))
            elif by and set(floors_of(r)) <= set(by) and all(x["state"] in NO_HOLE for x in by.values()):
                why, called = list(dict.fromkeys(pf["why"] for x in by.values() for pf in (x["proofs"][-1:] if x["state"] == "ends" else x["proofs"][1:2]))), any(x["state"] == "called" for x in by.values())
                out[i] = dict(r, drop={"line": line, "service": sv, "state": "called" if called else "ends", "why": f"{r.get('plumbing_sheet')} says \"{line}\", and {' and '.join(why)}: "
                                       + ("it is taken to end at the fixture, to be checked" if called else "it comes down from the ceiling and ends at the fixture")})
    return out


def on_words(x: Dict[str, Any]) -> str:
    """What shows that a drop goes on through the slab: a plan under it, riser diagrams, or both."""
    low, dia = x["shown"]["plan"], x["shown"]["diagrams"]
    by = ([f"{low['plan']} says \"{low['line']}\" under it"] if low else []) + ([f"riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} draw{'' if len(dia) > 1 else 's'} it through this floor"] if dia else [])
    return f"{x['sheet']} says \"{x['line']}\", and {' and '.join(by) or 'the drawings take it on'}: it goes on through the floor"


def mislabeled(x: Dict[str, Any]) -> str:
    """What is said to the engineer of a drop that goes on through the slab."""
    low, dia = x["shown"]["plan"], x["shown"]["diagrams"]
    at = f" at {'/'.join(x['tags'])}" if x["tags"] else ""
    bare = [s for s in x["no_numbers"] if s not in dia]
    if low:
        by = [f"{low['plan']} says \"{low['line']}\" {'at the same riser' if low['by'] == 'tag' else 'at the same place'}"]
        by += [f"riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} draw{'' if len(dia) > 1 else 's'} it through this floor"] if dia else []
        why = f"But {', and '.join(by)}: the pipe goes through this slab, and the note should say DN"
    else:                                                    # no plan shows it: that is said, for it is the diagram's word against the plan's
        why = (f"But riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} draw{'' if len(dia) > 1 else 's'} it through this floor, and no plan that was read shows that. The hole is drawn. If the diagram is right, the note should say DN; "
               "if the plan is, it needs no hole. Which is right?")
    return (f"{x['sheet']} says \"{x['line']}\"{at}, and a drop ends at its fixture. {why}"
            + (f"{'. ' if low else ' '}{' and '.join(bare)} print{'' if len(bare) > 1 else 's'} no riser numbers, so {'they' if len(bare) > 1 else 'it'} could not be matched to this riser" if bare else ""))


def two_numbers(x: Dict[str, Any]) -> str:
    """What is said to the engineer of a drop over a riser of another number that the floor below sends up."""
    from lib.plan_sleeve_places import feet
    u = x["riser"]
    me, it = f"riser {'/'.join(x['tags'])}" if x["tags"] else "a pipe without a number", f"riser {u['tag']}" if u["tag"] else "a riser without a number"
    return (f"{x['sheet']} says \"{x['line']}\" at {me}, and {u['plan']} sends {it} up {'at the same place' if u['here'] else feet(u['away']) + ' away, with nothing on this floor over it'} (\"{u['line']}\"). "
            f"Are they one pipe with {'two numbers' if x['tags'] and u['tag'] else 'one number missing'}? If they are, it goes through this slab, and the note should say DN")


def _said(floor: str) -> str:
    from lib import plan_sleeve_titles as N
    return N.said(floor)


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
    """The doubt at a hole the plans show and a riser diagram does not. `plans`: the sheets that do show it going through; a note that only says DROP does not."""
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
        plans = sorted({p for s in ss for p in s["ended"].get("plans") or (s["source"]["sheet"], s["source"].get("below_sheet")) if p})
        dia = sorted({x for s in ss for x in s["ended"]["sheets"]})
        tag = lambda how: sorted({s["ended"]["tag"] for s in ss if s["ended"]["how"] == how}, key=_key)       # noqa: E731
        over, at = tag("above"), tag("at")
        open_ = sorted({t for s in sleeves if str(s["service"]).startswith("one of ") and sv in str(s["service"]) for t in RT.split(s.get("tag")) if t not in over + at and ended(D, [t], sv, floor)}, key=_key)
        name = f"Riser{'s' if len(over + at) > 1 else ''} {_and(sorted(over + at, key=_key))}"
        from_above = sv in SUPPLY and all(s["passes"]["basis"] == "both_floors" for s in ss)
        text = (f"{name}: the riser diagrams ({_and(dia)}) feed the {sv} from above and end it on the {here}; the plans ({_and(plans)}) feed it from below. Which is right? If the diagrams are, these risers need no hole in the {here} slab"
                if from_above else
                f"{name}: {_and(plans)} show{'s' if len(plans) == 1 else ''} the {sv} going through the {here} slab, and riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)} end{'s' if len(dia) == 1 else ''} it "
                + (f"above the floor{f' (at {_and(at)} exactly at the floor line)' if at else ''}" if over else "exactly at the floor line") + f". Which is right? If the diagram is, these risers need no {sv} hole in the {here} slab")
        if open_:
            text += f". The same holds for {_and(open_)}, where the plan does not tell which pipe of the row is the {sv}"
        half = sorted({t for s in sleeves if s["service"] == sv for t in RT.split(s.get("tag")) if D.one_stops(t, sv, floor)}, key=_key)
        if half:
            text += f". At {_and(half)} the diagram ends one of the pipes side by side here and takes the other on: which one is the {sv} could not be read"
        out.append({"ids": [s["id"] for s in ss], "kind": "diagram", "text": text})
    for x in drops:
        if x["floor"] != floor or not (x["state"] == "through" and x["plain"] or x["state"] == "open" and x["riser"]):
            continue
        near = [s for s in sleeves if s["source"]["sheet"] == x["sheet"] and (RT.same(RT.split(s.get("tag")), x["tags"]) or any(math.dist(s["at_pt"], p) <= 0.5 for p in x["at"]))]
        mine = [s for s in near if s["service"] == x["service"]] or [s for s in near if x["service"] in str(s["service"])]
        if mine:
            out.append({"ids": [s["id"] for s in mine], "kind": "label", "text": mislabeled(x) if x["state"] == "through" else two_numbers(x)})
    return out


# ── the one question ───────────────────────────────────────────────────────

#: one question for every drop of a set that stays open: its id, and the ids of those that come later begin with it (lib.plan_sleeve_said)
QUESTION = "drops"


def spot(floor: str, service: Optional[str], at: Sequence[float], tag: Optional[str], line: str, sheet: Any, note: Optional[dict] = None) -> Dict[str, Any]:
    """One place of the question. Its id is made of the place. `note`: where its sheet prints the note (lib.plan_sleeve_looks.note_of)."""
    import hashlib
    at = [round(float(v), 2) for v in at]
    return {"id": hashlib.sha1(f"{floor}|{service}|{tag}|{round(at[0])}|{round(at[1])}".encode()).hexdigest()[:10], "floor": str(floor), "service": service, "at_pt": at, "tag": tag, "line": line, "sheet": sheet, **({"note": note} if note else {})}


def set_aside(S, answers: Optional[Dict[str, Any]], over: Optional[List[dict]] = None) -> Dict[str, List[str]]:
    """{id of an answer: [what of it no longer counts, and what the drawings show now]}. A person's word about a drop never goes against the sheets: where a later reading shows more than
    the one the answer was given on, that is said with the answer, and not only done. `over` takes each place where a person said that the pipe ends and its hole stands again."""
    from lib import plan_sleeve_said as SD
    out: Dict[str, List[str]] = {}
    for qid, rec in ((answers or {}).get(SD.KEY) or {}).items():
        by: Dict[str, List[str]] = defaultdict(list)
        for floor, sv, at, said in rec["places"] if qid.split(":")[0] == QUESTION else ():
            here = lambda p, page: math.dist(p, at) <= SD.SAME_IN * (S.scales.get(str(page)) or 1.0)                  # noqa: E731
            marks = [m for m in S.marks.get(floor, ()) if m.at and here(m.at, m.page)]
            pages = {str(m.page) for m in marks}
            x = next((x for x in S.drops if x["floor"] == floor and x["service"] == sv and any(here(p, page) for p in x["at"] for page in pages)), None)
            if said not in ("ends", "through") or x is not None and (x["ask"] or x["state"] in NO_HOLE and said == "ends" or x["state"] == "through" and said == "through"):
                continue
            tag = next((t for t in (x or {}).get("tags") or [t for m in marks if m.service == sv for t in m.tags or ()]), None)
            note = next((" / ".join(n) for m in marks if m.service == sv for r in m.rows or () for n in [note_of(r)[:4]] if n), None)
            why = (x["proofs"][-1]["why"] if x["state"] in NO_HOLE else x["now"] or "the drawings now show more there") if x else f'the plan now says "{note}" there' if note else "no pipe marked DROP stands there now"
            by[why].append(f"{tag or sv or 'the pipe'} on the {_said(floor)}")
            if over is not None and said == "ends":
                over.append({"floor": floor, "service": sv, "at": at, "by": str(rec.get("by") or "a person"), "on": rec.get("at"), "what": f"{tag or 'the ' + str(sv or 'pipe')} ends here. That no longer counts, and its hole is drawn: {why}. Which is right?"})
        if by:
            out[qid] = [f"No longer counts for {_and(list(dict.fromkeys(v)))}: {why}." for why, v in by.items()]
    return out


def where_words(floors: Sequence[str]) -> str:
    """on the 2nd floor | on floors 2 to 4 | on the 2nd floor, the 4th floor and the roof"""
    fs = list(floors)
    if len(fs) > 1 and all(f.isdigit() for f in fs):
        ns = sorted(map(int, fs))
        return f"on floors {ns[0]} {'to' if len(ns) > 2 else 'and'} {ns[-1]}" if ns == list(range(ns[0], ns[-1] + 1)) else f"on floors {_and(list(map(str, ns)))}"
    return "on " + _and([f"the {_said(f)}" for f in fs])


def question(qid: str, spots: Sequence[Dict[str, Any]], floors: Sequence[str], again: str = "") -> Dict[str, Any]:
    """The one card for all these drops, floor by floor. `floors`: the set's floors, lowest first. The answer: "yes", they all end; the ids of those that go through; "not_sure"."""
    order = {f: i for i, f in enumerate(floors)}
    spots = sorted(spots, key=lambda s: (order.get(s["floor"], len(order)), _key(s["tag"] or ""), s["at_pt"]))
    n, on = len(spots), list(dict.fromkeys(s["floor"] for s in spots))
    choices = [dict(s, label=_said(s["floor"])) for s in spots]
    return {"id": qid, "text": f"{n} pipes {where_words(on)} are marked DROP. Do they end at the fixtures?" if n > 1 else f"1 pipe {where_words(on)} is marked DROP. Does it end at its fixture?",
            "why": "a pipe that ends at its fixture needs no hole in the slab. For these the sheets do not settle it, and the list says why at each. If you are not sure, leave them: they stay to confirm" + again,
            "choices": choices, "places": [{k: s[k] for k in ("id", "floor", "service", "at_pt")} for s in spots], "at_pt": None, "answer": None}


__all__ = ["settle", "stamp", "sheets_of", "Diagrams", "ended", "ended_words", "for_the_engineer", "apart", "lines_of", "plain", "note_of", "proofs", "against", "set_aside", "said_of", "read_by_picture", "NOTE", "PLACE", "DIAGRAM", "BELOW", "floors_of", "mislabeled", "two_numbers", "SUPPLY", "NO_HOLE", "QUESTION", "question", "spot", "with_unopened", "short_of"]
