"""THE PLUMBER'S RISERS: how many, by service and size, and how many feet they run up the building.

Two drawings show a riser: the plumbing plan of a floor (its tag, its service, which way it goes) and the riser diagram (its tag, its
service, the floors it passes). Each was read before (lib.plan_stacks, lib.plan_riser_sizes, lib.plan_pipe_names) and kept with the
sleeve step's reading. Here they are laid beside each other, and nothing is read again:

  COUNTED      riser NUMBERS: the plan and the riser diagram both show that number and that service at the same floor.
  PIPES        a pipe that steps aside may go on under another number (P-2, lower down P-B). Where the diagram's drawn lines join the two it is said
               as a fact; where the floors and the ends only fit, it is said as "may be", with how many pipes the numbers are then.
  ONE DRAWING  only the plans, or only the diagram, show it: it is not in the count, the count is "at least", and the reason names it.
  TWO FLOORS   a plumbing sheet that draws the plans of several floors says which risers there are and not on which floor. A number the diagram
               takes through every floor of that sheet is counted, and so is one that stands on the diagram and on two such sheets: it is there,
               whichever floors they are. The count is "at least", and none of its feet or sizes come from the sheets.
  UNREAD       a count is exact only when nothing that was not read could be one of its risers: an upright pipe without a readable number, a
               number on the diagram with no pipe tied to it, a tag on a plan with no readable service. Each takes the exactness from every
               service it could be of, and is named once.
  FEET         a storey counts when both drawings take the riser through the floor under it AND the floor over it. Its height is the
               floor to floor the set's own level marks print, or the one a person entered; never a guess. A piece that starts or
               stops inside a storey is not measured, so feet are always "at least".
  SIZE         the one printed at that storey, on the diagram or on the plan. Two different ones are a contradiction: both are said
               with their sheets, and the feet stand under no size.

Pipe that lies flat is on no riser diagram and is not measured: that is said, never left to be assumed.
"""
from __future__ import annotations

import re
from collections import Counter, OrderedDict, defaultdict
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from lib import plan_pipe_lists as PL
from lib import plan_riser_tags as RT

#: the trade these lines stand under (lib.plan_takeoff_trades.STACKS), and the two bases they are told apart by
TRADE = "Plumbing stacks"
COUNT_BASIS = "Risers on the plans and the riser diagram"
FEET_BASIS = "Riser feet, whole storeys"
BASES = (COUNT_BASIS, FEET_BASIS)
BELOW_SLAB = "BELOW_SLAB"
NO_FLAT_PIPE = "pipe that lies flat (mains, branches, runs to the fixtures) is not measured: only the upright risers are"
#: names said in one sentence before it says how many more there are (the details sheet of the workbook names every one)
MOST_NAMES = 14
#: two pipes joined by a level line end at one height; with a slanted fitting at each end they differ by a small part of the storey they stand in
NEAR_END = 0.2
#: kinds of difference said in one sentence before the workbook takes over
MOST_ALIKE = 8
#: numbers that go on under another one, said in a row
MOST_JOINS = 4
ORDER = ("cold water", "hot water", "hot water return", "sanitary", "vent", "storm", "gas")


class Riser(NamedTuple):
    tag: str
    service: str
    plan: Dict[str, Dict[str, Any]]          # floor -> {"sheets", "ways", "up", "down"}
    diagram: List[Dict[str, Any]]            # {"sheet", "passes", "sizes", "doubt"}
    state: str                               # "both" | "plan" | "diagram" | "joined"
    at: Tuple[str, ...]                      # the floors where both drawings show it
    crossed: Dict[str, str]                  # floor whose slab it goes through -> "both" | "plan" | "diagram"
    storeys: Tuple[Tuple[str, str, Dict[str, Any]], ...]    # (floor under, floor over, size)
    twice: Tuple[str, ...]                   # floors where one plan draws this number at two pipes going the same way
    reach: Tuple[str, ...] = ()              # every floor either drawing shows it at, lowest first
    apart: Tuple[str, ...] = ()              # the sheets that draw it on the plan of one of several floors, the app cannot tell which

    @property
    def plan_sheets(self) -> List[str]:
        return sorted({s for v in self.plan.values() for s in v["sheets"]} | set(self.apart))

    @property
    def diagram_sheets(self) -> List[str]:
        return sorted({d["sheet"] for d in self.diagram})


# ── words ──────────────────────────────────────────────────────────────────

def _names(xs: Sequence[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _key(tag: str) -> tuple:
    """P-2 before P-10."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.findall(r"\d+|\D+", str(tag)))


def tags_said(tags: Iterable[str]) -> str:
    """P-1, P-2, P-3, P-7 -> "P-1 to P-3 and P-7"; a long list says how many more there are."""
    tags = sorted(set(map(str, tags)), key=_key)
    runs: List[List[str]] = []
    for t in tags:
        m = re.fullmatch(r"(.*?)(\d+)", t)
        last = runs and re.fullmatch(r"(.*?)(\d+)", runs[-1][-1])
        if m and last and m.group(1) == last.group(1) and "-" not in m.group(1).rstrip("-") and int(m.group(2)) == int(last.group(2)) + 1:
            runs[-1].append(t)
        else:
            runs.append([t])
    out = [x for r in runs for x in ([f"{r[0]} to {r[-1]}"] if len(r) > 2 else r)]
    more = len(out) - MOST_NAMES
    return _names(out) if more <= 0 else ", ".join(out[:MOST_NAMES]) + f" and {more} more"


def sheets_said(sheets: Iterable[str]) -> str:
    """Sheet numbers as the drawings are called by: P-501 and P-502."""
    ss = sorted({re.sub(r"\.0\d$", "", str(s)) for s in sheets if s}, key=_key)
    return _names(ss if len(ss) <= 6 else [*ss[:6], f"{len(ss) - 6} more"])


def _floor(f: str) -> str:
    from lib.plan_sleeve_places import the_floor
    return the_floor(f)


def _runs(gs: Sequence[str], order: Sequence[str]) -> str:
    """Floors of `order` one after the other as one stretch: the 3rd floor to the 6th floor, and the roof."""
    runs: List[List[str]] = []
    for g in gs:
        if runs and order.index(g) == order.index(runs[-1][-1]) + 1:
            runs[-1].append(g)
        else:
            runs.append([g])
    return _names([x for r in runs for x in ([f"{_floor(r[0])} to {_floor(r[-1])}"] if len(r) > 2 else map(_floor, r))])


def label_of(f: str) -> str:
    """A floor as the takeoff's By floor page writes it (lib.plan_takeoff_plain.floor_key)."""
    m = re.fullmatch(r"(?:level_)?(\d+)", str(f))
    return m.group(1) if m else {"mezzanine": "Mezz", "roof": "Roof", "bulkhead": "Roof", "penthouse": "Penthouse"}.get(str(f), str(f).replace("_", " ").capitalize())


def _is(n: int, one: str = "is", many: str = "are") -> str:
    return one if n == 1 else many


def _by_service(k: str) -> tuple:
    return (ORDER.index(k) if k in ORDER else len(ORDER), k)


# ── the two drawings side by side ──────────────────────────────────────────

def _of_set(rows: Iterable[dict]) -> List[tuple]:
    """Which riser tags a reading found, and where: what tells one reading of the plumbing plans from another."""
    return sorted({(str(r.get("plumbing_page_id")), tuple(round(float(x), 1) for x in r.get("tag_at") or ()), str(r.get("tag_id") or ""))
                   for r in rows if r.get("record_type") == "stack"})


def _plan_risers(S, read_tags: Dict[tuple, str], lists: Optional[Dict[tuple, dict]] = None, spelled=lambda t: t) -> Tuple[Dict[tuple, dict], Dict[tuple, set], List[dict], Dict[tuple, dict]]:
    """`spelled`: one spelling for the tags of one riser (lib.plan_riser_tags.Spelled): "P-01" of one sheet and "P-1" of another are counted once.
    ({(tag, service): {floor: ...}}, {(tag, service): {(floor, sheet, way, where its tag stands), ...}}, the pipes nobody could name,
    {(tag, service): {"sheets": {sheet: why}, "floors"}} of the sheets that draw the plans of several floors)."""
    from lib import plan_sheet_pieces as PC, plan_sleeve_places as P, plan_sleeve_sizes as Z
    plan: Dict[tuple, dict] = defaultdict(dict)
    pipes: Dict[tuple, set] = defaultdict(set)              # (one tag at a row of circles is one riser of each service)
    unread: List[dict] = []
    apart: Dict[tuple, dict] = {}
    seen, once = set(), set()

    def size_of(ls, way):                       # as lib.plan_sleeve_sizes.pipe_size says it: one size, on every line that speaks of this way
        here = [p for p in ls if way in p["ways"] or not p["ways"] and not p.get("ends")]
        got = {p["inches"] for p in here}
        return got if len(got) == 1 and None not in got else set()

    def add(f, r, tag, services, sheet):
        for s in services:
            k = (f, tag, s, str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))
            if not s or (r.get("tag_at") and k in seen):          # a row of circles under one tag: one note, read once
                continue
            seen.add(k)
            at = plan[(tag, s)].setdefault(f, {"sheets": set(), "ways": set(), "up": set(), "down": set()})
            at["sheets"].add(str(sheet or ""))
            ls = Z.own_lines(r, s)
            ways = {w for p in ls for w in p["ways"]}
            at["ways"] |= ways
            if any(p.get("ends") for p in ls):              # it comes down to a fixture and ends there: no pipe through the slab (lib.plan_drops)
                at["drops"] = "called a drop on the plan" if set(r.get("drops_called") or ()) & {p["text"] for p in ls if p.get("ends")} else "ends at the fixture"
            if any(p["text"] in (r.get("drops_open") or ()) for p in ls):
                at["drops"] = "called a drop on the plan, to confirm"
            pipes[(tag, s)] |= {(f, str(sheet or ""), w, tuple(r.get("tag_at") or ())) for w in ways}
            for way, k in ((Z.UP, "up"), (Z.DOWN, "down")):
                if way in ways:
                    at[k] |= size_of(ls, way)

    def services_of(r, own):
        ls = Z.note_lines(r)
        return [own] if own else sorted({p["service"] for p in ls if p["service"]} | {s for p in ls for s in p.get("also") or ()})

    def tag_of(r, tags):
        return spelled(next(iter(tags), None) or read_tags.get((str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()))))

    listed = lambda r: (lists or {}).get((str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ())))        # noqa: E731 - "14,16": the pipe several risers run together into

    for f, ms in S.marks.items():
        for m in ms:
            if m.kind != "riser" or not m.rows:
                continue
            r = m.rows[0]
            tag, sv = tag_of(r, m.tags or ()), services_of(r, m.service)
            if tag and sv:
                add(f, r, tag, sv, m.sheet)
            else:
                unread.append({"floor": f, "sheet": m.sheet, "services": sv, "tag": tag, "list": None if tag else listed(r)})
    # a sheet that could not be laid on the architect's plan still says which floor it is, and which risers stand on it
    for f, xs in S.loose.items():
        for x in xs:
            r = x["row"]
            if r.get("record_type") != "stack":
                continue
            tag, sv = tag_of(r, [r["tag_id"]] if r.get("tag_id") else ()), services_of(r, P._service(r)) if r.get("status") == "located" else []
            of = PC.apart_of(r)
            if of:                                 # (the sheet stands here under each of its floors, and says of none which pipes are its own)
                k = (str(r.get("plumbing_page_id")), tuple(r.get("tag_at") or ()), tuple(r.get("stack_at") or ()), tuple(r.get("leader_tip") or ()), tag, tuple(sv))
                if k in once:
                    continue
                once.add(k)
                if tag and sv:
                    for s in sv:
                        a = apart.setdefault((tag, s), {"sheets": {}, "floors": set()})
                        a["sheets"][str(r.get("plumbing_sheet") or of["sheet"] or "a plumbing plan without a number")] = of["why"]
                        a["floors"] |= set(of["floors"]) or {None}
                    continue
            if tag and sv:
                add(f, r, tag, sv, r.get("plumbing_sheet"))
            else:
                own = x.get("service")             # (its tag says a service, but no pipe is tied to the tag)
                unread.append({"floor": f, "sheet": r.get("plumbing_sheet"), "services": sv or ([own] if own and not tag else []), "tag": tag, "own": own, "no_pipe": r.get("status") != "located", "list": None if tag else listed(r)})
    return plan, pipes, unread, apart


