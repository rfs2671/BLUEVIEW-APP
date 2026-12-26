"""WHAT THE PIPE COMPARISON DOES WITH A SHEET THAT AGREES WITH THE PLAN PART BY PART (plan_parts).

A part of a plumbing or sleeve sheet that stands elsewhere on the architect's plan is not compared as if it stood right: its pipes and
holes are held back, and the list says so once for that part, with a picture, as a difference between the two plans. A part with nothing
to compare with stays compared, and that is said beside what is found there and once for the sheet."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lib import plan_parts as P

#: two sheets that draw one part at one place say it in one item: the parts overlap by this much of the smaller, moved alike (in)
SAME_PART, MOVED_ALIKE_IN = 0.5, 6.0
#: the picture's box: what lies round the part (pt), and at least this large
AROUND_PT, LEAST_BOX = 24.0, (300.0, 220.0)
NAMED = 12
KIND = "drawn_elsewhere"


def _pid(ref: Optional[dict], row: dict) -> str:
    return str((ref or {}).get("page_id") or row.get("arch_page_id") or "")


def _number(sheet: Any) -> str:
    return re.sub(r"\.00$", "", str(sheet or "a sheet"))


def _sheet_of(row: dict) -> str:
    ref = row.get("sheet") or row.get("s_sheet") or {}
    return str(row.get("plumbing_sheet") or ref.get("sheet_number") or ref.get("sheet_title") or "a sheet")


def _in(reg: Optional[dict], pts: Iterable[Sequence[float]]) -> Optional[int]:
    """The part drawn elsewhere that any of these points stands in."""
    for x, y in pts:
        got = P.part_at(reg, x, y)
        if got and got[0] == P.ELSEWHERE:
            return got[1]
    return None


def _along(pts: Sequence[Sequence[float]], step: float) -> List[Tuple[float, float]]:
    out = [(float(pts[0][0]), float(pts[0][1]))]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(int(max(abs(x1 - x0), abs(y1 - y0)) / step) + 1, 1)
        out += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(1, n + 1)]
    return out


def _parts(row: dict) -> Optional[dict]:
    reg = row.get("registration") or {}
    return reg.get("parts") if (reg.get("parts") or {}).get("elsewhere") else None


def _spot(fp: Optional[dict]) -> Optional[Tuple[float, float]]:
    if not fp:
        return None
    if fp.get("x") is not None:
        return float(fp["x"]), float(fp["y"])
    pts = fp.get("polygon") or fp.get("points") or ()
    return (sum(q[0] for q in pts) / len(pts), sum(q[1] for q in pts) / len(pts)) if pts else None


def _floors(row: dict) -> Tuple[str, ...]:
    from lib import plan_sheet_kind as K
    level = row.get("level") or row.get("floor")
    got = row.get("floors") or row.get("levels") or ([level] if level and level != "BELOW_SLAB" else [])
    if not got and level != "BELOW_SLAB":           # an ordinary plan's row names no floor: its plan's title does
        got = K.floors_of((row.get("a_sheet") or {}).get("sheet_title")) or ()
    return tuple(re.sub(r"^(FLOOR|LEVEL)_", "", str(f)) for f in got if f)


def hold_apart(plumbing: Iterable[dict], sleeves: Iterable[dict] = (), redraw: Iterable[dict] = ()) -> Tuple[List[dict], List[dict], List[dict], List[dict]]:
    """(the plumbing rows, the sleeve rows, the structure redrawn on sleeve sheets, the plan differences): nothing that stands in a part drawn elsewhere is left in the rows,
    and every such part is one item that names it."""
    found: Dict[Tuple, dict] = {}

    def of(row: dict, k: int, kind: str) -> dict:
        a = _pid(row.get("a_sheet"), row)
        key = (row.get("track"), _sheet_of(row), a, k)
        return found.setdefault(key, {"part": _parts(row)["elsewhere"][k], "sheets": [_sheet_of(row)], "kind": kind, "track": row.get("track"),
                                      "a_sheet": row.get("a_sheet") or {"page_id": a, "sheet_number": row.get("arch_sheet")},
                                      "names": [], "pieces": Counter(), "marks": [], "runs": [], "floors": set()})

    kept: List[List[dict]] = [[], [], []]
    for n, (rows, kind) in enumerate(((plumbing, "plumbing"), (sleeves, "sleeve"), (redraw, "sleeve"))):
        for r in rows:
            parts = _parts(r)
            if not parts:
                kept[n].append(r)
                continue
            reg = r["registration"]
            for k in range(len(parts["elsewhere"])):
                of(r, k, kind)["floors"].update(_floors(r))
            at = _spot(r.get("footprint_arch") or ({"polygon": r["polygon_a"]} if r.get("polygon_a") else None))
            if at:
                k = _in(reg, [at])
                if k is None:
                    kept[n].append(r)
                    continue
                g = of(r, k, kind)
                what = r.get("system") or (r.get("pipe_systems") or [None])[0]
                g["names"].append(" ".join(str(w) for w in ((what, "riser" if kind == "plumbing" else "sleeve", r.get("tag_id") or r.get("printed_text")) if kind == "plumbing"
                                                            else (what, r.get("kind") or r.get("element") or "sleeve", r.get("printed_text"))) if w))
                g["marks"].append([round(at[0], 1), round(at[1], 1), round(float((r.get("footprint_arch") or {}).get("r") or 3.0), 2)])
                continue
            if not r.get("segments") and not r.get("curves"):
                kept[n].append(r)
                continue
            row = dict(r)
            for field, points in (("segments", lambda s: [s[:2], s[2:4]]), ("curves", lambda c: c[0])):
                stay = []
                for piece in r.get(field) or []:
                    pts = points(piece)
                    k = _in(reg, _along(pts, parts["cell"] / 2)) if pts else None
                    if k is None:
                        stay.append(piece)
                        continue
                    g = of(r, k, kind)
                    g["pieces"][str((piece[4] if field == "segments" and len(piece) > 4 else piece[1] if field == "curves" and len(piece) > 1 else None) or "pipe")] += 1
                    g["runs"].append([[round(float(q[0]), 1), round(float(q[1]), 1)] for q in pts])
                if r.get(field) is not None:
                    row[field] = stay
            kept[n].append(row)
    return kept[0], kept[1], kept[2], _items(list(found.values()))


def _alike(g: dict, h: dict) -> bool:
    if (g["track"], g["kind"], g["part"]["way"], str(g["a_sheet"].get("page_id"))) != (h["track"], h["kind"], h["part"]["way"], str(h["a_sheet"].get("page_id"))):
        return False
    a, b = g["part"]["box"], h["part"]["box"]
    area = lambda q: max(q[2] - q[0], 0.0) * max(q[3] - q[1], 0.0)
    both = area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
    return both >= SAME_PART * min(area(a), area(b)) and all(abs(u - v) <= MOVED_ALIKE_IN for u, v in zip(g["part"]["by_in"], h["part"]["by_in"]))


def _listed(names: Sequence[str]) -> str:
    n = Counter(names)
    words = [w + (f" ({c})" if c > 1 else "") for w, c in n.items()]
    return ", ".join(words[:NAMED]) + (f" and {len(words) - NAMED} more" if len(words) > NAMED else "")


def _items(found: List[dict]) -> List[dict]:
    from lib.plan_clash import _flag_id, floors_words
    groups: List[dict] = []
    for g in found:
        home = next((h for h in groups if _alike(g, h)), None)
        if home is None:
            groups.append(dict(g))
            continue
        home["sheets"] = home["sheets"] + [s for s in g["sheets"] if s not in home["sheets"]]
        for k in ("names", "marks", "runs"):
            home[k] = home[k] + g[k]
        home["pieces"], home["floors"] = home["pieces"] + g["pieces"], home["floors"] | g["floors"]
    out = []
    for g in groups:
        part, arch = g["part"], g["a_sheet"]
        a_no, nos = _number(arch.get("sheet_number")), [_number(s) for s in g["sheets"]]
        kind = "plumbing" if g["kind"] == "plumbing" else "sleeve"
        plan = f"The {kind} plan{'s' if len(nos) > 1 else ''} {' and '.join(nos)} draw{'' if len(nos) > 1 else 's'} this part"
        story = [f"{plan} {P.way_words(part)}.", "It may be drawn on an older plan. Ask which is right."]
        floors = sorted(g["floors"], key=lambda f: (not f.isdigit(), int(f) if f.isdigit() else 0, f))
        ft = floors_words([f.lower() if not f.isdigit() else f for f in floors]) if floors else ""
        pipes = ", ".join(f"{n} {'pipe' if w == 'pipe' else w + ' pipe'} piece{'s' if n > 1 else ''}" for w, n in g["pieces"].most_common())
        held = "; ".join(w for w in (_listed(g["names"]), pipes) if w)
        b = part["box"]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        w, h = (max(b[i + 2] - b[i] + 2 * AROUND_PT, LEAST_BOX[i]) / 2 for i in (0, 1))
        detail = [{"label": "Not compared here", "value": f"{held}: held back, because they would be compared at a place where the sheet does not have them."
                   if held else "no pipe or hole was read on the sheet in this part."},
                  {"label": "Seen on", "value": f"{a_no}, by {part['lines_in'] / 12:.0f} ft of walls that stand on the architect's only so."}]
        title = f"{'Pipes' if kind == 'plumbing' else 'Holes'} drawn over a part of the plan that stands elsewhere"
        place = f"Marked on {a_no}" + (f", {ft}" if ft else "") + "."
        out.append({"id": f"partdiff-{_flag_id(g['track'], arch.get('page_id'), *g['sheets'], part['way'], *(round(v / 12) for v in b))}",
                    "level": None, "track": g["track"], "a": title, "b": place, "where": place, "status": "plan_difference", "kind": KIND,
                    "note": " ".join(story + [d["value"] for d in detail]), "title": title, "place": place, "story": story, "detail": detail,
                    "per_floor": [], "less_certain_floors": [], "floors": floors, "floors_text": ft,
                    "crop": {"page_id": str(arch.get("page_id")), "sheet": a_no, "box": [round(cx - w, 1), round(cy - h, 1), round(cx + w, 1), round(cy + h, 1)],
                             "members": [[[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]]], "tint": [], "hits": [], "marks": g["marks"][:80], "runs": g["runs"][:200]},
                    "sheets": [*g["sheets"], arch.get("sheet_number")], "label": None, "overlap_in": None, "residual_in": None,
                    "counts": {"held_back": len(g["names"]) + sum(g["pieces"].values())}, "pair_basis": "the sheet's walls against the architect's, part by part"})
    return out


WALLS_KIND = "wall_drawn_elsewhere"


def told_openings(views: Iterable[dict]) -> List[dict]:
    """The openings that the structure-against-architect items were made from (`openings_at` of plan_clash_concrete.plan_difference_views,
    taken off them here: it is for the lines below and not for the list), as [{"page_id", "at", "to", "kind", "told"}]."""
    return [o for v in views for o in v.pop("openings_at", None) or ()]


def with_openings(structure: Iterable[dict], openings: Dict[str, List[dict]]) -> List[dict]:
    """The structure's rows with each wall that stands in no wall of the plan told by the doors, openings and windows the architect draws in
    it (plan_parts.with_openings): on the line-up, in its remarks, and on the wall itself, so that no line says a wall is missing where he has it."""
    made: Dict[int, dict] = {}
    out = []
    for r in structure:
        reg, here = r.get("registration") or {}, openings.get(_pid(r.get("a_sheet"), r)) or ()
        if not here or not reg.get("walls_apart"):
            out.append(r)
            continue
        if id(reg) not in made:
            walls = [P.with_openings(g, here) for g in reg["walls_apart"]]
            words = {f"the structure has {a['name']} {P.wall_words(a)}": f"the structure has {b['name']} {P.wall_words(b)}" for a, b in zip(reg["walls_apart"], walls)}
            made[id(reg)] = dict(reg, walls_apart=walls, remarks=[words.get(x, x) for x in reg.get("remarks") or ()])
        r = dict(r, registration=made[id(reg)])
        mine = (r.get("attrs") or {}).get("drawn_elsewhere")
        if mine and r.get("polygon_a"):
            at = {tuple(round(float(v), 1) for q in g["drawn"] for v in q): g for g in made[id(reg)]["walls_apart"]}
            now = at.get(tuple(round(float(v), 1) for q in r["polygon_a"] for v in q))
            if now:
                r["attrs"] = dict(r["attrs"], drawn_elsewhere=dict(mine, **{k: now[k] for k in ("bare_in", "whole", "bare_at", "openings") if k in now}))
        out.append(r)
    return out


def walls_apart(structure: Iterable[dict]) -> List[dict]:
    """One item for each framing sheet and plan whose core or shear walls stand elsewhere on the plan, wall by wall, each with its distance."""
    from lib.plan_clash import _flag_id, floors_words
    found: Dict[Tuple, dict] = {}
    for r in structure:
        reg = r.get("registration") or {}
        # a wall with the architect's openings in it is there; where the line on doors drawn through solid walls names it, that says it all
        walls = [w for w in reg.get("walls_apart") or () if not w.get("told")]
        if not walls or not reg.get("usable"):
            continue
        g = found.setdefault((r.get("track"), str((r.get("s_sheet") or {}).get("page_id") or _sheet_of(r)), _pid(r.get("a_sheet"), r)),
                             {"walls": walls, "s": _sheet_of(r), "a": r.get("a_sheet") or {}, "track": r.get("track"), "floors": set()})
        g["floors"].update(_floors(r))
    out = []
    for g in found.values():
        a_no, s_no, walls = _number(g["a"].get("sheet_number")), _number(g["s"]), g["walls"]
        floors = sorted(g["floors"], key=lambda f: (not f.isdigit(), int(f) if f.isdigit() else 0, f))
        ft = floors_words([f if f.isdigit() else f.lower() for f in floors]) if floors else ""
        one = len(walls) == 1
        # a wall that stands in no wall of the plan has no other place there that is known to be its own: nothing says how far off it is
        away, bare, cut = [w for w in walls if w.get("by_in") is not None], [w for w in walls if w.get("by_in") is None and not w.get("openings")], [w for w in walls if w.get("openings")]
        count = lambda ws: "a wall" if len(ws) == 1 else f"{len(ws)} walls"                                             # noqa: E731
        story = ([f"The framing plan {s_no} draws {count(away)} of the core or the frame away from where the architect has {'it' if len(away) == 1 else 'them'}."]
                 if away else []) + ([f"The framing plan {s_no} {'also ' if away else ''}draws {count(bare)} of the core or the frame, whole or in part, where the "
                                      f"architect's plan has no wall."] if bare else []) + ([f"The framing plan {s_no} {'also ' if away or bare else ''}draws {count(cut)} of the core or the frame solid "
                                                                              f"where the architect draws openings in {'it' if len(cut) == 1 else 'them'}."] if cut else []) + [
                      "One of the two may be drawn on an older plan. Ask which is right." if away or bare else "Ask which is right."]
        detail = [{"label": f"Wall {k + 1}" if not one else "The wall", "value": f"{w['name'][:1].upper() + w['name'][1:]}: {P.wall_words(w)}."} for k, w in enumerate(walls)]
        if away or bare:
            detail.append({"label": "Compared all the same", "value": f"pipes are held against {'this wall' if one else 'these walls'} where {s_no} has "
                           f"{'it' if one else 'them'}. If the architect is right, that comparison is of the wrong place."})
        pts = [q for w in walls for k in ("drawn", "plan") for q in w[k]]
        (x0, y0), (x1, y1) = ([f(q[i] for q in pts) for i in (0, 1)] for f in (min, max))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w2, h2 = max(x1 - x0 + 2 * AROUND_PT, LEAST_BOX[0]) / 2, max(y1 - y0 + 2 * AROUND_PT, LEAST_BOX[1]) / 2
        where = "does not have there" if bare else "has elsewhere" if away else "draws openings in"
        title = f"A wall of the structure that the architect {where}" if one else f"Walls of the structure that the architect {where}"
        place = f"Marked on {a_no}" + (f", {ft}" if ft else "") + "."
        out.append({"id": f"partdiff-{_flag_id(g['track'], g['a'].get('page_id'), g['s'], WALLS_KIND, *(round(v / 12) for v in (x0, y0, x1, y1)))}",
                    "level": None, "track": g["track"], "a": title, "b": place, "where": place, "status": "plan_difference", "kind": WALLS_KIND,
                    "note": " ".join(story + [d["value"] for d in detail]), "title": title, "place": place, "story": story, "detail": detail,
                    "per_floor": [], "less_certain_floors": [], "floors": floors, "floors_text": ft,
                    "crop": {"page_id": str(g["a"].get("page_id")), "sheet": a_no, "box": [round(cx - w2, 1), round(cy - h2, 1), round(cx + w2, 1), round(cy + h2, 1)],
                             "members": [w["drawn"] for w in walls], "tint": [w["plan"] for w in walls if w["plan"]], "hits": [], "marks": [], "runs": []},
                    "sheets": [g["s"], g["a"].get("sheet_number")], "label": None, "overlap_in": None, "residual_in": None,
                    "counts": {"walls": len(walls)}, "pair_basis": "the structure's walls against the architect's, wall by wall"})
    return out


def _regs(rows: Iterable[dict]) -> Dict[Tuple, dict]:
    out: Dict[Tuple, dict] = {}
    for r in rows:
        if (r.get("registration") or {}).get("parts"):
            out.setdefault((r.get("track"), _sheet_of(r), _pid(r.get("a_sheet"), r)), r["registration"])
    return out


def _points(item: dict) -> Iterable[Tuple[str, float, float]]:
    """(sheet, x, y) of the pipes and holes an item is of."""
    mine = str((item.get("plumbing") or {}).get("sheet_number") or "")
    for e in [*(item.get("pieces") or ()), *(item.get("stacks") or ()), *(item.get("entries") or ())]:
        sheet = str(e.get("plumbing_sheet") or e.get("sheet") or mine)
        for x, y in e.get("points") or ([(e["x"], e["y"])] if e.get("x") is not None else [e["at"]] if e.get("at") else ()):
            yield sheet, float(x), float(y)


def say_beside(items: Iterable[dict], rows: Iterable[dict], structure: Iterable[dict] = ()) -> None:
    """Beside every flag what is not known of the part its pipes stand in, and that the wall it is about stands elsewhere on the
    architect's plan: `part_says`, one sentence for each sheet."""
    regs = _regs(rows)
    at = lambda poly: tuple(round(float(v), 1) for q in poly for v in q)                                                # noqa: E731
    apart = {(_pid(r.get("a_sheet"), r), at(r["polygon_a"])): (_sheet_of(r), r["attrs"]["drawn_elsewhere"])
             for r in structure if r.get("polygon_a") and (r.get("attrs") or {}).get("drawn_elsewhere")}
    for it in items:
        a, got = _pid(it.get("a_sheet"), it), defaultdict(Counter)
        for sheet, x, y in _points(it):
            why = P.beside(regs.get((it.get("track"), sheet, a)), x, y, _number(sheet))
            if why:
                got[sheet][why] += 1
        poly = (it.get("frame") or {}).get("polygon_a")
        wall = apart.get((a, at(poly))) if poly and apart else None
        if wall:
            got["the structure"][f"{_number(wall[0])} draws this wall {P.wall_words(wall[1])}: {'ask which is right' if wall[1].get('openings') else 'one of the two drawings has it in the wrong place'}"] += 1
        if got:
            it["part_says"] = [c.most_common(1)[0][0] for c in got.values()]


