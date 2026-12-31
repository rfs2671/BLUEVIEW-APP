"""ONE JOB, SOME FLOORS: the takeoff cut to what a person asks for ("sheetrock, floor 3"), for the screen, the Excel and the PDF.

Nothing is counted here: the rows are lib.plan_takeoff_plain's own, put under the trade that buys them. A trade on the drawings (Walls) is not a trade on a
job: the same wall is framing, sheetrock or concrete, so a row goes to every job its legend entry names, and a wall whose make-up is not known goes to all the
wall jobs, marked so. A row is never dropped in silence: one with no split by floor stays, without a number, and says that.

TILE is the floor area the plans print in bathrooms. MIRRORS and wall tile are on the interior design drawings (lib.plan_design_sheets): both say so, and
whether the set has any."""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

from lib import plan_design_sheets as D
from lib import plan_takeoff_plain as P

#: (key, what the button says), in the order of a job
JOBS: Tuple[Tuple[str, str], ...] = (
    ("framing", "Framing"), ("sheetrock", "Sheetrock"), ("concrete", "Concrete"), ("masonry", "Block walls"), ("steel", "Steel and structure"),
    ("doors", "Doors and windows"), ("plumbing", "Plumbing"), ("equipment", "Equipment"), ("lighting", "Lighting"), ("tile", "Tile"),
    ("mirrors", "Mirrors"), ("areas", "Room areas"))
LABEL = dict(JOBS)
WALL_JOBS = frozenset(("framing", "sheetrock", "concrete"))
_TRADE = {"Doors and windows": "doors", "Equipment": "equipment", "Plumbing": "plumbing", "Plumbing pipes (stacks)": "plumbing", "Roof drains": "plumbing",
          "Concrete": "concrete", "Masonry": "masonry", "Sheetrock": "sheetrock", "Room areas": "areas"}
#: what a wall line's basis (lib.plan_takeoff_trades) says it is made of
_BASIS = ((re.compile(r"\(concrete|concrete wall", re.I), "concrete"), (re.compile(r"\bcmu\b|block|masonry", re.I), "masonry"),
          (re.compile(r"framing|measured wall runs|furring", re.I), "framing"), (re.compile(r"sheetrock|board", re.I), "sheetrock"))
_BATH = re.compile(r"\bBATH|\bPOWDER\b|\bTOILET|\bSHOWER|\bW\.?C\.?\b|\bLAVATOR|\bREST ?ROOM", re.I)
_SINK = re.compile(r"\blavator", re.I)
NOT_KNOWN = "what this wall is made of is not known, so it is on the framing, sheetrock and concrete lists"
NO_SPLIT = "the drawings give this number for the whole building, not floor by floor"
TILE_ROW = "Bathroom floors, area as printed on the plans"
TILE_NOTE = "Only bathroom floors, as printed on the floor plans."
NO_TILE = "No bathroom floor area is printed on the floor plans here."


class Source(NamedTuple):
    """What a list is cut from, small enough to be kept with the summary (server._takeoff_built)."""
    plain: P.Plain
    made: Dict[str, Set[str]]
    sheet_floors: Dict[str, List[str]]


class Picked(NamedTuple):
    plain: P.Plain
    jobs: Tuple[str, ...]
    floors: Tuple[str, ...]
    notes: Tuple[str, ...]
    walls: bool                  # the floor-by-floor wall list belongs to it

    @property
    def title(self) -> str:
        return ", ".join(LABEL[j] for j in self.jobs) if self.jobs else "Every trade"

    @property
    def where(self) -> str:
        return ", ".join(P.floor_label(f) for f in self.floors) if self.floors else "The whole building"


def _made_of(takeoff) -> Dict[str, Set[str]]:
    """{a wall item: the jobs its lines' bases name}."""
    out: Dict[str, Set[str]] = {}
    tr = takeoff.trades
    for x in [*(tr.lines if tr else ()), *(tr.totals if tr else ())]:
        if x.trade == "Walls":
            out.setdefault(x.item, set()).update(j for rx, j in _BASIS if rx.search(x.basis or ""))
    return out


def jobs_of(row: P.Item, made: Dict[str, Set[str]], sized_columns: bool = False) -> Tuple[Set[str], bool]:
    """(the jobs that buy this row, whether what it is made of is known)."""
    if row.trade == "Structure":
        return {"concrete" if "concrete" in row.what.lower() or (sized_columns and row.what.startswith("Columns")) else "steel"}, True
    if row.trade != "Walls":
        job = _TRADE.get(row.trade) or ("lighting" if "light" in row.trade.lower() else None)
        return ({job} if job else set()), True
    what = row.what.lower()
    if "sheetrock" in what or "board" in what:
        return {"sheetrock"}, True
    if what.startswith(("framed walls", "furring")) or row.what == "Wall square feet":
        return {"framing", "sheetrock"}, True
    if "framing" in what:
        return {"framing"}, True
    if what.startswith("concrete"):
        return {"concrete"}, True
    item = max((i for i in made if row.what == i or row.what.startswith((i + " (", i + ":"))), key=len, default=None)
    got = made.get(item) or set()
    return (set(got), True) if got else (set(WALL_JOBS), False)