def _once(xs: Iterable[dict]) -> Iterable[dict]:
    """The pipes of a sheet that stands under each of its floors, each once."""
    seen = set()
    for x in xs:
        r = x["row"]
        k = (str(r.get("plumbing_page_id")), tuple(r.get("stack_at") or ()), x.get("service")) if r.get("drawn_apart") else None
        if k is None or k not in seen:
            seen.add(k)
            yield x


def _ends(q: dict) -> Optional[Tuple[Tuple[str, float], Tuple[str, float]]]:
    """(the upper end, the lower end) of a riser on its diagram, each as (the floor line nearest to it, how far over that line in storeys)."""
    ys = sorted((float(y), f) for f, y in (q.get("lines") or {}).items())
    if not q.get("joints") or len(ys) < 2:
        return None

    def place(y):
        i = min(range(len(ys)), key=lambda k: abs(ys[k][0] - y))
        j = i - 1 if y < ys[i][0] and i or i == len(ys) - 1 else i + 1
        return ys[i][1], (ys[i][0] - y) / abs(ys[j][0] - ys[i][0])
    return place(min(q["joints"])), place(max(q["joints"]))


def _diagram_risers(diagrams: Sequence[dict]) -> Tuple[Dict[tuple, List[dict]], Dict[str, List[Tuple[str, str]]]]:
    """({(tag, service): [...]}, {tag: [(sheet, why no pipe of it was found), ...]}). A number that stands twice on one diagram is where
    BOTH of its pipes go, and its size is the one both print."""
    out: Dict[tuple, List[dict]] = defaultdict(list)
    lost: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    for r in diagrams or ():
        for d in r.get("diagrams") or ():
            for q in d.get("risers") or ():
                if not q.get("service") or (not q.get("passes") and not q.get("sizes")):
                    lost[str(q.get("tag"))].append((str(r.get("sheet")), str(q.get("why") or "no upright pipe could be tied to the tag")))
                    if not q.get("service"):
                        continue
                x = {"sheet": str(r.get("sheet")), "passes": list(q.get("passes") or ()), "sizes": list(q.get("sizes") or ()), "doubt": list(q.get("doubt") or ()),
                     "floors": list(d.get("floors") or ()), "at": tuple(q.get("at") or ()), "ends": _ends(q), "goes_on": list(q.get("goes_on") or ())}
                had = next((h for h in out[(str(q["tag"]), q["service"])] if h["sheet"] == x["sheet"]), None)
                if had is None:
                    out[(str(q["tag"]), q["service"])].append(x)
                else:
                    had["passes"] = [f for f in had["passes"] if f in x["passes"]]
                    had["sizes"] += x["sizes"]
                    had["doubt"] += x["doubt"]
                    had["goes_on"] += x["goes_on"]
                    had["ends"] = None                      # (two pipes of one number: which end is meant nobody can say)
    return out, lost


def _of_letters(tag: Any) -> List[str]:
    """The services a number's own letters name (CW-3), [] when they name none (P-3). A W is hot water, or its return."""
    from lib.plan_riser_sizes import TAG_SERVICE
    own = TAG_SERVICE.get(RT.letters(tag))
    return [] if not own else ["hot water", "hot water return"] if RT.letters(tag) == "W" else [own]


def _adrift(diagrams: Sequence[dict]) -> List[Dict[str, Any]]:
    """[{"tag" (None: the number itself could not be read), "sheet", "services", "tied"}]: numbers on a riser diagram that no upright pipe could be
    tied to (or, `tied`, whose pipe could be followed to no floor), and the services each could be of."""
    out = []
    for r in diagrams or ():
        for d in r.get("diagrams") or ():
            for q in d.get("risers") or ():
                if not q.get("service") or (not q.get("passes") and not q.get("sizes")):
                    out.append({"tag": str(q.get("tag")), "sheet": str(r.get("sheet")), "services": [q["service"]] if q.get("service") else _of_letters(q.get("tag")) or list(d.get("services") or ()), "tied": bool(q.get("service"))})
            out += [{"tag": None, "sheet": str(r.get("sheet")), "services": list(t.get("services") or ())} for t in d.get("unread_tags") or ()]
    return out


def _stands(diagrams: Sequence[dict]) -> Dict[str, List[Tuple[str, List[str], List[str]]]]:
    """{number: [(sheet, the floors of the diagram, the services it draws)]} where a number stands on a diagram and no pipe there could be tied to it."""
    out: Dict[str, List[Tuple[str, List[str], List[str]]]] = defaultdict(list)
    for r in diagrams or ():
        for d in r.get("diagrams") or ():
            for q in d.get("risers") or ():
                if not q.get("service"):
                    out[str(q.get("tag"))].append((str(r.get("sheet")), list(d.get("floors") or ()), list(d.get("services") or ())))
    return dict(out)


