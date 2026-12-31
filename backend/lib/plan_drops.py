"""A PIPE THAT DROPS TO ITS FIXTURE AND ENDS THERE: one answer for the sleeves, the takeoff, the clash check and the 3D view.

HW DROP or CW DROP beside a riser: the pipe runs in the ceiling of that floor and drops inside the wall to the fixture. It ends there and needs no hole in the
slab. DN is a pipe that goes on through the slab. Some notes say DROP of a pipe that does go on.

WHAT A PIPE WITH A MARK ON THE PLAN HAS IS A HOLE, TO CONFIRM. A drop loses it in one way alone: `proofs` gives a whole list of what shows it, each with its sheet.
  the plan      the whole note is a plain drop in known words (`plain`), read from the drawing's own letters, and no other note, mark or riser number stands at the pipe;
  and one of
  "ends"        the riser diagram, read for this pipe (this floor's line, the riser's number, its service, one pipe and no more), ends it on this floor;
  "ends"        for water, no diagram of the set may show it another way, and the plan of the floor below was read whole and draws nothing there that could be it;
  "called"      for water, the set has no riser diagram for it at all, and nothing unknown stands there on the floor below, or the set has no plan of that floor.
                It has no hole, and stands in the list to be checked.
What is missing of that keeps the hole, and the sentence at it names what is missing. Where a drawing shows the pipe going on ("through": the plan of the floor below
sends a pipe of that service UP at the same riser, by its tag or its place, or the riser diagram takes it through this floor's line) the engineer is told of the label.
Only water and gas come to a fixture from above. The DROP of a drain runs from the fixture down, through the slab, and is left as it was.

    settle(S)  -> the rows of the set take the answer with them: "drops_end" (the lines without a hole: lib.plan_sleeve_sizes reads no way in them), "drops_said"
                  ({line: the words for it}) and "drops_open" ({line: why its hole is to be confirmed}). Returns every drop, with what was looked at.

Pure: a set of rows in, plain data out."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
        self.kept = readings is not None
        self.by: Dict[Tuple[str, str], List[Tuple[str, dict]]] = defaultdict(list)
        self.bare: List[Tuple[str, List[str], List[str]]] = []
        self.sheets: List[Tuple[str, dict, List[dict]]] = []
        for r in readings or ():
            self.sheets.append((str(r.get("sheet")), r, list(r.get("diagrams") or ())))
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

    def without_numbers(self, service: str, floor: str) -> List[str]:
        return sorted({s for s, sv, fl in self.bare if service in sv and floor in fl})

    def shows(self, tags: Sequence[str], service: str, floor: str) -> Dict[str, Any]:
        """{"state", "sheets", "why", "riser"} of a pipe at a floor's line, one of DIAGRAM. `why`: what of the diagram is missing or what it shows, in words. `riser`: a diagram draws this
        very riser. What a diagram says against the pipe's end goes before what another says for it; an end that is shown goes before a sheet that could not be read."""
        if not self.kept:
            return {"state": "not_kept", "sheets": [], "why": "the riser diagrams were not kept with this reading", "riser": False}
        from lib import plan_riser_sizes as RS
        tags, lone = [str(t) for t in tags], defaultdict(list)
        note = lambda state, sheet, why="", riser=False: lone[state].append((sheet, why, riser))                       # noqa: E731
        here = f"the {_said(floor)}"
        for sheet, r, ds in self.sheets:
            may = RS.draws(r.get("title")) if r.get("title") else ()
            if not ds:
                if not may or service in may:
                    note("unread", sheet, str(r.get("why") or "it could not be read"))
                continue
            for d in ds:
                named = list(d.get("services") or ())
                qs = [q for q in d.get("risers") or () if str(q.get("tag")) in tags]
                mine = [q for q in qs if q.get("service") == service]
                if named and service not in named and not mine:
                    continue
                on = floor in (d.get("floors") or ())
                for q in mine:
                    ends = [e for e in q.get("stops") or () if e["floor"] == floor]
                    pipes = {e.get("pipes") for e in ends}
                    if any(e["how"] == "one" for e in ends):
                        note("one", sheet, f"draws two pipes side by side at this riser: one ends on {here} and the other goes on, and which of them is the {service} could not be told", True)
                    elif floor not in (q.get("lines") or {}):
                        note("elsewhere", sheet, f"has no line of {here} that could be read", True)
                    elif not ends:
                        note(*(("goes_on", sheet) if floor in (q.get("passes") or ()) else ("partly", sheet, f"shows this riser, and not where its {service} ends", True)))
                    elif q.get("goes_on"):
                        note("partly", sheet, f"takes this pipe on under {_and(q['goes_on'])}", True)
                    elif pipes != {1}:
                        note("partly", sheet, f"draws {max(pipes)} pipes of this riser side by side there, and which is the {service} could not be told" if None not in pipes else
                             "was read before the app counted the pipes it draws side by side at this riser", True)
                    else:
                        note("ends", sheet, "ends it on this floor", True)
                for q in qs if not mine else [q for q in qs if not q.get("service")]:
                    if q.get("service"):
                        note("partly", sheet, f"shows this riser, and which of its pipes is the {service} could not be told", True)
                    elif not on:
                        note("elsewhere", sheet, f"has no line of {here} that could be read", True)
                    elif named:
                        note("partly", sheet, "shows this riser, and the app could not read its pipe there", True)
                    else:
                        note("partly", sheet, "shows this riser, and its title does not say which pipes it draws", True)
                if qs:
                    continue
                like = sorted({str(q["tag"]) for q in d.get("risers") or () for t in tags if re.fullmatch(re.escape(t) + r"[-.\s]?[A-Z]", str(q["tag"]))}, key=_key)
                joined = any({f"{g.get('letters')}-{n}" for n in g.get("numbers") or ()} & set(tags) for g in d.get("together") or ())
                lost = [str(u.get("read") or "?") for u in d.get("unread_tags") or () if not u.get("services") or service in u["services"]]
                note(*(("unread", sheet, "prints no riser numbers") if not d.get("risers") else ("unread", sheet, "has a title that does not say which pipes it draws") if not named else
                       ("unread", sheet, "was not searched, because the plan's own riser number is not known") if not tags else
                       ("unread", sheet, "has a riser number that could not be read (" + _and([f'"{t}"' for t in dict.fromkeys(lost)][:3]) + ")") if lost else
                       ("unread", sheet, "draws this riser together with others") if joined else ("unread", sheet, f"shows {_and(like)} and not {_and(tags)}") if like else
                       ("not_on_it", sheet, f"shows no {service} at riser {_and(tags)}")))
        for state in ("one", "goes_on", "partly", "ends", "elsewhere", "unread", "not_on_it"):
            got = lone.get(state)
            if got:
                sheets, whys = sorted({x[0] for x in got}), list(dict.fromkeys(x[1] for x in got))
                each = [(w, sorted({x[0] for x in got if x[1] == w})) for w in whys]
                return {"state": "partly" if state == "elsewhere" else state, "sheets": sheets, "riser": any(x[2] for x in got),
                        "why": "; ".join(f"riser diagram {_and(on)}: {w}" if w.startswith(("no ", "it ", "its ")) else f"riser diagram {_and(on)} {w}" for w, on in each)}
        return {"state": "absent", "sheets": [], "why": "no riser diagram was found for it", "riser": False}