def _split(r: P.Item, tr) -> P.Item:
    """A row of columns or board says only the building's number; its own lines say the floors. Used only when they add up to it."""
    if r.floors or r.not_counted or r.qty is None or r.trade not in ("Concrete", "Sheetrock") or tr is None:
        return r
    got: Dict[str, float] = {}
    for x in tr.lines:
        if x.trade == r.trade and x.qty is not None and P.which_set(x.track) == r.set_key \
                and r.what.removesuffix(P.AT_LEAST_NAME) == f"{x.item}: {P._COLUMN_BASIS.get(x.basis, x.basis)}":
            for k in [P.floor_label_key(f) for f in x.typical] or [P.floor_key(x.level)]:      # one plan for three floors: its number is each floor's
                got[k] = got.get(k, 0.0) + float(x.qty)
    if not got or "Other" in got or abs(sum(got.values()) - float(r.qty)) > 0.05:
        return r
    return r._replace(floors=tuple((f, P._r(got[f])) for f in sorted(got, key=P._floor_order)))


def source(takeoff, only: Optional[str] = None) -> Source:
    takeoff = P.only_set(takeoff, only)
    p = P.plain(takeoff, takeoff.height)
    return Source(p._replace(rows=[_split(r, takeoff.trades) for r in p.rows]), _made_of(takeoff), P._sheet_floors(takeoff))


#: the openings of a wall type are the whole building's: a floor's line does not say that figure
_OPENINGS = re.compile(r"(?<=\(length, )[\d.,]+ ft of (?=openings left out\))")


def _on_floors(r: P.Item, floors: Sequence[str], beside: Set[Tuple[str, str]] = frozenset()) -> Optional[P.Item]:
    """The row on these floors only; None when it is on none of them. `beside`: (a column item, a floor) that another row does have, so that a figure of it
    with no number there (a floor without a height) is said and not dropped."""
    if not floors:
        return r
    r = r._replace(what=_OPENINGS.sub("", r.what))
    if not r.floors and not r.not_counted and r.qty is None:
        return r
    if not r.floors and not r.not_counted:
        return r._replace(qty=None, checked=False, minimum=False, why=NO_SPLIT, caveat="", exact="", sizes="", numbers="")
    mine = tuple((f, q) for f, q in r.floors if f in floors)
    gone = tuple(f for f in r.not_counted if f in floors)
    if not mine and not gone:
        open_ = [f for f in floors if (_item_of(r), f) in beside]
        return r._replace(qty=None, checked=False, minimum=False, floors=(), caveat="", exact="", sizes="", numbers="", why="There is no number for "
                          + " and ".join(P.floor_label(f) for f in open_) + " yet") if open_ and (r.minimum or not r.checked) else None
    open_ = tuple(f for f in floors if f in gone or f in r.unfinished or f in r.least_floors)
    at = " and ".join(P.floor_label(f) for f in open_)
    # a building number that is "at least" for a reason no floor carries: the floor's own cannot be called finished either
    stand = dict(r.stands_on)
    own = bool(mine) and all(f in stand for f, _q in mine)                  # (each of these floors has a number of its own that stands)
    least = bool(open_) or bool(r.minimum and not r.least_floors and not own) or bool(r.qty is not None and not r.checked and not (r.unfinished or r.least_floors or own))
    if not mine:
        return r._replace(qty=None, checked=False, minimum=False, floors=(), not_counted=gone, why=f"Not counted on {at}: " + _lower(r.why or r.minimum_why), caveat="",
                          exact="", sizes="", numbers="")
    qty = P._r(sum(q for _f, q in mine))
    unf, so_far = tuple(f for f in r.unfinished if f in floors), tuple(f for f in r.so_far if f in floors)
    if not qty:                   # nothing of it is settled on these floors: a line without a number while one is open, else no line
        return r._replace(qty=None, checked=False, minimum=False, floors=(), unfinished=(), least_floors=(), why=f"Not counted on {at}: nothing of it is settled there yet", caveat="", exact="", sizes="",
                          numbers="") if open_ else None
    return r._replace(qty=qty, floors=mine, not_counted=gone, unfinished=unf, least_floors=tuple(f for f in r.least_floors if f in floors), minimum=least and not unf,
                      checked=not least and r.checked or bool(not least and (r.unfinished or r.least_floors or own)),
                      exact="" if least else _why_they_stand([stand[f] for f, _q in mine]) if own else r.exact, stands_on=tuple((f, w) for f, w in r.stands_on if f in floors), sizes="", numbers="",
                      what=r.what + P.AT_LEAST_NAME if r.qty is None and r.least_floors and least and not unf else r.what if least or not r.what.endswith(P.AT_LEAST_NAME) else r.what[: -len(P.AT_LEAST_NAME)],
                      minimum_why=(f"{at}: " if at else "") + (r.minimum_why or r.why or P.AT_LEAST_WHY) if least and not unf else "",
                      so_far=so_far,
                      why="" if not unf else f"At least this much on {at}: some walls there are still open" if not so_far else
                      f"Counted so far on {at}, not settled: " + P._open_reason(r))


