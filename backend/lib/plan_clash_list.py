"""The clash list as a person reads it: one item for one place, and a short list to start with.

`join_same_place` makes one item of two that show the same thing at the same place of the same drawing (a pipe that stands in a beam,
said by the pipes and again by the holes). `tell_apart` gives two places with the same words a side of the drawing. `fold` puts places of
one sort and one answer under one line when the list is long; the places stay in the line (`places`), each with its own words and
picture. Nothing is dropped: `every_place` gives them all back, in order, for the workbook and the counts.

Pure: dicts in, dicts out. Works on the items at the time they are read; nothing of this is stored."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lib import plan_floor_order as FO

FLAG, SITE, DIFF = "flag", "within_tolerance", "plan_difference"
#: a person sees at most this many lines first
LINES_FIRST = 12
#: a sort with this many places is one line when the list is longer than that; the last with two, only when it still is
FOLD_AT = 3

_ORDER = {FLAG: 0, SITE: 1, DIFF: 2}

#: sort -> (the line's words for n places, what to know and do). The words never say more than each of the places says
SORTS: Dict[str, Tuple[str, str]] = {
    "way_out": ("{n} places where something stands in a way out: a corridor, a lobby or a door",
                "People leave the building this way in a fire, so the width counts."),
    "open_room": ("{n} places where pipes come up in the open floor of a room",
                  "The app found no wall or shaft around these pipes. Find out where each one should stand before its hole is made."),
    "goes_up": ("{n} places where pipes go up from the open part of a room",
                "The notes say these pipes only go up from this floor, so no hole in it belongs to them. Most such pipes turn at the ceiling."),
    "fixture": ("{n} places where pipes are drawn in a bathtub or another fixture", "A pipe cannot come up there."),
    "beside": ("{n} places where a pipe is drawn close beside concrete, not in it",
               "The pipe is drawn clear of the concrete. How thick it is could not be read, so a thick one could reach it."),
    "wall": ("{n} places where pipes or holes are drawn in or against a concrete wall", "A hole in such a wall can cut its steel bars."),
    "beam": ("{n} places where pipes or holes are drawn in or against a concrete beam", "A hole in a beam can cut its steel bars."),
    "no_hole": ("{n} groups of pipes with no hole drawn near them, or with the hole drawn away from them", "A hole that is not left before the pour has to be drilled afterwards."),
    "drains": ("{n} places where a drain or a vent has no hole, or its hole is drawn away from it", "A hole that is not left before the pour has to be drilled afterwards."),
    "in_opening": ("{n} places where pipes stand in an opening made for something else", "Find out whether both fit."),
    "line_up": ("{n} places where the holes do not line up from one floor to the next", "Where a hole does not go on, the pipe has to turn or the next hole is missing."),
    "floor_openings": ("{n} places with a floor opening that is not settled", "The structural plan has to show every big opening before the floor is poured."),
    "moved": ("{n} places where the two plans put a column or a concrete wall in a different place or turn it", "It can only stand in one of them, so this is settled before the forms are set. The biggest difference comes first."),
    "walls": ("{n} concrete walls drawn differently on the two plans", "The structural plan and the architect's plan have to show the same wall."),
    "columns": ("{n} places where a column is drawn differently on the two plans", "The structural plan and the architect's plan have to show the same column."),
    "steel_wall": ("{n} steel walls or frames with pipes drawn in them", "They keep the building from swaying, and a hole can cut their steel."),
    "steel_member": ("{n} places where pipes are drawn in steel beams, posts or bearing walls", "The hole for a pipe there would cut steel that carries the building."),
    "steel_opening": ("{n} places where a window or a door is drawn where the structural plan puts steel", "Both plans have to show the same thing before the wall is framed."),
    "plans": ("{n} places where the structural plan and the architect's plan differ", "Both plans have to show the same thing before the pour."),
}

_DO = {FLAG: "Flag for engineer review before pouring.", SITE: "Check each place on site before pouring.", DIFF: "Ask the engineer and the architect which plan is right."}
#: steel is framed, not poured
_DO_STEEL = {FLAG: "Flag for engineer review before framing.", SITE: "Check each place on site before framing.", DIFF: _DO[DIFF]}


def sort_of(i: dict) -> Optional[str]:
    k, rank, title = i.get("kind"), i.get("rank"), str(i.get("title") or "")
    if i.get("sort") == "beside" and rank == 0:                 # beside the concrete, and in a way out: the way out is what matters
        return "way_out"
    if i.get("sort") in SORTS:
        return i["sort"]
    if k in ("exit_width",) or k == "pipes_in_open_floor" and rank == 0:
        return "way_out"
    if k == "pipes_in_open_floor" and i.get("goes_up"):
        return "goes_up"
    if k == "pipes_in_open_floor":
        if re.search(r"bath|tub|shower|toilet|sink|fixture|counter|bench|cabinet", title, re.I):
            return "fixture"
        return "open_room"
    if k == "vertical_in_concrete_wall" or k == "unread_pipe_symbols" and rank == 1 and re.search(r"\bwall\b", title):
        return "wall"
    if k == "vertical_through_beam" or k == "unread_pipe_symbols" and rank == 1 and re.search(r"\bbeam\b", title):
        return "beam"
    if k == "unread_pipe_symbols" and re.search(r"no (sleeve|hole)|(sleeve|hole)s? is drawn", title):
        return "drains"
    if k == "structure_vs_architect":
        return "columns" if re.match(r"(\d+ more )?columns?\b", title, re.I) else "plans"
    return {"pipes_without_hole": "no_hole", "pipes_in_openings": "in_opening", "holes_floor_to_floor": "line_up", "big_openings": "floor_openings",
            "openings_without_shaft": "floor_openings", "pipes_in_steel_frame": "steel_wall", "steel_members": "steel_member", "steel_openings": "steel_opening"}.get(str(k))


def every_place(items: Sequence[dict]) -> List[dict]:
    """The places of a list, the ones under a folded line in its stead."""
    out: List[dict] = []
    for i in items or ():
        out += every_place(i["places"]) if i.get("places") else [i]
    return out


# ---- one item for one place

def _spots(i: dict) -> List[Tuple[float, float, float]]:
    c = i.get("crop") or {}
    out = [(float(m[0]), float(m[1]), max(float(m[2]) if len(m) > 2 else 0.0, 0.5)) for m in c.get("marks") or ()]
    for h in c.get("hits") or ():
        p = [(float(q[0]), float(q[1])) for q in h if isinstance(q, (list, tuple)) and len(q) == 2]
        if p:
            xs, ys = [q[0] for q in p], [q[1] for q in p]
            out.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(0.25 * min(max(xs) - min(xs), max(ys) - min(ys)), 0.5)))
    return out


def _members(i: dict) -> List[Tuple[float, float, float, float]]:
    c = i.get("crop") or {}
    out = []
    for m in [c.get("member"), *(c.get("members") or ())]:
        p = [(float(q[0]), float(q[1])) for q in m or () if isinstance(q, (list, tuple)) and len(q) == 2]
        if len(p) >= 3:
            out.append((min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)))
    return out


def _floors(i: dict) -> set:
    return {str(f).lower() for f in i.get("floors") or ([i["floor"]] if i.get("floor") is not None else [])}


def _same_spots(a: dict, b: dict) -> bool:
    """At least half of the marks of each lie on marks of the other: an item that marks a whole floor, or two groups of
    pipes, never takes in the one it shares."""
    pa, pb = _spots(a), _spots(b)
    if not pa or not pb:
        return False
    if len(pa) > len(pb):
        pa, pb = pb, pa
    on = sum(1 for p in pa if any(math.dist(p[:2], q[:2]) <= max(p[2], q[2]) for q in pb))
    box = ((a if _spots(a) == pa else b).get("crop") or {}).get("box")
    return 2 * on >= len(pb) and bool(box) and all(box[0] <= q[0] <= box[2] and box[1] <= q[1] <= box[3] for q in pb)


def _same_member(a: dict, b: dict) -> bool:
    """The same concrete, and marks beside each other in it: two pipes at the two ends of a long wall are two places."""
    def same(u, v):
        ix, iy = min(u[2], v[2]) - max(u[0], v[0]), min(u[3], v[3]) - max(u[1], v[1])
        if ix <= 0 or iy <= 0:
            return False
        area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
        return ix * iy >= 0.8 * max(area(u), area(v), 1e-9)
    ma, mb = _members(a), _members(b)
    if not ma or not mb or not all(any(same(u, v) for v in mb) for u in ma) or not all(any(same(u, v) for u in ma) for v in mb):
        return False
    pa, pb = _spots(a), _spots(b)
    if not pa or not pb:
        return not pa and not pb and a.get("kind") != b.get("kind")       # one check that made two items of one piece of concrete meant two things
    span = lambda p: (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))
    u, v = span(pa), span(pb)
    gap = math.hypot(max(u[0] - v[2], v[0] - u[2], 0.0), max(u[1] - v[3], v[1] - u[3], 0.0))
    m = next(w for w in _members(a) if any(same(w, z) for z in _members(b)))
    return gap <= 2 * min(m[2] - m[0], m[3] - m[1])


#: what is asked of pipes about their holes: settled where the pipes stand in one opening
_HOLE_KINDS = ("pipes_without_hole", "unread_pipe_symbols")


def _inside(p: Sequence[float], poly: Sequence[Sequence[float]]) -> bool:
    x, y, on = p[0], p[1], False
    for (x1, y1), (x2, y2) in zip(poly, [*poly[1:], poly[0]]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            on = not on
    return on


def join_in_openings(items: Sequence[dict]) -> List[dict]:
    """Pipes that all stand in one opening are one place, however many tags they carry: "no hole near these pipes" of each tag is said in the opening's
    item. Where the architect calls the opening a shaft the opening is their hole, so nothing more serious is said of them than of the opening."""
    items = list(items)
    gone = set()
    for n, a in enumerate(items):
        crop = a.get("crop") or {}
        if a.get("kind") != "pipes_in_openings" or not crop.get("hits"):
            continue
        said = []
        for m, b in enumerate(items):
            c = b.get("crop") or {}
            marks = c.get("marks") or []
            if m in gone or b.get("kind") not in _HOLE_KINDS or b.get("member") or c.get("member") or b.get("track") != a.get("track") or c.get("page_id") != crop.get("page_id") \
                    or not marks or not _floors(b) or not _floors(b) <= _floors(a) or not all(any(_inside(q, h) for h in crop["hits"]) for q in marks):
                continue
            gone.add(m)
            said.append(b)
        if said:
            tags = list(dict.fromkeys(t.strip() for b in said for t in str(b.get("tag") or "").split(",") if t.strip()))
            who = ("pipes " + ", ".join(tags) if len(tags) > 1 else "pipe group " + tags[0]) if tags else "these pipes"
            words = f"the sleeve drawing draws no hole of their own for {who} near them" + (": this opening may be meant for them" if a.get("called") else "")
            worst = a["status"] if a.get("called") else min([a["status"], *(b["status"] for b in said)], key=lambda s: _ORDER.get(s, 0))
            items[n] = dict(a, detail=[*(a.get("detail") or []), {"label": "Pipe holes", "value": words}], note=f"{a.get('note') or ''} Pipe holes: {words}.".strip(), status=worst,
                            joined=[*(a.get("joined") or []), *(b.get("id") for b in said)], sheets=list(dict.fromkeys([*(a.get("sheets") or []), *(s for b in said for s in b.get("sheets") or [])])))
    return [i for m, i in enumerate(items) if m not in gone]


_NO_WALL = re.compile(r"(?:away from the walls, |(on the open floor), )?with no wall (?:or shaft )?found around (it|them)")


def _meets_concrete(a: dict, b: dict) -> Tuple[int, int, int]:
    """Of the pipes the open-floor check lists (`a`, by their places on the architect's plan) and the ones the comparison with the concrete marks in
    `b`: (how many of `a` are in `b`, how many of `b` are in `a`, how many `a` has on that plan)."""
    crop = b.get("crop") or {}
    if not a.get("at_arch") or not (crop.get("member") or crop.get("members")) or a.get("track") != b.get("track") or not _floors(a) & _floors(b):
        return 0, 0, 0
    mine, marks = [q for q in a["at_arch"] if str(q[0]) == str(crop.get("page_id"))], crop.get("marks") or []
    one = lambda p, q: math.dist(p[1:3], q[:2]) <= max(float(p[3]), float(q[2]) if len(q) > 2 else 0.0, 0.5)      # noqa: E731
    return sum(1 for p in mine if any(one(p, q) for q in marks)), sum(1 for q in marks if any(one(p, q) for p in mine)), len(mine)


def _within(a: dict, b: dict) -> bool:
    """`b` can be said in the line of `a`: it is no more serious, and stands on no floor `a` does not name."""
    return _ORDER.get(a.get("status"), 0) <= _ORDER.get(b.get("status"), 0) and bool(_floors(b)) and _floors(b) <= _floors(a)


def _take_in(a: dict, b: dict, says: str) -> dict:
    """`a` with `b` said in it: in its lines, not only behind the tap, because `b` had a line of its own."""
    where = "" if b.get("place") in (None, "", a.get("place")) else f" ({str(b['place']).rstrip('. ')})"
    words = f"{str(b['title']).rstrip('.')}{where}. {' '.join(b.get('story') or [])}".strip()
    return dict(a, rank=min(a.get("rank", 1), b.get("rank", 1)), joined=[*(a.get("joined") or []), b.get("id"), *(b.get("joined") or [])], story=[*(a.get("story") or []), *([f"Also here: {says}"] if says else [])],
                detail=[*(a.get("detail") or []), {"label": "Also at this place", "value": words}], note=f"{a.get('note') or ''} Also at this place: {words}".strip(),
                sheets=sheets_once([*(a.get("sheets") or []), *(b.get("sheets") or [])]))


def sheets_once(sheets: Sequence[Any]) -> List[Any]:
    """Each drawing once, as it is spelled first: "S-101.00" and "S-101" are one drawing."""
    seen: Dict[str, Any] = {}
    for s in sheets:
        seen.setdefault(re.sub(r"\.00$", "", str(s)), s)
    return list(seen.values())


def one_line_a_member(items: Sequence[dict]) -> List[dict]:
    """A column or a wall that two checks list has one line: the wall of a core whose doors are listed and whose thickness differs too, the column that
    is drawn bigger and narrows a corridor. The more serious line stays and says what the other one said."""
    out: List[Optional[dict]] = list(items)

    def bodies(i):                                             # its columns and walls on the architect's plan
        c = i.get("crop") or {}
        if i.get("kind") == "structure_vs_architect":
            return str(c.get("page_id")), [m for m in c.get("members") or () if len(m) >= 3] if i.get("element") in ("column", "wall", "shear_wall_core") else []
        m = i.get("member_at") or ()
        return (str(m[0]), [m[1]]) if len(m) == 2 else ("", [])

    def held(m, others):
        x, y = sum(p[0] for p in m) / len(m), sum(p[1] for p in m) / len(m)
        big = lambda v: (max(p[0] for p in v) - min(p[0] for p in v)) * (max(p[1] for p in v) - min(p[1] for p in v))      # noqa: E731
        return any(_inside((x, y), o) and 0.8 <= big(m) / max(big(o), 1e-9) <= 1.25 for o in others)
    order = sorted(range(len(items)), key=lambda n: (_ORDER.get(items[n].get("status"), 0), items[n].get("rank", 1), -len(_floors(items[n])), n))
    walls: Dict[int, List[dict]] = defaultdict(list)           # the walls of a core that are told in its line
    for k, n in enumerate(order):
        for m in order[k + 1:]:
            a, b = out[n], out[m]
            if a is None:
                break
            if b is None or not a.get("title") or not b.get("title") or a.get("track") != b.get("track") or not _within(a, b) or {a.get("kind"), b.get("kind")} - {"structure_vs_architect", "exit_width"} \
                    or a.get("kind") == b.get("kind") and (a.get("element"), b.get("element")) != ("shear_wall_core", "wall"):
                continue
            (p, ma), (q, mb) = bodies(a), bodies(b)
            if p and p == q and ma and mb and all(held(v, ma) for v in mb):
                if a.get("kind") == b.get("kind"):
                    walls[n].append(b)
                out[n], out[m] = _take_in(a, b, "" if a.get("kind") == b.get("kind") else _whole(b)), None
    for n, bs in walls.items():
        if out[n] is not None:
            out[n] = dict(out[n], story=[*(out[n].get("story") or []), f"Also here: {_walls_said(bs)}"])
    return [i for i in out if i is not None]


#: one more fact of this many letters is said in the line itself; more than that is in the details, and the line names it
SAID_WHOLE = 170


def _whole(b: dict) -> str:
    return f"{str(b['title']).rstrip('.')}. {' '.join(_facts(b))}".strip()


def _walls_said(bs: Sequence[dict]) -> str:
    """What else differs in the walls of a core: one short fact as it stands, else which kinds of difference, their sizes being in the details."""
    if len(bs) == 1 and len(_whole(bs[0])) <= SAID_WHOLE:
        return _whole(bs[0])
    kinds: Dict[str, int] = {}
    for b in bs:
        t = str(b["title"]).rstrip(".")
        kinds[t] = kinds.get(t, 0) + 1
    named = [f"{t[:1].lower() + t[1:]}" + (f" ({k} walls)" if k > 1 else "") for t, k in kinds.items()]
    return f"{', '.join(named[:-1]) + ' and ' + named[-1] if len(named) > 1 else named[0]}. The sizes are in the details."


def _facts(b: dict) -> List[str]:
    """What a line says of its place, without whom to ask: the line it is said in asks already. A door the column stands in is a fact and stays."""
    return [s for s in b.get("story") or [] if not re.match(r"(?:The two plans differ: a|A)sk the ", str(s))]


def agree_with_concrete(items: Sequence[dict]) -> List[dict]:
    """"No wall found around this pipe" is not said of a pipe that the same list draws beside or in a column or wall: its line names the concrete. When
    every pipe of the one line is in the other the two are one line; else they point at each other."""
    out: List[Optional[dict]] = list(items)
    for n, a in enumerate(items):
        if not a.get("at_arch"):
            continue
        near = [m for m, b in enumerate(items) if m != n and out[m] is not None and _meets_concrete(a, b)[0]]
        if not near:
            continue
        b = items[near[0]]
        what = "column" if "column" in str(b.get("title")).lower() else "wall" if "wall" in str(b.get("title")).lower() else "member"
        say = lambda t: _NO_WALL.sub(lambda m_: f"{m_.group(1) + ', ' if m_.group(1) else ''}close to a concrete {what}, with no shaft found around {m_.group(2)}", str(t))      # noqa: E731
        words = f"{str(b.get('title')).rstrip('.')}. {(b.get('story') or [''])[0]}".strip()
        out[n] = dict(a, story=[say(t) for t in a.get("story") or []], note=f"{say(a.get('note') or '')} The same pipe and the concrete: {words}".strip(),
                      detail=[*(a.get("detail") or []), {"label": "The same pipe and the concrete", "value": words}])
        whole = next((m for m in near if _meets_concrete(a, items[m])[0] == len(a["at_arch"]) and _within(items[m], a)), None)
        if whole is not None:
            open_ = dict(a, story=out[n]["story"])
            out[whole], out[n] = _take_in(out[whole], open_, f"{str(a.get('title')).rstrip('.')}. {(a.get('story') or [''])[-1]}".strip()), None
            continue
        for m in near:
            c = out[m]
            told = f"{str(a.get('title')).rstrip('.')} ({str(a.get('place')).rstrip('. ')})"
            out[m] = dict(c, detail=[*(c.get("detail") or []), {"label": "The same pipe on the open floor", "value": told}], note=f"{c.get('note') or ''} The same pipe on the open floor: {told}.".strip())
    return [i for i in out if i is not None]


def join_same_place(items: Sequence[dict]) -> List[dict]:
    """Two items that show the same thing on the same drawing, on the same floors, are one: the more serious one stays, and says what the other
    said. Items on other floors, on another sheet or of another set are never joined: nothing shows that they are one place."""
    items = one_line_a_member(agree_with_concrete(join_in_openings(items)))
    left = sorted(range(len(items)), key=lambda n: (_ORDER.get(items[n].get("status"), 0), items[n].get("rank", 1), -len(_floors(items[n])), n))
    kept: List[int] = []
    more: Dict[int, List[dict]] = defaultdict(list)
    for n in left:
        b = items[n]
        page = (b.get("crop") or {}).get("page_id")
        home = None
        if page is not None and b.get("title"):
            home = next((k for k in kept for a in [items[k]] if a.get("title") and a.get("track") == b.get("track") and (a.get("crop") or {}).get("page_id") == page
                         and _floors(b) and _floors(b) <= _floors(a) and (_same_spots(a, b) or _same_member(a, b))), None)
        if home is None:
            kept.append(n)
        else:
            more[home].append(b)
    out = []
    for n in sorted(kept):
        i = items[n]
        if more.get(n):
            i = dict(i, detail=list(i.get("detail") or []), rank=min([i.get("rank", 1)] + [b.get("rank", 1) for b in more[n]]), joined=[b.get("id") for b in more[n]])
            for b in more[n]:
                where = "" if b.get("place") in (None, "", i.get("place")) else f" ({str(b['place']).rstrip('. ')})"
                words = f"{str(b['title']).rstrip('.')}{where}. {' '.join(b.get('story') or [])}".strip()
                i["detail"].append({"label": "Also at this place", "value": words})
                i["note"] = f"{i.get('note') or ''} Also at this place: {words}".strip()
            i["sheets"] = list(dict.fromkeys([*(i.get("sheets") or []), *(s for b in more[n] for s in b.get("sheets") or [])]))
        out.append(i)
    return out


# ---- two places with the same words

#: two lines whose marks have their middles this near (pt on the sheet) are at one spot
ONE_SPOT_PT = 24.0

def _middle(i: dict) -> Optional[Tuple[float, float]]:
    s = _spots(i)
    if s:
        return sum(p[0] for p in s) / len(s), sum(p[1] for p in s) / len(s)
    b = (i.get("crop") or {}).get("box")
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) if b else None


def tell_apart(items: Sequence[dict]) -> List[dict]:
    """Two or more lines with one place line on one drawing get "the left one", "the upper one", "number 2 of 4 from the left": always when they have
    one title too, else when they stand more than ONE_SPOT_PT apart (one name for two far places sends the reader to the wrong one)."""
    same: Dict[Tuple, List[int]] = defaultdict(list)
    for n, i in enumerate(items):
        if i.get("title") and i.get("place") and (i.get("crop") or {}).get("page_id") is not None and _middle(i):
            same[(i.get("track"), i["place"], i["crop"]["page_id"])].append(n)
    out = list(items)
    for ns in same.values():
        if len(ns) < 2:
            continue
        at = {n: _middle(items[n]) for n in ns}
        wide = max(p[0] for p in at.values()) - min(p[0] for p in at.values())
        tall = max(p[1] for p in at.values()) - min(p[1] for p in at.values())
        axis = 0 if wide >= tall else 1
        order = sorted(ns, key=lambda n: (at[n][axis], at[n][1 - axis]))
        spots: List[List[int]] = []
        for n in order:                     # lines of different titles at one spot are one place
            near = next((s for s in spots if math.dist(at[n], at[s[0]]) <= ONE_SPOT_PT and items[n]["title"] not in [items[m]["title"] for m in s]), None)
            near.append(n) if near else spots.append([n])
        if len(spots) < 2:
            continue
        one = "one" if len({items[n]["title"] for n in ns}) == 1 else "place"
        for k, n in ((k, n) for k, s in enumerate(spots) for n in s):
            words = ((f"the left {one}", f"the right {one}") if axis == 0 else (f"the upper {one}", f"the lower {one}"))[k] if len(spots) == 2 else \
                f"number {k + 1} of {len(spots)} {'from the left' if axis == 0 else 'from the top'}"
            place = f"{str(items[n]['place']).rstrip('. ')} ({words} on the drawing)."
            out[n] = dict(items[n], place=place, **({"where": place} if items[n].get("where") == items[n]["place"] else {}))
    return out


# ---- a short list

def _line(sort: str, places: List[dict], floors_words: Callable[[Sequence[str]], str]) -> dict:
    title, know = SORTS[sort]
    first = places[0]
    floors = list(dict.fromkeys(str(f) for p in places for f in (p.get("floors") or [])))
    floors.sort(key=FO.rank)
    ft = floors_words(floors) if floors else ""
    where = (ft[:1].upper() + ft[1:] + ".") if ft else ""
    title = title.format(n=len(places))
    do = _DO_STEEL if sort.startswith("steel_") else _DO
    story = [know, do.get(first.get("status"), do[FLAG])]
    sheets = list(dict.fromkeys(s for p in places for s in p.get("sheets") or []))
    return {"id": "sort-" + "-".join(str(x) for x in (first.get("track") or "one", first.get("status"), sort)), "kind": first.get("kind"), "track": first.get("track"), "level": None,
            "floors": floors, "floors_text": ft, "title": title, "a": title, "place": where, "b": where, "where": where, "story": story, "detail": [], "note": " ".join(story),
            "status": first.get("status"), "rank": min(p.get("rank", 1) for p in places), "crop": first.get("crop"), "sheets": sheets, "tag": None, "per_floor": [],
            "less_certain_floors": [], "label": first.get("label"), "overlap_in": None, "residual_in": None, "counts": {}, "pair_basis": None, "places": places,
            **({"sort": sort} if sort in ("moved", "beside") else {})}


def _one_question(items: Sequence[dict], floors_words: Callable[[Sequence[str]], str]) -> List[dict]:
    """The columns and walls the two plans put in different places are one question to the engineer and one line of any list, long or short: the
    places inside it, the biggest difference first. So are the walls they draw of another thickness or length, and the pipes drawn beside concrete."""
    out, by = [], defaultdict(list)
    for i in items:
        if sort_of(i) in ("moved", "walls", "beside"):
            by[(sort_of(i), i.get("status"))].append(i)
    said = set()
    for i in items:
        k = (sort_of(i), i.get("status"))
        same = by.get(k)
        if not same or len(same) < 2:
            out.append(i)
        elif k not in said:
            said.add(k)
            out.append(_line(k[0], sorted(same, key=lambda p: -float(p.get("off_in") or 0.0)), floors_words))
    return out


def fold(items: Sequence[dict], floors_words: Callable[[Sequence[str]], str], limit: int = LINES_FIRST) -> List[dict]:
    """A list of more than `limit` places, per set of drawings: the places of one sort with one answer (engineer, site, plans differ) become one line
    that holds them. Sorts with FOLD_AT or more first, then those with two if the list is still too long. The order inside a line is the list's."""
    out: List[dict] = []
    for track in dict.fromkeys(i.get("track") for i in items):
        mine = _one_question([i for i in items if i.get("track") == track], floors_words)
        for least in (FOLD_AT, 2):
            if len(mine) <= limit:
                break
            groups: Dict[Tuple, List[dict]] = defaultdict(list)
            for i in mine:
                s = None if i.get("places") or not i.get("title") else sort_of(i)
                if s:
                    groups[(s, i.get("status"))].append(i)
            done = {id(p): (k, v) for k, v in groups.items() if len(v) >= least for p in v}
            new, said = [], set()
            for i in mine:
                if id(i) not in done:
                    new.append(i)
                    continue
                k, v = done[id(i)]
                if k not in said:
                    said.add(k)
                    new.append(_line(k[0], v, floors_words))
            mine = new
        out += mine
    return out


__all__ = ["LINES_FIRST", "FOLD_AT", "SORTS", "every_place", "join_in_openings", "join_same_place", "agree_with_concrete", "one_line_a_member", "tell_apart", "fold", "sort_of"]