# ── what the plans show of a place ─────────────────────────────────────────

def _near(S, mates: Sequence[Any], page: Optional[str], at, reach_in: float) -> Optional[bool]:
    """Whether a point of a plan stands within reach of the pipe; None when that cannot be told."""
    for m in mates:
        ppi, sh = S.scales.get(str(m.page)), S.shift(m.page, page) if m.page and page else None
        if not ppi or not sh or not at:
            return None
        if math.dist(m.at, (at[0] - sh["dx"], at[1] - sh["dy"])) <= (reach_in + sh["err_in"]) * ppi:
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


def _place(S, floor: str, mates: Sequence[Any], tags: set, service: str, tag_of, row: Dict[str, Any]) -> Dict[str, Any]:
    """{"state", "why"} of the pipe's own place on its plan, one of PLACE."""
    sheet = row.get("plumbing_sheet")
    if not mates:
        return {"state": "unplaced", "why": "the pipe of its tag was not found on the plan"}
    if any(not S.scales.get(str(m.page)) for m in mates):
        return {"state": "unplaced", "why": "the scale of the plan could not be read"}
    other = lambda what: {"state": "other", "why": f"{what} at the same place"}                                         # noqa: E731
    beside = lambda page, at: _near(S, mates, page, at, AT_PLACE_IN) and not _near(S, mates, page, at, SAME_IN)       # noqa: E731
    for q in S.marks.get(floor, ()):
        if not any(q is m for m in mates) and (_near(S, mates, q.page, q.at, AT_PLACE_IN) if tag_of(q) else beside(q.page, q.at)) and (q.sheet == sheet or q.service in (None, service)):
            names = list(tag_of(q))
            return other(f"{q.sheet} draws " + (f"riser {'/'.join(names)}" if names else f"another {q.service} pipe" if q.service else "another pipe it does not name"))
    for x in S.loose.get(floor, ()):
        r = x["row"]
        if x.get("at_arch") and beside(_arch_page(r), x["at_arch"]) and x.get("service") in (None, service):
            return other(f"{r.get('plumbing_sheet')} draws a mark that could not be read")
        if r.get("record_type") == "stack" and r.get("tag_id") in tags and (x.get("service") or service) == service:
            said = " / ".join(note_of(r)[:4])
            return {"state": "other", "why": f"{r.get('plumbing_sheet')} has another tag {r['tag_id']}{f' that says {chr(34)}{said}{chr(34)}' if said else ''}, and its pipe was not found"}
    for sh, page, at in _others(S, floor):
        if at and beside(page, at):
            return other(f"{sh} draws a round mark that could not be told")
    return {"state": "alone", "why": ""}