def _diagram_size(d: dict, f: str, g: str, under: Dict[str, Optional[str]]) -> Tuple[Dict[float, str], Optional[str]]:
    """({inches: where it is printed}, why there is none) of one diagram's pipe between two floors: printed there, or printed the same above and below
    with the pipe running through."""
    here = {float(s["inches"]) for s in d["sizes"] if (s.get("from"), s.get("to")) == (f, g) and s.get("inches")}
    if here:
        return {v: "printed there" for v in here}, None
    near: List[set] = []
    for up in (True, False):
        a, b, got = f, g, set()
        for _ in range(200):
            if (b if up else a) not in d["passes"]:
                break
            a, b = (b, next((x for x, u in under.items() if u == b), None)) if up else (under.get(a), a)
            if a is None or b is None:
                break
            got = {float(s["inches"]) for s in d["sizes"] if (s.get("from"), s.get("to")) == (a, b) and s.get("inches")}
            if got:
                break
        near.append(got)
    if len(near[0]) == 1 and near[0] == near[1]:
        return {next(iter(near[0])): "printed above and below"}, None
    seen = sorted({str(s.get("text") or "") for s in d["doubt"] if (s.get("from"), s.get("to")) == (f, g)} - {""})
    return {}, (f"the {_names(seen)} on the diagram stands as near to a branch as to the riser" if seen else None)


def _size(diagram: Sequence[dict], plan: Dict[str, dict], f: str, g: str, under: Dict[str, Optional[str]]) -> Dict[str, Any]:
    """{"inches" (None when not settled), "why", "said": [(inches, sheets), ...]} of a riser between floor f and floor g."""
    said: Dict[float, set] = defaultdict(set)
    maybe: Dict[float, set] = defaultdict(set)              # sizes whose every print stands by a stack and its vent: whose it is, is to confirm
    whys: List[str] = []
    for d in diagram:
        got, why = _diagram_size(d, f, g, under)
        for v in got:
            (maybe if all(z.get("unsure") for z in d["sizes"] if z.get("inches") == v) else said)[v].add(d["sheet"])
        if why:
            whys.append(why)
    for fl, k in ((f, "up"), (g, "down")):
        for v in (plan.get(fl) or {}).get(k) or ():
            said[float(v)] |= plan[fl]["sheets"]
    if not said and len(maybe) == 1:                        # it says nothing against a size that is sure
        v, on = next(iter(maybe.items()))
        return {"inches": v, "why": None, "said": [(v, sorted(on))], "unsure": "the size stands by the drain and its vent side by side"}
    said = said or maybe
    both = [(v, sorted(s)) for v, s in sorted(said.items())]
    if len(both) == 1:
        return {"inches": both[0][0], "why": None, "said": both}
    return {"inches": None, "said": both, "why": "different sizes are printed" if both else (whys[0] if whys else "no size is printed at it")}


def read(held: Dict[str, Any], plumbing: Sequence[dict], told=None) -> Optional[Dict[str, Any]]:
    """The risers of one drawing set, from what the sleeve step kept, or None when that reading is from before riser diagrams were kept with it.
    {"risers", "unread", "loose", "lost", "diagrams", "of", "under"}. `told`: what the finished sleeve drawing says of the pipes marked DROP (lib.plan_drops_told.Told)."""
    from lib import plan_drops as DR, plan_sleeve_places as P
    if held.get("risers") is None:
        return None
    S = P._Set(plumbing, [], held.get("scales"), held.get("titles") or {}, {(str(a), str(b)): v for a, b, v in held.get("shifts") or ()}, held.get("proofs"), held.get("named") or (), held.get("unnamed") or (), None,
               held.get("more_marks"))
    read_tags = {(str(p), tuple(t["at"])): t["tag"] for p, v in (held.get("pipe_names") or {}).items() for t in v.get("tags") or ()}
    PL.put_on(S, held.get("pipe_names"))
    spelled = RT.Spelled()
    diagrams = [dict(r, diagrams=[dict(d, risers=[dict(q, tag=spelled(q.get("tag")), **({"goes_on": [spelled(t) for t in q["goes_on"]]} if q.get("goes_on") else {})) for q in d.get("risers") or ()]) for d in r.get("diagrams") or ()])
                for r in held["risers"]]
    more = held.get("others") or {}
    S.unused, S.titled = held.get("unused"), more.get("plumbing")
    DR.settle(S, DR.with_unopened(held["risers"], more.get("diagrams") or (), more.get("diagram_titles")), None, P.SAME_PIPE_IN, told)                              # as the sleeve drawing settles them (lib.plan_sleeve_places.build_floors)
    plan, pipes, unread, apart = _plan_risers(S, read_tags, PL.of(held.get("pipe_names")), spelled)
    diag, lost = _diagram_risers(diagrams)
    # which floor stands under which: by every floor the plans or a diagram name
    floors = sorted({*S.storeys, *(f for f in S.floors), *(f for r in held["risers"] for d in r.get("diagrams") or () for f in d.get("floors") or ())} - {BELOW_SLAB}, key=S._order)
    under: Dict[str, Optional[str]] = {g: (floors[i - 1] if i else None) for i, g in enumerate(floors)}
    alone: Dict[str, set] = defaultdict(set)              # letter -> the numbers that are risers of their own
    for tag, _s in {*plan, *diag}:
        letter, nums = RT.family(tag)
        if len(nums) == 1:
            alone[letter] |= nums
    # the numbers of a list that carry a tag of their own are known; the others are named, and matched to nothing
    lists = [dict(u, alone=PL.alone(u["list"], u["services"], {*plan, *diag})) for u in unread if u.get("list") and u["floor"] != BELOW_SLAB]
    from lib.plan_sleeve_sizes import DOWN, UP
    risers: List[Riser] = []
    for tag, sv in sorted({*plan, *diag}, key=lambda k: (_by_service(k[1]), _key(k[0]))):
        on, ds = {f: v for f, v in plan.get((tag, sv), {}).items() if f != BELOW_SLAB}, diag.get((tag, sv), [])
        if not on and not any(d["passes"] for d in ds):
            continue
        shown = {f for d in ds for g in d["passes"] for f in (g, under.get(g)) if f}
        at = tuple(f for f in floors if f in on and f in shown)
        # whichever floor's plan of a sheet the number stands on, the diagram has it there
        two = apart.get((tag, sv), {"sheets": {}, "floors": set()})
        same = bool(at) or bool(two["floors"]) and two["floors"] <= shown or not on and len(two["sheets"]) > 1 and any(d["passes"] for d in ds)
        letter, nums = RT.family(tag)
        # V-13-17 is the pipe V-13 to V-17 run together into: a pipe, and no riser more
        joined = len(nums) > 1 and len(nums & alone[letter]) > 1
        crossed = {}
        for g in floors:
            p = DOWN in on.get(g, {}).get("ways", ()) or UP in on.get(under[g], {}).get("ways", ())
            d = any(g in x["passes"] for x in ds)
            if p or d:
                crossed[g] = "both" if p and d else "plan" if p else "diagram"
        storeys = tuple((under[g], g, _size(ds, on, under[g], g, under)) for g in floors
                        if under[g] and crossed.get(g) == "both" and crossed.get(under[g]) == "both") if at and not joined else ()
        many = Counter(x[:3] for x in pipes.get((tag, sv), ()))
        risers.append(Riser(tag, sv, on, ds, "joined" if joined else "both" if same else "plan" if on else "diagram", at, crossed, storeys,
                            tuple(f for f in floors if any(n > 1 for (g, _sh, _w), n in many.items() if g == f)),
                            tuple(f for f in floors if f in on or f in shown or f in crossed or any(under.get(g) == f for g in crossed)), tuple(sorted(two["sheets"]))))
    from lib.plan_sleeve_sizes import note_lines
    bare = [(str(m.sheet), {m.service} if m.service else {p["service"] for r in m.rows for p in note_lines(r) if p["service"]})
            for f, ms in S.marks.items() if f != BELOW_SLAB for m in ms if m.kind == "pipe" and not m.tags]
    bare += [(str(x["row"].get("plumbing_sheet")), {x["service"]} if x.get("service") else set())
             for x in _once(x for f, xs in S.loose.items() if f != BELOW_SLAB for x in xs if x["row"].get("record_type") != "stack")]
    untagged = Counter(sheet for sheet, _sv in bare)
    named = Counter((sheet, tuple(sorted(sv, key=_by_service))) for sheet, sv in bare if sv)
    # a combined number of risers that stand by themselves is no riser more
    adrift = [a for a in _adrift(diagrams) if not (a["tag"] and (lambda k: len(k[1]) > 1 and len(k[1] & alone[k[0]]) > 1)(RT.family(a["tag"])))]
    return {"risers": risers, "unread": [u for u in unread if u["floor"] != BELOW_SLAB and not u.get("list")], "lists": lists, "untagged": untagged, "untagged_of": named, "adrift": adrift, "lost": dict(lost), "under": under, "apart": apart,
            "together": [dict(t, sheet=str(r.get("sheet"))) for r in held["risers"] for d in r.get("diagrams") or () for t in d.get("together") or ()],
            "stands": _stands(diagrams),
            "diagrams": [{"sheet": str(r.get("sheet")), "why": r.get("why"), "services": sorted({s for d in r.get("diagrams") or () for s in d.get("services") or ()}),
                          "tags": sum(len(d.get("risers") or ()) for d in r.get("diagrams") or ())} for r in held["risers"]],
            "of": _of_set(plumbing)}