def not_held(rows: Iterable[dict]) -> List[dict]:
    """One line for each set of drawings: on which sheets, and how many of the pipes and holes of each, stand where that part of the sheet
    cannot be checked by itself."""
    n: Dict[Tuple, Counter] = defaultdict(Counter)
    least: Dict[Tuple, List[Optional[int]]] = defaultdict(list)
    for r in rows:
        reg = r.get("registration") or {}
        if not reg.get("parts"):
            continue
        key = (r.get("track"), _sheet_of(r), str((r.get("a_sheet") or {}).get("sheet_number") or r.get("arch_sheet")))
        at = _spot(r.get("footprint_arch"))
        spots = [at] if at else [((s[0] + s[2]) / 2, (s[1] + s[3]) / 2) for s in r.get("segments") or ()]
        for x, y in spots:
            state, size = P.part_at(reg, x, y)
            n[key]["all"] += 1
            n[key][state] += 1
            if state == P.NOT_TOLD:
                least[key].append(size)
    by: Dict[Any, List[Tuple[str, str, Counter]]] = defaultdict(list)
    for (track, sheet, arch), c in sorted(n.items(), key=lambda kv: tuple(map(str, kv[0]))):
        if c[P.NOT_THE_PLANS] or c[P.NOTHING_THERE]:          # (NOT_TOLD has a line of its own)
            by[track].append((sheet, arch, c))
    out = [{"what": "parts of a sheet with nothing to compare with", "track": track, "sheets": list(dict.fromkeys(s for sheet, arch, _c in got for s in (sheet, arch))),
             "why": "In parts of these sheets nothing shows whether pipes and holes are drawn in the right place: the sheet draws too little there "
                    "that the plan has too, or lines with none of the architect's walls under them. They are compared where the sheet as a whole puts them: " + "; ".join(f"{_number(sheet)} on {_number(arch)}, {c[P.NOTHING_THERE] + c[P.NOT_THE_PLANS]} of {c['all']}"
                                                               for sheet, arch, c in got)}
            for track, got in by.items()]
    told: Dict[Any, List[Tuple]] = defaultdict(list)
    for key in sorted(least, key=lambda k: tuple(map(str, k))):
        told[key[0]].append(key)
    for track, keys in told.items():
        sizes = {k: None if None in least[k] else max(least[k]) for k in keys}
        out.append({"what": "parts of a sheet whose place the drawing does not tell", "track": track,
                    "sheets": list(dict.fromkeys(s for _t, sheet, arch in keys for s in (sheet, arch))),
                    "why": "Some pipes and holes stand in a part of their sheet that would lie on the plan as well if it were moved. " + " ".join(
                        f"{P.move_words(size)[:1].upper() + P.move_words(size)[1:]}: "
                        + "; ".join(f"{_number(k[1])} on {_number(k[2])}, {n[k][P.NOT_TOLD]} of {n[k]['all']}" for k in keys if sizes[k] == size) + "."
                        for size in dict.fromkeys(sizes[k] for k in keys))})
    return out