def _up_below(S, low: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Optional[Dict[str, Any]]:
    """What the plan of the floor below draws going up at this riser: {"sheet", "line", "by": "tag" | "place"}."""
    found = []
    for q in S.marks.get(low, ()):
        line = next((t for r in q.rows for t in [_up(r, service)] if t), None) if q.rows and (q.service in (None, service)) else None
        if not line:
            continue
        if tags & set(tag_of(q)):
            found.append({"sheet": q.sheet, "line": line, "by": "tag"})
        elif not (tags and tag_of(q)) and mates and _near(S, mates, q.page, q.at, reach_in):          # both named, and not alike: another riser
            found.append({"sheet": q.sheet, "line": line, "by": "place"})
    for x in S.loose.get(low, ()):
        r = x["row"]
        if r.get("record_type") == "stack" and r.get("tag_id") in tags and (line := _up(r, service)):
            found.append({"sheet": r.get("plumbing_sheet"), "line": line, "by": "tag"})
    return min(found, key=lambda f: f["by"] != "tag", default=None)


def _below(S, floor: str, mates: Sequence[Any], tags: set, service: str, reach_in: float, tag_of) -> Dict[str, Any]:
    """{"state", "sheets", "why", "up"} of this riser's place on the plan of the floor below, one of BELOW."""
    low = S.below(floor)
    sheets = S.sheets.get(low) if low else None
    if not sheets:
        return {"state": "absent", "sheets": [], "why": "the set has no plan of the floor below", "up": None}
    names = _and(sorted({str(sh["sheet"]) for sh in sheets.values()}))
    got = lambda state, why, sheet=None, up=None: {"state": state, "sheets": [sheet or names], "why": f"{sheet or names}, the floor below, {why}", "up": up}          # noqa: E731
    up = _up_below(S, low, mates, tags, service, reach_in, tag_of)
    if up:
        return got("up", f"says \"{up['line']}\" at the same {'riser' if up['by'] == 'tag' else 'place'}", up["sheet"], up)
    for pid, sh in sheets.items():
        if sh["why_not"] or mates and _near(S, mates, sh["a_page"], (0.0, 0.0), 0.0) is None:          # "there" can be said only of a plan that lies under this one
            return got("unread", "could not be laid under this plan", str(sh["sheet"]))
        if pid not in S.looked.get(low, ()):
            return got("unread", "was not searched for pipes without a tag", str(sh["sheet"]))
    alike = {service} | ({"hot water", "hot water return"} if service.startswith("hot water") else set())
    may_be = lambda sv, group: not alike.isdisjoint(group or ()) or not group and (sv is None or sv in alike)          # noqa: E731
    marks, there = S.marks.get(low, ()), None
    for q in marks:
        if not may_be(q.service, q.group):
            continue
        same, close = tags & set(tag_of(q)), _near(S, mates, q.page, q.at, reach_in)
        if not same and close is None:
            return got("unread", "could not be laid under this plan", q.sheet)
        if (same or close) and not q.service and not q.group:
            return got("unknown", "draws a pipe there that could not be named", q.sheet)
        if same or close:
            there = there or got("there", f"draws a pipe there that may be this one ({'/'.join(tag_of(q)) or q.service})" + (" and goes up" if any(_up(r, service) for r in q.rows or ()) else ", and does not say that it goes up"), q.sheet)
    for x in S.loose.get(low, ()):
        r = x["row"]
        if may_be(x.get("service") or r.get("tag_system"), r.get("group_systems")) and (not r.get("tag_id") or r["tag_id"] in tags) \
                and not (x.get("at_arch") and _near(S, mates, _arch_page(r), x["at_arch"], reach_in) is False):
            if x.get("at_arch") and _near(S, mates, _arch_page(r), x["at_arch"], reach_in) is None:
                return got("unread", "could not be laid under this plan", str(r.get("plumbing_sheet")))
            return got("unknown", "draws a mark that could not be read" + (" there" if x.get("at_arch") else ", and where it stands is not known"), str(r.get("plumbing_sheet")))
    for sheet, page, at in _others(S, low):
        close = _near(S, mates, page, at, reach_in) if at else True
        if close is None:
            return got("unread", "could not be laid under this plan", sheet)
        if close:
            return got("unknown", "draws a round mark " + ("there that could not be told" if at else "that could not be told, and where it stands is not known"), sheet)
    if there:
        return there
    if low == BELOW_SLAB or not any(m.service in SUPPLY[:3] or set(m.group or ()) & set(SUPPLY[:3]) for m in marks):
        return got("silent", "draws no water pipes")
    return got("clean", "was read whole and draws no riser mark for it there")


def _arch_page(row: Dict[str, Any]) -> Optional[str]:
    v = row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id")
    return str(v) if v else None


# ── the one rule ───────────────────────────────────────────────────────────

NOTE = ("plain", "more", "picture")
PLACE = ("alone", "other", "unplaced")
DIAGRAM = ("absent", "not_kept", "unread", "partly", "one", "ends", "goes_on", "not_on_it")
BELOW = ("absent", "unread", "unknown", "there", "silent", "clean", "up")


def proofs(service: str, note: Dict[str, Any], place: Dict[str, Any], diagram: Dict[str, Any], below: Dict[str, Any]) -> Dict[str, Any]:
    """{"state", "proofs": [{"by", "sheets", "why"}], "missing": [words]}: THE ONLY WAY A HOLE GOES. Each of the four is {"state", "sheets", "why"} (NOTE, PLACE, DIAGRAM, BELOW). `state` is
    "ends" or "called" when `proofs` is whole and nothing is missing; "through" when a drawing takes the pipe on; else "open": the hole is kept, and `missing` is what to say."""
    if below["state"] == "up" or diagram["state"] == "goes_on":
        return {"state": "through", "proofs": [], "missing": []}
    missing = [x["why"] for x, good in ((note, "plain"), (place, "alone")) if x["state"] != good]
    have = [{"by": "note", "sheets": note["sheets"], "why": "called a drop on the plan"}]
    by = lambda what, x: {"by": what, "sheets": x["sheets"], "why": x["why"]}                                        # noqa: E731
    state = "open"
    if diagram["state"] == "ends":
        state, have = "ends", have + [by("diagram", diagram)]
    elif diagram["state"] not in ("absent", "not_on_it"):                          # it may show the pipe another way: nothing else decides
        missing.append(diagram["why"])
    elif service == GAS:
        missing.append(diagram["why"] + ", and only a riser diagram shows where a gas pipe ends")
    elif below["state"] == "clean":
        state, have = "ends", have + [by("below", below)]
    elif diagram["state"] == "absent" and below["state"] in ("absent", "silent"):
        state, have = "called", have + [by("no diagram", diagram), by("below", below)]
    else:
        missing += [diagram["why"], below["why"]]
    return {"state": "open", "proofs": [], "missing": missing} if missing else {"state": state, "proofs": have, "missing": []}


def said_of(line: str, sheet: str, got: Dict[str, Any]) -> Optional[str]:
    """The sentence of a drop: what shows its end, or what is missing for it."""
    if got["state"] == "through":
        return None
    if got["state"] == "ends":
        return f"{line} on {sheet}: ends at the fixture, so no hole; {got['proofs'][-1]['why']}"
    if got["state"] == "called":
        return f"{line} on {sheet}: called a drop on the plan; {got['proofs'][1]['why']}, so check"
    return f"{line} on {sheet}: called a drop on the plan, and whether it ends on this floor or goes on through the slab is not certain: {'; '.join(got['missing'])}"


def _note(row: Dict[str, Any], line: str) -> Dict[str, Any]:
    """{"state", "sheets", "why"} of the note, one of NOTE."""
    ls, seen, sheet = note_of(row), " / ".join(_picture(row)), str(row.get("plumbing_sheet"))
    printed = " / ".join(ls[:6])
    if line in {t for t, _s in from_picture(row)}:
        return {"state": "picture", "sheets": [sheet], "why": (f'the letters of the note were read as "{printed}", and' if ls else "the letters of the note could not be read;") + f' the word reader reads "{seen}" there'}
    if not plain(row):
        return {"state": "more", "sheets": [sheet], "why": f'the note says "{printed}"' + (f', and the word reader reads "{seen}" there' if picture_adds(row) else "") + ", which is more than a plain drop to a fixture"}
    return {"state": "plain", "sheets": [sheet], "why": ""}


def settle(S, readings: Optional[Sequence[dict]] = None, tag_of=None, reach_in: float = 6.0) -> List[Dict[str, Any]]:
    """Every DROP of the set S (lib.plan_sleeve_places._Set): [{"floor", "sheet", "page", "note_at", "tags", "service", "line", "plain", "state", "said", "proofs", "missing", "looked", "shown",
    "no_numbers"}]. `readings`: lib.plan_riser_sizes.read of the riser sheets, None when the reading did not keep them. `tag_of(mark)`: the numbers a riser is known by."""
    D = Diagrams(readings)
    tag_of = tag_of or (lambda m: list(m.tags or ()) or ([m.read_tag] if getattr(m, "read_tag", None) else []))
    out: List[Dict[str, Any]] = []
    done: Dict[tuple, Dict[str, Any]] = {}

    def of_row(floor, r, mates, tags):
        k = (floor, str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or r.get("stack_at") or ()), tuple(sorted(tags)))
        if k not in done:
            ends, said_, called, open_ = [], {}, [], {}
            for line, sv in drops_of(r):
                note, place = _note(r, line), _place(S, floor, mates, tags, sv, tag_of, r)
                dia, low = D.shows(sorted(tags), sv, floor), _below(S, floor, mates, tags, sv, reach_in, tag_of)
                got = proofs(sv, note, place, dia, low)
                x = {"floor": floor, "sheet": r.get("plumbing_sheet"), "page": str(r.get("plumbing_page_id")), "note_at": list(r.get("tag_at") or ()), "tags": sorted(tags), "service": sv, "line": line,
                     "plain": note["state"] == "plain", "shown": {"plan": low["up"], "diagrams": dia["sheets"] if dia["state"] == "goes_on" else []},
                     "looked": {"note": note["state"], "place": place["state"], "diagram": dia["state"], "below": low["state"]},
                     "ask": {"state": dia["state"], "sheets": dia["sheets"]} if got["state"] == "open" and note["state"] == "plain" and dia["riser"] else None,
                     "no_numbers": D.without_numbers(sv, floor), "at": [list(m.at) for m in mates if m.at], **got, "said": said_of(line, r.get("plumbing_sheet"), got)}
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
            if not any(drops_of(r) for r in m.rows or ()):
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
            if r.get("record_type") == "stack" and drops_of(r):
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