def fits(got: Optional[Dict[str, Any]], stack_rows: Sequence[dict]) -> bool:
    """The risers are of the same reading of the plumbing plans as the takeoff's own rows."""
    from lib.plan_sleeve_places import of_a_sleeve_sheet            # the job's own sleeve sheets are not handed to that step
    return bool(got) and got["of"] == _of_set(r for r in stack_rows if not of_a_sleeve_sheet(r))


# ── how high a storey is ───────────────────────────────────────────────────

def _token(f: str) -> str:
    m = re.fullmatch(r"(level_)?(\d+)", str(f))
    return f"FLOOR_{m.group(2)}" if m and not m.group(1) else str(f).upper()


def heights(built: Optional[Dict[str, Any]], answers: Optional[Dict[str, Any]] = None, setting: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{"by": {(token under, token over): inches}, "sheet", "person": {"inches", "by", "at"} or None, "why"}: the storey heights the takeoff may use.

    The set's own level marks, when they are the sheet's own text. Marks read off a picture prove nothing by themselves: a storey of them counts
    once a person has picked that floor's height with it. `setting`: the one height a person entered for the project (plan_project_settings.for_takeoff);
    it stands for a storey the drawings give none for, unless the drawings print another height anywhere: then it is not the height of every floor."""
    from lib import plan_deck_height as dh
    levels = (built or {}).get("levels") or None
    by: Dict[Tuple[str, str], float] = {}
    clash: Dict[Tuple[str, str], set] = defaultdict(set)
    picture = bool(levels) and levels.get("proof") is not True
    if levels and not picture:
        for iv in dh.storey_intervals(levels):
            k = (iv.get("from_token"), iv.get("to_token"))
            if not all(k) or k[0] == k[1] or not iv.get("inches"):
                continue
            v = float(iv["inches"])
            if k in by and abs(by[k] - v) > 0.01:
                clash[k] |= {by[k], v}
            by[k] = v
    elif levels:
        to = {q.get("level_token"): iv.get("to_token") for q in built.get("questions") or () for iv in dh.storey_intervals(levels) if iv.get("from_token") == q.get("level_token")}
        for q in built.get("questions") or ():
            if q.get("floor_to_floor_in") and to.get(q.get("level_token")) and (dh.applied(q, answers or {}) or {}).get("by"):
                by[(q["level_token"], to[q["level_token"]])] = float(q["floor_to_floor_in"])
    # (the storey printed with two heights is one of the heights the drawings print: the entered one is not every floor's then)
    printed = [*by.values(), *(v for vs in clash.values() for v in vs)]
    by = {k: v for k, v in by.items() if k not in clash}
    one = setting if setting and setting.get("inches") and all(abs(v - float(setting["inches"])) <= 0.01 for v in printed) else None
    sheet = (levels or {}).get("sheet")
    why = (None if by or one else
           "the drawings print two different heights for the same storey" if clash else
           f"the floor heights on sheet {sheets_said([sheet])} were read from a picture and nobody has confirmed them" if picture and sheet else
           "the drawings print no floor heights that could be read, and nobody has entered the floor to floor height")
    return {"by": by, "sheet": sheet, "person": one, "why": why, "two": {k: sorted(v) for k, v in clash.items()}}


def _height(h: Dict[str, Any], f: str, g: str) -> Optional[Tuple[float, str]]:
    v = h["by"].get((_token(f), _token(g)))
    if v is not None:
        return v, "sheet"
    # a storey whose two floors the drawings DO mark and do not join (a floor between them) is not the one height a person entered
    return (float(h["person"]["inches"]), "person") if h.get("person") else None


def _no_height(h: Dict[str, Any], f: str, g: str) -> str:
    """Why a storey has no height the feet may use."""
    from lib.plan_sleeve_sizes import said
    two = h.get("two", {}).get((_token(f), _token(g)))
    if not two:
        return h.get("why") or "no height was found for it"
    each = [f"{int(v // 12)}'-" + (said(v % 12) if v % 12 else '0"') for v in two]
    return f"the drawings print two heights for it ({' and '.join(each)})"


# ── the lines ──────────────────────────────────────────────────────────────

def _apart_said(got: Dict[str, Any], sheets: Iterable[str]) -> str:
    """P-200, which draws the plans of two floors, and the app can't yet tell their risers apart."""
    whys = {s: w for v in (got.get("apart") or {}).values() for s, w in v["sheets"].items()}
    by: "OrderedDict[str, List[str]]" = OrderedDict()
    for s in sorted(set(sheets), key=_key):
        by.setdefault(str(whys.get(s) or "").replace("their pipes", "their risers"), []).append(s)
    return "; and ".join([f"{sheets_said(ss)}, which {w}" if len(ss) == 1 else f"{sheets_said(ss)}, each of which {w}" for w, ss in by.items()])


def _why_one(r: Riser, got: Dict[str, Any], others: Dict[str, set]) -> str:
    """Why a riser stands on one drawing only: the kind of reason, without its own number (alike ones are said once)."""
    if r.state == "diagram":
        if r.apart:
            return f"on the riser diagram ({sheets_said(r.diagram_sheets)}) and on {_apart_said(got, r.apart)}"
        return f"only on the riser diagram ({sheets_said(r.diagram_sheets)}), on no plan as {r.service}"
    lost = got["lost"].get(r.tag)
    mine = [d for d in got["diagrams"] if r.service in d["services"]]
    if r.diagram and any(d["passes"] for d in r.diagram):
        return f"shown at different floors by the plans and by the riser diagram ({sheets_said(r.diagram_sheets)})"
    if lost:
        return f"only on the plans: the number is on the riser diagram ({sheets_said(s for s, _w in lost)}), but no {r.service} pipe there could be tied to the number"
    if mine and not any(d["tags"] for d in mine):
        return f"only on the plans: the {r.service} riser diagram ({sheets_said(d['sheet'] for d in mine)}) prints no riser numbers"
    if others.get(r.tag):
        return f"only on the plans, and the same number is a {_names(sorted(others[r.tag]))} riser on both drawings: look at which pipe the number belongs to"
    if mine:
        return f"only on the plans: the number is not on the {r.service} riser diagram ({sheets_said(d['sheet'] for d in mine)})"
    if any(d["why"] and not d["services"] for d in got["diagrams"]):
        return "only on the plans: no riser diagram that could be read shows this service"
    return "only on the plans: the set has no riser diagram of this service"


def _alike(pairs: Iterable[Tuple[str, str, Iterable[str]]]) -> List[Tuple[str, List[str], List[str]]]:
    """[(why, tags, sheets)] of (why, tag, sheets), in the order the reasons came."""
    by: "OrderedDict[str, Tuple[List[str], List[str]]]" = OrderedDict()
    for why, tag, sheets in pairs:
        by.setdefault(why, ([], []))
        by[why][0].append(tag)
        by[why][1].extend(sheets)
    return [(w, t, sorted(set(s))) for w, (t, s) in by.items()]


def _ends_fit(a: Riser, b: Riser, n: Dict[str, int]) -> bool:
    """Whether the diagrams let the lower end of `a` be the upper end of `b`: the two stand at one height of the building. Of a riser drawn in parts,
    the part with the lowest floors holds its lower end (the others stop where the sheet does), and so upward. An end that was not read rules nothing out."""
    def end(r, low):
        at = [(min(on) if low else -max(on), d.get("ends")) for d in r.diagram for on in [[n[f] for f in d["floors"] if f in n]] if on]
        got = [e for k, e in at if k == min(k for k, _e in at)]
        if not got or not all(e and e[low][0] in n for e in got):
            return None
        return (min if low else max)(n[e[low][0]] + e[low][1] for e in got)
    x, y = end(a, 1), end(b, 0)
    return x is None or y is None or abs(x - y) <= NEAR_END


def explained(got: Dict[str, Any], service: str) -> set:
    """{(number, "low" | "high")}: the ends of this service's risers that the drawings already lead on, so that they are the end of no other number:
      - the riser runs together with others there, into a number that holds its own (S-14 and S-16 into S 14,16; V-25 into V-24-25);
      - its own number stands on another riser sheet of this service, on the floors beyond that end."""
    n = {f: i for i, f in enumerate(got["under"])}
    mine = [r for r in got["risers"] if r.service == service and r.reach]
    out = set()
    for r in mine:
        (letter, nums), low, high = RT.family(r.tag), n[r.reach[0]], n[r.reach[-1]]
        sheets = {*r.plan_sheets, *r.diagram_sheets}
        for q in mine:
            other, held = RT.family(q.tag)
            if len(nums) != 1 or other != letter or len(held) < 2 or not nums < held or not sheets & {*q.plan_sheets, *q.diagram_sheets}:
                continue
            a, b = n[q.reach[0]], n[q.reach[-1]]
            if a < low <= b + 1:
                out.add((r.tag, "low"))
            if b > high >= a - 1:
                out.add((r.tag, "high"))
        for t in got.get("together") or ():
            at = [n[f] for f in t["storey"] if f in n]
            if len(nums) != 1 or t["service"] != service or not RT.may_be(r.tag, f"{t['letters']} {','.join(map(str, t['numbers']))}") or t["sheet"] not in sheets or not at:
                continue
            to_low, to_high = (min(abs(x - end) for x in at) for end in (low, high))
            if min(to_low, to_high) <= 1 and to_low != to_high:
                out.add((r.tag, "low" if to_low < to_high else "high"))
        for sheet, floors, services in got.get("stands", {}).get(r.tag, ()):
            at = [n[f] for f in floors if f in n]
            if service not in services or sheet in r.diagram_sheets or not at:             # (P-2 of the sanitary diagram is no storm pipe)
                continue
            if min(at) < low <= max(at) + 1:
                out.add((r.tag, "low"))
            if max(at) > high >= min(at) - 1:
                out.add((r.tag, "high"))
    return out


def goes_on(risers: Sequence[Riser], order: Sequence[str], led: Iterable[Tuple[str, str]] = ()) -> List[Dict[str, Any]]:
    """[{"low", "highs", "proven", "sheets"}]: the numbers of one service that are, or may be, another number's pipe going on lower down.
    PROVEN: the diagram's own line leads from the one to the other. MAY BE: the lowest floor of the one is the highest floor of the other, or the next one
    over it, neither goes past the other there, and their ends stand at one height of the diagram; never an end the drawings lead on themselves
    (`led`: `explained`). Each number goes on as one other at most; of
    several that fit, the nearest on the same diagram is said, and where no diagram draws them together, all of them."""
    by = {r.tag: r for r in risers}
    n = {f: i for i, f in enumerate(order)}
    out: List[Dict[str, Any]] = []
    used, done = set(), set()

    def sheets(*rs):
        both = set.intersection(*({d["sheet"] for d in r.diagram} for r in rs))
        return sorted(both or {d["sheet"] for r in rs for d in r.diagram})
    for a in risers:
        for t in sorted({t for d in a.diagram for t in d.get("goes_on") or ()}, key=_key):
            if t in by and t != a.tag and t not in done and a.tag not in used:
                out.append({"low": t, "highs": [a.tag], "proven": True, "sheets": sheets(a, by[t])})
                used.add(a.tag)
                done.add(t)
    fits_: List[tuple] = []
    for a in risers:
        for b in risers:
            if a is b or a.tag in used or b.tag in done or not a.reach or not b.reach:
                continue
            if not a.crossed or not b.crossed or (a.tag, "low") in led or (b.tag, "high") in led:
                continue
            (al, ah), (bl, bh) = ((min(n[g] for g in r.crossed), max(n[g] for g in r.crossed)) for r in (a, b))
            # they meet at one floor or the next, and the one goes on up where the other goes on down
            if n[b.reach[-1]] not in (n[a.reach[0]], n[a.reach[0]] - 1) or not (bl < al and bh < ah) or not _ends_fit(a, b, n):
                continue
            near = [abs(da["at"][0] - db["at"][0]) for da in a.diagram for db in b.diagram if da["sheet"] == db["sheet"] and da.get("at") and db.get("at")]
            fits_.append((min(near) if near else None, _key(b.tag), _key(a.tag), a.tag, b.tag))
    for _d, _kb, _ka, a, b in sorted(x for x in fits_ if x[0] is not None):
        if a not in used and b not in done:
            out.append({"low": b, "highs": [a], "proven": False, "sheets": sheets(by[a], by[b])})
            used.add(a)
            done.add(b)
    far: "OrderedDict[str, List[str]]" = OrderedDict()
    for _d, _kb, _ka, a, b in sorted((x for x in fits_ if x[0] is None), key=lambda x: x[1:3]):
        if a not in used and b not in done:
            far.setdefault(b, []).append(a)
    for b, highs in far.items():
        out.append({"low": b, "highs": highs, "proven": False, "sheets": sheets(*(by[t] for t in [b, *highs]))})
    return sorted(out, key=lambda x: _key(x["low"]))


def pipes_of(joins: Sequence[Dict[str, Any]], n: int) -> Tuple[int, int]:
    """(the fewest pipes the n numbers can be, the most): a join takes one away, and one number above goes on as one below at most."""
    proven = sum(1 for j in joins if j["proven"])
    taken: Dict[str, int] = {}
    may = [j["highs"] for j in joins if not j["proven"]]

    def place(i, seen):
        for a in may[i]:
            if a not in seen:
                seen.add(a)
                if a not in taken or place(taken[a], seen):
                    taken[a] = i
                    return True
        return False
    return n - proven - sum(place(i, set()) for i in range(len(may))), n - proven


def joins_said(joins: Sequence[Dict[str, Any]], n: int) -> str:
    """P-B may be P-2 going on after a side step, and P-C P-19: the 6 numbers are then 4 pipes."""
    few, many = pipes_of(joins, n)
    out = []
    for js, be, k in (([j for j in joins if j["proven"]], "is", many), ([j for j in joins if not j["proven"]], "may be", few)):
        if js:
            said = [f"{j['low']} {be if not i else ''} {' or '.join(j['highs'])}".replace("  ", " ") + ("" if i else " going on after a side step") for i, j in enumerate(js[:MOST_JOINS])]
            if len(js) > MOST_JOINS:
                said.append(f"{len(js) - MOST_JOINS} more like it")
            out.append((said[0] if len(said) == 1 else ", ".join(said[:-1]) + ", and " + said[-1])
                       + f": the {n} numbers are {'then ' if be != 'is' else ''}{k} {_is(k, 'pipe', 'pipes')}")
    return "; ".join(out)


def _sized(r: Riser) -> str:
    from lib.plan_sleeve_sizes import said
    vs = {s["inches"] for _f, _g, s in r.storeys}
    return "" if not vs or None in vs else " and ".join(said(v) for v in sorted(vs))


def _on_no_floor(got: Dict[str, Any]) -> List[Tuple[str, str, Tuple[str, ...], set, str]]:
    """[(number, service, sheets, the floors it may be on (None: not known), why it is on the plans only)] of the riser numbers that only a sheet with the plans of
    several floors shows: they are there, on which floor is not known, and no pipe of a riser diagram has them."""
    known, others = {(r.tag, r.service) for r in got["risers"]}, defaultdict(set)
    for r in got["risers"]:
        if r.state == "both":
            others[r.tag].add(r.service)
    return [(tag, sv, tuple(sorted(v["sheets"], key=_key)), v["floors"], _why_one(Riser(tag, sv, {}, [], "plan", (), {}, (), (), ()), got, others))
            for (tag, sv), v in sorted((got.get("apart") or {}).items(), key=lambda k: (_by_service(k[0][1]), _key(k[0][0]))) if (tag, sv) not in known]


def _unnumbered(got: Dict[str, Any]) -> List[Tuple[Tuple[str, ...], str, int]]:
    """[(the services it can be of, () when that is not known either, sheet, how many)] of the upright pipes on the plans that have no riser number anybody could read."""
    out: Counter = Counter()
    of: Counter = got.get("untagged_of") or Counter()
    for sheet, n in got["untagged"].items():
        known = {sv: k for (sh, sv), k in of.items() if sh == sheet}
        for sv, k in known.items():
            out[(sv, sheet)] += k
        out[((), sheet)] += max(0, n - sum(known.values()))
    for u in got["unread"]:
        if not u.get("tag"):
            out[(tuple(sorted(u["services"], key=_by_service)), str(u["sheet"]))] += 1
    return [(sv, sheet, n) for (sv, sheet), n in sorted(out.items(), key=lambda x: (not x[0][0], [_by_service(s) for s in x[0][0]], x[0][1])) if n]


def _no_service(got: Dict[str, Any], no_pipe: bool) -> Dict[str, Tuple[List[str], set]]:
    """{number: (the services it could be of, [] for any; the plans it stands on)} of the tags on the plans that no pipe could be tied to (`no_pipe`),
    or whose pipe has no service that could be read."""
    out: Dict[str, Tuple[List[str], set]] = {}
    for u in got["unread"]:
        if u.get("tag") and not u["services"] and bool(u.get("no_pipe")) == no_pipe:
            out.setdefault(str(u["tag"]), (_of_letters(u["tag"]) or [s for s in [u.get("own")] if s], set()))[1].add(str(u["sheet"]))
    return out


def _bare_diagrams(got: Dict[str, Any], sv: Optional[str] = None) -> List[str]:
    """The sheets whose riser diagram gave no number at all (of this service, or of none that could be read)."""
    return [d["sheet"] for d in got["diagrams"] if d["why"] and not d["tags"] and (sv is None or sv in d["services"] or not d["services"])]


def _not_read(got: Dict[str, Any], sv: str, have: set) -> List[str]:
    """What was not read and could be one more riser of this service: short, for its row (`_left_unread` names each once). `have`: its known numbers."""
    out = []
    have = have | {t for t, s_ in got.get("apart") or () if s_ == sv}
    on = {s for (_t, s_), v in (got.get("apart") or {}).items() if s_ == sv for s in v["sheets"]}
    if on:
        out.append(_apart_said(got, on).replace(", which ", " ", 1).replace(", each of which draws ", " each draw ", 1).replace(", each of which ", " each ", 1))
    n = sum(k for s, _sheet, k in _unnumbered(got) if sv in s or not s)
    if n:
        out.append(f"{n} {_is(n, 'pipe', 'pipes')} without a readable number may be more of them")
    adrift = [a for a in got.get("adrift") or () if sv in a["services"] or not a["services"]]
    some = lambda ts: tags_said(ts) if len(ts) <= 3 else f"{len(ts)} numbers"                               # noqa: E731
    for tied in (False, True):
        tags = {a["tag"] for a in adrift if a["tag"] and bool(a.get("tied")) == tied} - have
        if tags:
            out.append(f"{some(tags)} {_is(len(tags))} on a riser diagram with no " + ("floors that could be read" if tied else f"pipe tied to {_is(len(tags), 'it', 'them')}"))
    alone = {t for u in got.get("lists") or () if sv in u["services"] or not u["services"] for t in u["alone"]} - have
    if alone:
        out.append(f"{some(alone)} {_is(len(alone), 'stands', 'stand')} only in a tag of several numbers")
    n = sum(1 for a in adrift if not a["tag"])
    if n:
        out.append(f"{n} {_is(n, 'number', 'numbers')} on a riser diagram could not be read")
    if _bare_diagrams(got, sv):
        out.append(f"no riser number could be read on the riser diagram ({sheets_said(_bare_diagrams(got, sv))})")
    for no_pipe in (True, False):
        tags = {t for t, (services, _s) in _no_service(got, no_pipe).items() if sv in services or not services} - have
        if tags:
            out.append(f"{some(tags)} {_is(len(tags))} on a plan with no " + (f"pipe tied to {_is(len(tags), 'it', 'them')}" if no_pipe else "readable service"))
    return out


def _left_unread(got: Dict[str, Any], left: list, more: list) -> None:
    """What was not read and may be a riser more, each named once."""
    would = "a riser among them would be missing from the counts and the feet"
    loose = _unnumbered(got)
    if loose:
        left.append((sum(n for _sv, _sh, n in loose), f"drawn on {sheets_said(sh for _sv, sh, _n in loose)} with no riser number that could be read: {would}", ("upright pipe", "upright pipes")))
        by: "OrderedDict[Tuple[str, ...], List[Tuple[str, int]]]" = OrderedDict()
        for sv, sheet, n in loose:
            by.setdefault(sv, []).append((sheet, n))
        if any(by):
            more.append("Upright pipes without a readable riser number, by service: "
                        + "; ".join(f"{' or '.join(sv) or 'service not known, so any of them'} {sum(n for _s, n in xs)} (on {sheets_said(s for s, _n in xs)})" for sv, xs in by.items()))
    by_list: Dict[str, Tuple[set, set]] = {}
    for u in got.get("lists") or ():
        x = by_list.setdefault(PL.said(u["list"]), (set(), set()))
        x[0].add(str(u["sheet"]))
        x[1].update(u["alone"])
    if by_list:
        n, alone = len(by_list), sorted({t for _s, a in by_list.values() for t in a}, key=_key)
        left.append((n, f"on the plans with several numbers in one ring ({'; '.join(f'{t} on {sheets_said(s)}' for t, (s, _a) in sorted(by_list.items(), key=lambda q: _key(q[0])))}): the risers of those numbers run "
                        f"together into {_is(n, 'this pipe', 'these pipes')}. No riser more, and {_is(n, 'its', 'their')} feet are not in the numbers"
                        + (f". {tags_said(alone)} {_is(len(alone), 'stands', 'stand')} in no tag of {_is(len(alone), 'its', 'their')} own: look for {_is(len(alone), 'it', 'them')} on the plans" if alone else ""),
                     ("riser tag", "riser tags")))
    have: Dict[str, set] = defaultdict(set)
    for tag, sv in [(r.tag, r.service) for r in got["risers"]] + list(got.get("apart") or ()):
        have[tag].add(sv)
    seen: Dict[Tuple[bool, str], Tuple[set, set]] = {}
    for a in got.get("adrift") or ():
        may = set(a["services"]) - have.get(a["tag"], set())
        if a["tag"] and (may or not a["services"]):
            x = seen.setdefault((bool(a.get("tied")), a["tag"]), (set(), set()))
            x[0].update(may)
            x[1].add(a["sheet"])
    for (tied, w), tags, sheets in _alike(((tied, _names(sorted(sv, key=_by_service)).replace(" and ", " or ") or "any service"), t, sh) for (tied, t), (sv, sh) in seen.items()):
        n = len(tags)
        left.append((n, f"on the riser diagram ({sheets_said(sheets)}) with no {'floors that could be read' if tied else 'pipe that could be tied to the number'}: {tags_said(tags)}. {_is(n, 'It', 'Each')} may be one more {'riser of any service' if w == 'any service' else w + ' riser'}", ("riser number", "riser numbers")))
    lost = [a for a in got.get("adrift") or () if not a["tag"]]
    if lost:
        left.append((len(lost), f"on the riser diagram ({sheets_said(a['sheet'] for a in lost)}) could not be read: {would}", ("riser number", "riser numbers")))
    if _bare_diagrams(got):
        n = len(_bare_diagrams(got))
        left.append((n, f"({sheets_said(_bare_diagrams(got))}) with no riser number that could be read: a riser that only it shows would be missing from the counts and the feet",
                     ("riser diagram", "riser diagrams")))
    # the numbers of a sheet with the plans of several floors that no diagram shows
    for (sv, on, why), tags, _s in _alike(((sv, on, why), tag, ()) for tag, sv, on, _f, why in _on_no_floor(got)):
        n = len(tags)
        left.append((n, f"{sv} {tags_said(tags)}, on {_apart_said(got, on)}; {why}. {_is(n, 'It is', 'They are')} in no count and in no feet", ("riser number", "riser numbers")))
    # (a number that is a known riser of each service it could be of is nothing more)
    every = {r.service for r in got["risers"]} | {sv for _t, sv in got.get("apart") or ()}
    for no_pipe in (True, False):
        bare = {t: x for t, x in _no_service(got, no_pipe).items() if (set(x[0]) or every) - have.get(t, set())}
        if bare:
            n = len(bare)
            what = "pipe that could be tied to the number" if no_pipe else "service that could be read"
            left.append((n, f"on the plans ({sheets_said(s for _sv, sh in bare.values() for s in sh)}) with no {what}: {tags_said(bare)}. {_is(n, 'It', 'Each')} may be one more riser of a service "
                         f"that does not show {_is(n, 'it', 'them')}", ("riser number", "riser numbers")))


def figures(got: Dict[str, Any], h: Dict[str, Any]) -> Dict[str, Any]:
    """{"counts": [...], "feet": [...], "look": [...], "more": [...], "left": [...]}: what the takeoff says of one set's risers.
    counts  {"service", "n", "least", "why", "sizes", "plans_only", "joins"}
    feet    {"service", "size" (None: not settled), "lf", "floors": {label: feet}, "risers", "why", "checked_by"}
    look    sentences about numbers that ARE in it, to be asked about; more    what those numbers may be short of;
    left    (count, sentence, noun) of what is in no number."""
    from lib.plan_sleeve_sizes import said
    risers: List[Riser] = got["risers"]
    others: Dict[str, set] = defaultdict(set)
    for r in risers:
        if r.state == "both":
            others[r.tag].add(r.service)
    counts, feet, look, more, left = [], [], [], [], []
    order = list(got["under"])
    together: List[str] = []
    for sv in sorted({r.service for r in risers}, key=_by_service):
        mine = [r for r in risers if r.service == sv]
        both, one, joined = ([r for r in mine if r.state in k] for k in (("both",), ("plan", "diagram"), ("joined",)))
        sure: List[Riser] = []
        full = [f"{tags_said(t)} {_is(len(t))} {w}" + (f" (plans {sheets_said(s)})" if s else "")
                for w, t, s in _alike((_why_one(r, got, others), r.tag, r.plan_sheets) for r in one)]
        # (the count says which, the list of what was left out says why)
        alone = [r for r in one if not r.apart]
        nowhere = [tag for tag, s, *_x in _on_no_floor(got) if s == sv]        # (each has its own entry in `left`)
        named = [r.tag for r in alone] + nowhere
        whys = [f"{tags_said(named) if len(named) <= 3 else f'{len(named)} more'} {_is(len(named))} on " + ("the plans only" if not both else "one of the two drawings only")] if named else []
        whys += _not_read(got, sv, {r.tag for r in mine})
        two = [r for r in both if r.twice]
        if two:
            whys.append(f"{tags_said(r.tag for r in two)} {_is(len(two), 'stands', 'stand')} at two pipes, counted once")
            more.append(f"{sv.capitalize()} riser numbers: " + "; ".join(f"{r.tag} stands at two pipes on the plan of {_names([_floor(f) for f in r.twice])}" for r in two)
                        + f". {_is(len(two), 'It', 'Each')} is counted once")
        sizes = Counter(_sized(r) for r in both)
        by_size = "; ".join([f"{n} {_is(n)} {s}" for s, n in sorted(sizes.items(), key=lambda kv: -kv[1]) if s]
                            + ([f"size not settled for {sizes['']}"] if sizes.get("") else []))
        if both:
            counts.append({"service": sv, "n": len(both), "least": bool(whys), "why": "; ".join(whys), "sizes": by_size, "plans_only": False,
                           "joins": goes_on(both, order, explained(got, sv))})
            may = [j for j in counts[-1]["joins"] if not j["proven"]]
            if may:
                on = sheets_said(x for j in may for x in j["sheets"])
                look.append(f"{sv.capitalize()} riser numbers: {joins_said(may, len(both))}. No drawn line was followed from the one to the other. Look on {on}, or ask the "
                            "engineer: one pipe or two")
        else:
            # one kind of drawing only: a number that the plans of two floors show is there, and nothing says it is the last one
            sure = [r for r in one if len(r.plan_sheets) > 1]
            if sure:
                counts.append({"service": sv, "n": len(sure), "least": True, "why": "; ".join(whys), "sizes": "", "plans_only": True, "joins": []})
                more += [f"{sv.capitalize()} riser numbers: {x}" for x in full]
        if one and not sure:
            left.append((len(one), f"{sv}, {'on one of the two drawings only' if len(alone) == len(one) else 'not shown by both drawings at one floor'}: " + "; ".join(full), ("riser", "risers")))
        together += [r.tag for r in joined]
        _feet(sv, both, h, order, feet, left, more, look, said)
    if together:
        n = len(together)
        left.append((n, f"{tags_said(together)}: several risers run together into {_is(n, 'this pipe', 'each of these')}. No riser more, and {_is(n, 'its', 'their')} feet are not in the numbers", ("pipe", "pipes")))
    _left_unread(got, left, more)
    if risers or got.get("apart"):
        left.append((1, NO_FLAT_PIPE, ("kind of pipe", "kinds of pipe")))
    return {"counts": counts, "feet": feet, "look": look, "more": more, "left": left}


def _feet(sv: str, both: List[Riser], h: Dict[str, Any], order: List[str], feet: list, left: list, more: list, look: list, said) -> None:
    """The feet of one service by size, and what is not in them."""
    labels = [label_of(f) for f in order]
    by: Dict[Optional[float], Dict[str, Any]] = {}
    no_height: Dict[Tuple[str, str], set] = defaultdict(set)
    fights: "OrderedDict[tuple, List[tuple]]" = OrderedDict()
    for r in both:
        for f, g, s in r.storeys:
            if len(s["said"]) > 1:
                fights.setdefault(tuple((v, tuple(sh)) for v, sh in s["said"]), []).append((r.tag, f, g))
            hi = _height(h, f, g)
            if hi is None:
                no_height[(f, g)].add(r.tag)
                continue
            d = by.setdefault(s["inches"], {"floors": {}, "risers": set(), "why": set(), "person": False, "unsure": set()})
            d["floors"][label_of(f)] = d["floors"].get(label_of(f), 0.0) + hi[0] / 12.0
            d["risers"].add(r.tag)
            if s.get("unsure"):
                d["unsure"].add(r.tag)
            d["person"] = d["person"] or hi[1] == "person"
            if s["why"]:
                d["why"].add("different sizes are printed" if s["said"] else "no size is printed at the riser" if "stands as near" not in s["why"] else "the size on the diagram stands as near to a branch as to the riser")
    # what only one of the two drawings shows is in no feet: said once for the service
    one = [f"{tags_said(t)} through {w}, read on {who} only" for way, who in (("plan", "the plans"), ("diagram", "the riser diagram"))
           for w, t, _s in _alike((_runs([g for g, x in r.crossed.items() if x == way], order), r.tag, ()) for r in both if way in r.crossed.values())]
    if one:
        more.append(f"{sv.capitalize()} risers, feet: these storeys are not in them, because only one of the two drawings was read to show the pipe there. " + "; ".join(one[:MOST_ALIKE])
                    + (f"; and {len(one) - MOST_ALIKE} more, each on its line in the workbook" if len(one) > MOST_ALIKE else ""))
    short = []
    if no_height and by:
        for w, fs, _s in _alike((_no_height(h, f, g), f, ()) for f, g in sorted(no_height, key=lambda k: order.index(k[0]))):
            short.append(f"the storey above {_names([_floor(f) for f in fs])} is not in it: {w}")
    for size, d in sorted(by.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)):
        why = ["only whole storeys that both drawings show are in it"] + short
        if size is None:
            why.insert(0, "size not settled: " + "; ".join(sorted(d["why"])))
        if d["unsure"]:
            why.insert(0, f"size to confirm at {tags_said(sorted(d['unsure'], key=_key))}: on the riser diagram it stands by the drain and its vent side by side")
        fl = OrderedDict(sorted(d["floors"].items(), key=lambda kv: labels.index(kv[0])))
        feet.append({"service": sv, "size": None if size is None else said(size), "lf": sum(fl.values()), "floors": fl, "risers": sorted(d["risers"], key=_key),
                     "why": "; ".join(why), "by": h["person"] if d["person"] else None})
    if no_height and not by:
        n = len({t for ts in no_height.values() for t in ts})
        why = h.get("why") or "; ".join(OrderedDict.fromkeys(_no_height(h, f, g) for f, g in no_height))
        left.append((n, f"the feet of {_is(n, 'this', 'these')} {sv} {_is(n, 'riser', 'risers')} are not given: {why}", ("riser", "risers")))
    whole = [r.tag for r in both if not r.storeys]
    if whole:
        more.append(f"{sv.capitalize()} risers, feet: {tags_said(whole)} {_is(len(whole))} counted with no feet, because the two drawings do not both show a whole storey of {_is(len(whole), 'it', 'them')}")
    if fights:
        each = []
        for sizes, where in fights.items():
            each.append(f"{tags_said(t for t, _f, _g in where)} ({', '.join(OrderedDict.fromkeys(f'{label_of(f)} to {label_of(g)}' for _t, f, g in where))}): "
                        + " but ".join(f"{said(v)} on {sheets_said(sh)}" for v, sh in sizes))
        look.append(f"{sv.capitalize()} risers: the drawings print different sizes for the same storey, so those feet stand under no size. Ask the engineer which is right. "
                    + "; ".join(each[:MOST_ALIKE]) + (f"; and {len(each) - MOST_ALIKE} more, each on its line in the workbook" if len(each) > MOST_ALIKE else ""))