def _why_they_stand(whys: Sequence[str]) -> str:
    """Why the number of several floors stands: the weakest of what each of them rests on."""
    if any(w.startswith(P._pcp.WORDS) for w in whys):
        return P._pcp.WORDS
    return whys[0] if len(whys) == 1 else "the number of every floor is exact" if all(whys) else ""


def _item_of(r: P.Item) -> str:
    return r.what.split(":")[0] if r.trade in ("Concrete", "Sheetrock") and ":" in r.what else ""


def _lower(t: str) -> str:
    return re.sub(r"^" + re.escape(P.NOT_COUNTED) + r"\s*-\s*", "", t or "the drawings do not settle it")


def _tile(p: P.Plain, floors: Sequence[str], sheet_floors: Dict[str, List[str]]) -> List[P.Item]:
    out = []
    for k in P.SET_ORDER:
        rooms = [q for q in p.printed if q.set_key == k and _BATH.search(q.name) and q.kind != "not_room"]
        if not rooms:
            continue
        good = [q._replace(name="BATHROOM") for q in rooms if q.kind not in ("refused", "unread")]
        rows, _left = P.area_rows(good, sheet_floors)
        by = {f: round(sum(r.sf for r in rows if r.floor == f), 2) for f in sorted({r.floor for r in rows}, key=P._floor_order)}
        n = {f: sum(r.rooms for r in rows if r.floor == f) for f in by}
        use = [f for f in by if not floors or f in floors]
        bad = len(rooms) - len(good)
        if not use:
            continue
        cav = P.AREA_AS_PRINTED + (f"; {bad} more bathroom{'s print' if bad > 1 else ' prints'} two different areas and {'are' if bad > 1 else 'is'} not in it" if bad else "")
        for what, unit, d in ((TILE_ROW, "SF", by), ("Bathrooms in that area", "each", n)):
            out.append(P.Item(k, "Tile", what, P._r(sum(d[f] for f in use)), unit, not bad, "", tuple((f, d[f]) for f in use), minimum=bool(bad), minimum_why=cav if bad else "",
                              caveat="" if bad else cav))
    return out


def pick(src: Source, jobs: Iterable[str] = (), floors: Iterable[str] = (), only: Optional[str] = None) -> Picked:
    """The takeoff of `jobs` on `floors` (none named: every one). ValueError names what is not a job."""
    p = src.plain
    asked = set(jobs)
    want = tuple(j for j, _l in JOBS if j in asked)
    if asked - set(LABEL):
        raise ValueError(f"No such trade: {', '.join(sorted(asked - set(LABEL)))}")
    fl = tuple(sorted(dict.fromkeys(str(f) for f in floors), key=P._floor_order))
    sized = _sized(p)
    beside = {(_item_of(r), f) for r in p.rows if _item_of(r) for f, _q in r.floors}
    rows, notes = [], []
    for r in p.rows:
        if only not in (None, r.set_key):
            continue
        mine, known = jobs_of(r, src.made, sized)
        if want and not mine & set(want):
            continue
        r = _on_floors(r, fl, beside)
        if r is None:
            continue
        rows.append(r if known or not want or r.qty is None else r._replace(caveat="; ".join(x for x in (r.caveat, NOT_KNOWN) if x)))
    if "tile" in want:
        tile = [r for r in _tile(p, fl, src.sheet_floors) if only in (None, r.set_key)]
        rows += tile
        notes += [TILE_NOTE if tile else NO_TILE, D.said(p.design or (), "Wall tile and tile in other rooms")]
    if "mirrors" in want:
        sinks = [r for x in p.rows if _is_sink(x) and only in (None, x.set_key) for r in [_on_floors(x, fl)] if r and r.qty is not None]
        notes.append(D.said(p.design or (), "Mirrors") + "".join(f" For your own check: {P._fmt(r.qty)} bathroom sinks were counted." for r in sinks[:1]))
    if not want and p.finishes:
        notes.append(p.finishes)
    # what was left out, of the trades on this list: the whole building's, since an entry names its floors in words
    trades = {r.trade for r in rows} | {t for t, j in _TRADE.items() if j in want}
    trades |= ({"Walls"} if WALL_JOBS & set(want) else set()) | ({"Structure"} if {"concrete", "steel"} & set(want) else set())

    def cut(ns):
        return [n for n in ns if n.in_set(only) and (not want or any(t.strip() in trades for _s, x in n.of() for t in str(x).split(",")))]
    here = lambda k: only in (None, k)  # noqa: E731
    all_areas = not want or "areas" in want
    q = p._replace(rows=rows, not_checked=cut(p.not_checked), areas=tuple(a for a in p.areas if all_areas and here(a.set_key) and (not fl or a.floor in fl)),
                   printed=tuple(x for x in p.printed if all_areas and not fl and here(x.set_key)), area_left=p.area_left if all_areas else (),
                   to_check=tuple(cut(p.to_check)), more=tuple(cut(p.more)), passed_over=())
    if fl and q.not_checked:
        notes.append("What was left out is listed for the whole building.")
    return Picked(q, want, fl, tuple(notes), bool(not want or WALL_JOBS & set(want)))