def structure_not_held(rows: Iterable[dict]) -> List[dict]:
    """One line for each set of drawings: on which framing sheets, and how many of the columns and walls of each, the architect's plan does not
    confirm by themselves, and how far off a wall is not listed."""
    told: Dict[Any, Dict[Tuple[str, str], dict]] = defaultdict(dict)
    for r in rows:
        reg = r.get("registration") or {}
        if reg.get("structure_told") and reg.get("usable"):
            told[r.get("track")].setdefault((_number(_sheet_of(r)), _number((r.get("a_sheet") or {}).get("sheet_number"))), reg["structure_told"])
    out = []
    for track, got in sorted(told.items(), key=lambda kv: str(kv[0])):
        said = []
        for key, of, words in (
                ("columns", "columns_of", "Columns that stand in no column of the architect's"),
                ("walls_untold", "walls_of", "Walls where the architect's plan has only loose lines"),
                ("walls_ends", "walls_of", "Walls in the architect's whose two ends it does not show (a slide of 6 in or more might not be seen)")):
            who = [f"{s} on {a}, {t[key]} of {t[of]}" for (s, a), t in sorted(got.items()) if t.get(key)]
            said += [f"{words}: {'; '.join(who)}."] if who else []
        out_of = [f"{s} on {a}, {w}" for (s, a), t in sorted(got.items()) for w in t.get("walls_out") or ()]
        said += [f"Walls that stand out of the face of the architect's wall: {'; '.join(out_of[:NAMED])}{f' and {len(out_of) - NAMED} more' if len(out_of) > NAMED else ''}."] if out_of else []
        if any(t.get("walls_of") for t in got.values()):
            said.append("A wall that lies inside the architect's wall, or up to about 3 in out of its face, is taken for the same wall and not listed.")
        if said:
            out.append({"what": "columns and walls of the structure that could not be checked one by one", "track": track,
                        "sheets": list(dict.fromkeys(s for pair in sorted(got) for s in pair)),
                        "why": "Pipes are compared with them where the framing sheet has them. " + " ".join(said)})
    return out


__all__ = ["hold_apart", "walls_apart", "told_openings", "with_openings", "say_beside", "not_held", "structure_not_held", "KIND"]