def of_tracks(read_by_track: Optional[Dict[str, Any]], high: Dict[str, Any], stack_rows: Sequence[dict], sources: Dict[str, dict]) -> List[Dict[str, Any]]:
    """[{"track", "label", "got", "heights"}] of the drawing sets whose risers were read from the same plumbing plans as the takeoff's own rows."""
    from lib.plan_takeoff_trades import track_label
    out = []
    for track, got in sorted((read_by_track or {}).items()):
        mine = [r for r in stack_rows if str(r.get("track") or "filed") == track]
        if not got or not (got["risers"] or got.get("apart")) or not fits(got, mine):
            continue
        src = next((s for r in mine if (s := sources.get(str((r.get("a_sheet") or {}).get("file_id") or "")))), None)
        out.append({"track": track, "label": track_label(track, None, src), "got": got, "heights": high})
    return out


def sheet_floors(pipes: Sequence[Dict[str, Any]]) -> set:
    """{(plumbing plan, a floor it is of)} of the plans the risers stand on."""
    return {(s, label_of(f)) for p in pipes or () for r in p["got"]["risers"] for f, v in r.plan.items() for s in v["sheets"]}


def lines(got: Dict[str, Any], h: Dict[str, Any], label: str) -> Tuple[list, list, list]:
    """(lines, not counted, totals) as lib.plan_takeoff_trades writes them: one line for each riser, with both its sheets."""
    from lib.plan_takeoff_trades import REFUSED, TLine, Total, VERIFIED
    out, no, totals = [], [], []
    others: Dict[str, set] = defaultdict(set)
    for r in got["risers"]:
        if r.state == "both":
            others[r.tag].add(r.service)
    order, same = list(got["under"]), {}
    for sv in {r.service for r in got["risers"]}:
        for j in goes_on([r for r in got["risers"] if r.service == sv and r.state == "both"], order, explained(got, sv)):
            same[(j["low"], sv)] = f"; {'it is' if j['proven'] else 'it may be'} {' or '.join(j['highs'])} going on after a side step"
    for r in got["risers"]:
        level = ", ".join(_floor(f) for f in (r.at or r.plan or ()))
        level = level[:1].upper() + level[1:]
        sheets = ", ".join(r.plan_sheets + [s for s in r.diagram_sheets if s not in r.plan_sheets])
        seen = "; ".join(x for x in (
            "plans: " + ", ".join(f"{label_of(f)} {'/'.join([*sorted(v['ways']), *([v['drops']] if v.get('drops') else [])]) or 'no direction read'}" for f, v in r.plan.items()) if r.plan else "",
            "also on " + _apart_said(got, r.apart) if r.apart else "",
            "; ".join(f"riser diagram {d['sheet']} goes through " + (", ".join(label_of(f) for f in reversed(d["passes"])) or "no floor") for d in r.diagram)) if x)
        item = f"Riser {r.tag}"
        if r.state != "both":
            why = "several risers run together into this pipe: not counted as a riser of its own" if r.state == "joined" else _why_one(r, got, others)
            no.append(TLine(TRADE, item, r.service, COUNT_BASIS, level, sheets, label, None, "ea", "riser number on the plan and on the riser diagram", sheets, seen, REFUSED, "", why))
            continue
        out.append(TLine(TRADE, item, r.service, COUNT_BASIS, level, sheets, label, 1.0, "ea", "the plan and the riser diagram both show this number and service at these floors" if r.at else
                         "the riser diagram and the plans of two sheets show this number and service; on which of their floors is not known" if len(r.apart) > 1 else
                         "the riser diagram takes this number and service through every floor the plan sheet draws", sheets, seen, VERIFIED,
                         "one riser number, whatever the number of floors it runs through" + same.get((r.tag, r.service), "")))
        for f, g, s in r.storeys:
            hi = _height(h, f, g)
            from lib.plan_sleeve_sizes import said
            size = said(s["inches"]) if s["inches"] else "size not settled: " + (s["why"] or "") + "".join(f"; {said(v)} on {', '.join(sh)}" for v, sh in s["said"])
            line = dict(trade=TRADE, item=item, detail=f"{r.service}, {size}", basis=FEET_BASIS, level=f"{_floor(f)} to {_floor(g)}", sheet=sheets, track=label, unit="LF",
                        method="both drawings take it through the floor under and the floor over this storey", source=sheets, evidence=seen)
            if hi is None:
                no.append(TLine(**line, qty=None, status=REFUSED, reason=_no_height(h, f, g)))
            else:
                out.append(TLine(**line, qty=round(hi[0] / 12.0 + 1e-9, 2), status=VERIFIED,
                                 note=f"floor to floor {'on sheet ' + str(h.get('sheet')) if hi[1] == 'sheet' else 'entered by ' + str(h['person'].get('by'))}" + (f"; size to confirm: {s['unsure']}" if s.get("unsure") else "")))
    # a number that only a sheet with the plans of several floors shows, and no pipe of a diagram: a line of its own, with both reasons
    for tag, sv, on, floors, why in _on_no_floor(got):
        level = "" if None in floors else " or ".join(_floor(f) for f in sorted(floors, key=lambda f: order.index(f) if f in order else len(order)))
        no.append(TLine(TRADE, f"Riser {tag}", sv, COUNT_BASIS, level[:1].upper() + level[1:], ", ".join(on), label, None, "ea", "riser number on the plan and on the riser diagram",
                        ", ".join(on), "on " + _apart_said(got, on), REFUSED, "", f"{why}. It is on {_apart_said(got, on)}"))
    fig = figures(got, h)
    for c in fig["counts"]:
        totals.append(Total(TRADE, count_name(c), COUNT_BASIS, label, float(c["n"]), "ea", c["n"], c["why"]))
    for x in fig["feet"]:
        totals.append(Total(TRADE, feet_name(x), FEET_BASIS, label, round(x["lf"] + 1e-9, 2), "LF", len(x["risers"]), x["why"]))
    return out, no, totals