def _sized(p: P.Plain) -> bool:
    return any(r.trade == "Concrete" and r.what.startswith("Columns") for r in p.rows)


def _is_sink(r: P.Item) -> bool:
    return r.trade == "Plumbing" and r.qty is not None and bool(_SINK.search(r.what))


def choices(src: Source) -> Dict[str, Any]:
    """The buttons of the screen: the jobs that have something to show and the floors any row is split by."""
    p = src.plain
    have: Set[str] = set()
    for r in p.rows:
        have |= jobs_of(r, src.made, _sized(p))[0]
    if p.areas:
        have.add("areas")
    if have:                      # always asked for on a job: with nothing to count, the answer says which drawings they come from
        have |= {"tile", "mirrors"}
    floors = {f for f in p.floors_used() if f != "Other"} | {a.floor for a in p.areas if a.floor != "Other"}
    return {"jobs": [{"key": j, "label": t} for j, t in JOBS if j in have], "floors": [{"key": f, "label": P.floor_label(f)} for f in sorted(floors, key=P._floor_order)]}


def _why_shown(r: P.Item) -> str:
    """The line under a row's number. A number that stands on the plans says so with its own name in it: the app's versions on phones that
    do not know that state show this line as it is, and one sentence many rows share they put under "Why many of these are not finished"."""
    if not r.checked:
        return r.checked_text
    name = re.sub(r"\s*\(.*$", "", r.what).strip()
    # (they cut a line at its first full stop with a plain space behind it)
    also = P.caveat_said(r.caveat) if r.caveat else ""
    return f"{name}: {r.on_plans[0].lower()}{r.on_plans[1:]}{' ' if also else ''}{also}".replace(". ", ".\u00a0") if r.on_plans else also


def view(got: Picked) -> Dict[str, Any]:
    """What the screen lists: the rows with their numbers, then what is not in them."""
    p, sets = got.plain, P._sets(got.plain, None)
    out = []
    for k in sets:
        for r in p.rows:
            if r.set_key == k:
                out.append({"set": P.SET_NAME[k] if len(sets) > 1 else "", "trade": r.trade, "what": r.what, "qty": r.qty, "unit": P.shown_unit(r.unit), "at_least": r.qty is not None and bool(r.minimum or r.unfinished) and not r.so_far,
                            **({"so_far": True} if r.qty is not None and r.so_far else {}),
                            "checked": r.checked, "why": _why_shown(r), "on_plans": r.on_plans if r.checked else "", "beside": P.caveat_said(r.caveat) if r.checked and r.on_plans and r.caveat else "", "sum": r.what == P.WALL_TOTAL or P.is_sum_row(r)})
        for a in ([] if not any(x.set_key == k for x in p.areas) else P.area_table(p, k)[1]):
            out.append({"set": P.SET_NAME[k] if len(sets) > 1 else "", "trade": "Room areas", "what": f"{P.floor_label(str(a[0]))}: rooms with a printed area", "qty": a[-2], "unit": "rooms",
                        "at_least": False, "checked": True, "why": f"{P._fmt(a[-1])} sq ft in all, as printed on the drawings", "sum": False})
    return {"title": got.title, "where": got.where, "rows": out, "notes": list(got.notes), "left_out": P.left_out_count(p.not_checked)}


__all__ = ["JOBS", "LABEL", "Source", "source", "Picked", "pick", "choices", "view", "jobs_of", "NO_SPLIT", "NOT_KNOWN", "TILE_ROW"]