def sheets_of(tracks: Sequence[Tuple[str, List[dict]]], open_page) -> Tuple[Any, Any, Dict[str, str]]:
    """What `stamp` asks of the drawings, each read only when a drop is there: (the riser sheets, the scale of the architect's plans, {page id: title})."""
    pages = [p for _t, ps in tracks for p in ps]

    def scales(ids):
        from lib.plan_sleeves import plan_scales
        return plan_scales(tracks, ids, open_page)

    def risers():
        from lib.plan_riser_sizes import sheets
        return sheets(pages, open_page)
    return risers, scales, {str(p.get("page_id")): p.get("sheet_title") for p in pages}


def stamp(rows: Sequence[Dict[str, Any]], risers: Any = None, scales: Any = None, titles: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """The rows of the pipe step, with "drop" on a circle that is SHOWN to end at its fixture: {"line", "service", "why"}. The clash check and the 3D view go by it:
    such a pipe runs from the ceiling of its floor to the fixture, and through no slab. It is what `settle` says of the same rows, the "ends" of it alone, on every floor the row is for.
    `risers()`: lib.plan_riser_sizes.read of the riser sheets, and `scales(page ids)`: {architect's page id: points an inch}; both asked for only when a drop is there."""
    todo = [(i, r, d[0]) for i, r in enumerate(rows) for d in [_pure(r)] if d]
    if not todo:
        return list(rows)
    from lib import plan_sleeve_places as P
    read, ppi, out = risers() if callable(risers) else risers, scales({p for r in rows for p in [_arch_page(r)] if p}) if callable(scales) else scales, list(rows)
    where = lambda v: tuple(round(float(q), 2) for q in v or ())                                                      # noqa: E731
    for track in {r.get("track") for _i, r, _d in todo}:
        got: Dict[tuple, Dict[str, dict]] = defaultdict(dict)
        S = P._Set([r for r in rows if r.get("track") == track], [], ppi or {}, dict(titles or {}))
        for x in settle(S, read or []):
            for tag in x["tags"]:
                got[(x["page"], where(x["note_at"]), tag, x["line"])][x["floor"]] = x
        for i, r, (line, sv) in (t for t in todo if t[1].get("track") == track):
            by = got.get((str(r.get("plumbing_page_id")), where(r.get("tag_at")), r["tag_id"], line)) or {}
            if by and set(floors_of(r)) <= set(by) and all(x["state"] == "ends" for x in by.values()):
                why = list(dict.fromkeys(x["proofs"][-1]["why"] for x in by.values()))
                out[i] = dict(r, drop={"line": line, "service": sv, "why": f"{r.get('plumbing_sheet')} says \"{line}\", and {' and '.join(why)}: it comes down from the ceiling and ends at the fixture"})
    return out


def mislabeled(x: Dict[str, Any]) -> str:
    """What is said to the engineer of a drop that goes on through the slab."""
    low, dia = x["shown"]["plan"], x["shown"]["diagrams"]
    at = f" at {'/'.join(x['tags'])}" if x["tags"] else ""
    by = [f"{low['sheet']}, the floor below, says \"{low['line']}\" {'at the same riser' if low['by'] == 'tag' else 'at the same place'}"] if low else []
    by += [f"{' and '.join(dia)} draw{'' if len(dia) > 1 else 's'} it through this floor"] if dia else []
    bare = [s for s in x["no_numbers"] if s not in dia]
    return (f"{x['sheet']} says \"{x['line']}\"{at}, and a drop ends at its fixture. But {', and '.join(by)}: the pipe goes through this slab, and the note should say DN"
            + (f". {' and '.join(bare)} print{'' if len(bare) > 1 else 's'} no riser numbers, so {'they' if len(bare) > 1 else 'it'} could not be matched to this riser" if bare else ""))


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
    """One item for the drops whose riser a diagram shows without telling whether the pipe ends: the same words on every floor, with every riser and every floor of it."""
    from lib import plan_floor_order as FO
    from lib import plan_sleeve_titles as N
    by: Dict[tuple, List[dict]] = defaultdict(list)
    for x in drops:
        if x.get("ask"):
            by[(x["service"], tuple(x["ask"]["sheets"]), x["ask"]["state"] == "one")].append(x)
    out = []
    for (sv, dia, one), xs in sorted(by.items()):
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
        these, shows = "these risers" if many else "this riser", f"riser diagram{'s' if len(dia) > 1 else ''} {_and(dia)}"
        out.append({"ids": ids, "kind": "diagram", "text":
                    f"{_and(plans)} say{'s' if len(plans) == 1 else ''} {_and(words)} at {'risers' if many else 'riser'} {where}; {shows} " + (
                        f"draw{'s' if len(dia) == 1 else ''} two pipes side by side at {these}, one that ends there and one that goes on, and the app could not read which is the {sv}. Does it go through the floor?" if one else
                        f"show{'s' if len(dia) == 1 else ''} {these}, but the app could not read where the {sv} ends. Does it go through the floor?")})
    return out


__all__ = ["settle", "stamp", "sheets_of", "Diagrams", "ended", "ended_words", "for_the_engineer", "apart", "lines_of", "plain", "note_of", "proofs", "said_of", "read_by_picture", "NOTE", "PLACE", "DIAGRAM", "BELOW", "floors_of", "mislabeled", "SUPPLY", "NO_HOLE"]