def count_name(c: Dict[str, Any]) -> str:
    return f"{c['service'].capitalize()} riser numbers" + (", seen on the plans only" if c["plans_only"] else "")


def feet_name(x: Dict[str, Any]) -> str:
    return f"{x['service'].capitalize()} risers, {x['size'] + ' pipe' if x['size'] else 'size not settled'} (length, whole storeys)"


def items(pipes: Sequence[Dict[str, Any]], which_set) -> Tuple[list, list, list]:
    """(rows, entries left out, entries about what IS in the numbers: to look at, or what may be more) for the plain page (lib.plan_takeoff_plain) from [{"label", "got", "heights"}]."""
    from lib import plan_takeoff_plain as W
    trade = W.TRADE_NAME[TRADE]
    rows, left, look = [], [], []
    for p in pipes or ():
        sk, fig = which_set(p["label"]), figures(p["got"], p["heights"])
        for c in fig["counts"]:
            joins = joins_said(c["joins"], c["n"])
            rows.append(W.Item(sk, trade, count_name(c) + (W.AT_LEAST_NAME if c["least"] else ""), c["n"], "each", not c["least"], "", minimum=c["least"],
                               exact="" if c["least"] else c["sizes"], caveat="" if c["least"] else joins,
                               minimum_why=("At least this many - " + "; ".join(x for x in (c["sizes"], joins, c["why"]) if x)) if c["least"] else ""))
        for x in fig["feet"]:
            who = [str(x["by"]["by"])] if x["by"] else []
            rows.append(W.Item(sk, trade, feet_name(x) + W.AT_LEAST_NAME, round(x["lf"] + 1e-9, 2), "LF", False, "", tuple((f, round(v + 1e-9, 2)) for f, v in x["floors"].items()),
                               minimum=True, minimum_why="At least this much - " + "; ".join(([f"with the floor to floor height {who[0]} entered"] if who else []) + [x["why"]]),
                               part_checked_by=tuple(who)))
        left += [W.NotChecked(sk, trade, what, n, "gap", noun) for n, what, noun in fig["left"]]
        look += [W.NotChecked(sk, trade, what, 1, "check") for what in fig["look"]] + [W.NotChecked(sk, trade, what, 1, "more") for what in fig["more"]]
    return rows, left, look
