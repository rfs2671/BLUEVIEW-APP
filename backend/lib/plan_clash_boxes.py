"""PIPES DRAWN INSIDE AN OPENING THAT IS FOR SOMETHING ELSE: a duct or cable opening of the sleeve drawing, and a stair or elevator opening of the
structural plan.

THE RULE. A pipe is IN an opening when the middle of its circle is inside the outline (the drawn circle is a symbol, so its rim says
nothing). Every pipe of the gated plumbing plans is put against every such opening of its floor.
  * a duct or cable opening: the duct fills it, so a pipe cannot share it. For the engineer when the two drawings are proven to line up on a
    floor and the middle stands further inside than the line-up error; otherwise to check on site
    An opening of the sleeve drawing that the architect names a shaft or a chase may be meant for both: always to check on site
    An opening whose colour or line the legend does not explain may be for anything: to check on site, unless the architect names it a shaft
  * an opening of the structural plan: a pipe shaft is where pipes belong, so an opening the architect names or draws as a shaft, a chase or a
    closet is never listed. One he names stairs or an elevator, inside it or right beside it, or draws treads in, is. One that says nothing is
    listed to check on site when it is as big as a stair or an elevator (BIG_IN both ways); a smaller one with pipes in it is named as not
    decided, with its size and the pipes, and never counted as compared
One place over all its floors; the picture is of a floor that shows it."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_clash_more as M

KIND = "pipes_in_openings"
#: an opening without a name is as big as a stair or an elevator when both its sides are at least this (in)
BIG_IN = 54.0
#: a name this close outside an opening is its own (in)
BESIDE_IN = 24.0
#: the same opening on another floor stands within this of its place here (in)
SAME_PLACE_IN = 27.0
#: a room name printed this near an opening names the place (ft)
NEAR_FT = 16.0

_LIFT = re.compile(r"\bELEV|\bHOISTWAY\b|\bLIFT\b")
_STAIR = re.compile(r"\bSTAIR")
_PIPES_OK = re.compile(r"\bSHAFT|\bCHASE\b|\bMECH|\bPLUMB|\bCLOSET\b|\bRISER")
#: kinds of pipe that may stand in a stair: they serve it, or the building's fire protection runs there
MAY_STAND = frozenset({"standpipe", "fire standpipe", "sprinkler", "fire", "fire protection"})
#: the use of an opening of the sleeve drawing whose kind the legend does not tell
UNREAD = "unread"
_FOR = {"duct openings": "duct", "elec. lines": "electrical", "ref. lines": "refrigerant pipe"}


def _title(text: str) -> str:
    from lib.plan_clash_concrete import _said_once, pretty_room
    return _said_once(pretty_room(text))


def _near_rooms(labels: Sequence[dict], x: float, y: float, ppi: float) -> str:
    from lib.plan_clash_concrete import _list_words
    near = sorted((((l["x"] - x) ** 2 + (l["y"] - y) ** 2) ** 0.5 / ppi / 12, l["text"]) for l in labels if not str(l["text"]).startswith(("APT", "UNIT")))
    return _list_words(list(dict.fromkeys(_title(t) for d, t in near if d <= NEAR_FT))[:3])


def structural_use(name: Sequence[str], w_in: float, h_in: float) -> Tuple[Optional[str], bool]:
    """(what the opening is for, whether the plan says so) of a structural floor opening from the names printed in it; (None, _) for one where pipes may stand."""
    t = " ".join(str(x).upper() for x in name)
    if _LIFT.search(t) and not re.search(r"\bELEV\w*\W*(?:MACHINE|MECH)", t):
        return "elevator", True
    if _STAIR.search(t) and not _PIPES_OK.search(t):
        return "stair", True
    if t and _PIPES_OK.search(t):
        return None, True
    return ("stair or elevator", False) if min(w_in, h_in) >= BIG_IN else (None, False)


class _Plans:
    """The lines of the architect's plans, each opened once and only when an opening without a name has pipes in it."""

    def __init__(self, ctx: M.Ctx):
        self.ctx, self.kept = ctx, {}

    def drawn_as(self, a_pid: str, poly: Sequence[Sequence[float]], pts: Sequence[Tuple[float, float]], ppi: float) -> Optional[str]:
        """"stair": treads are drawn in the opening; "shaft": walls close it, or a cross marks it, round every pipe in it. None: neither shows."""
        from lib import plan_clash_rooms as R
        if a_pid not in self.kept:
            S = None
            row = next((p for p in self.ctx.pages if str(p.get("page_id")) == a_pid), None)
            pg = self.ctx.open_page(row) if row is not None and self.ctx.open_page is not None else None
            if pg is not None:
                try:
                    S = R.segments(d for d in pg.drawings if d.get("colour") != (255, 255, 255))
                finally:
                    pg.close()
            self.kept[a_pid] = S
        S = self.kept[a_pid]
        if S is None or not len(S):
            return None
        xs, ys = [q[0] for q in poly], [q[1] for q in poly]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        for u in (0.5, 0.25, 0.75):
            x, y = (min(xs) + w / 2, min(ys) + u * h) if h >= w else (min(xs) + u * w, min(ys) + h / 2)
            got = R.floor_lines(S, x, y, ppi, R.TREADS)
            if got and not got["both_ways"] and R.TREAD_IN[0] <= got["pitch_in"] <= R.TREAD_IN[1]:
                return "stair"
        if w * h / (144.0 * ppi * ppi) <= 2.0 * R.SMALL_SF and all(R.shaft_at(S, x, y, ppi)[0] for x, y in pts):
            return "shaft"
        return None


def _found(ctx: M.Ctx) -> Tuple[List[dict], Dict[Any, dict]]:
    """([one row per opening with pipes in it, on one floor], {track: what was looked at}). A row with "undecided" is an opening nobody could tell
    the use of."""
    plans = _Plans(ctx)
    from lib import plan_clash as C
    from lib import plan_clash_concrete as X
    from lib.plan_clash_match import kind_unread
    out: List[dict] = []
    seen: Dict[Any, dict] = {}
    pipes: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in ctx.gated.get("plumbing") or []:
        if r.get("record_type") == "stack" and r.get("footprint_arch") and r.get("level") != C.BELOW_SLAB_LEVEL:
            pipes[X._a_key(r)].append(r)
    # the vents, drains and pipes read without a round tag, on the plans proven to be of that floor
    lined = {(r.get("track"), str(r.get("plumbing_page_id")), str(r.get("arch_page_id"))) for r in ctx.gated.get("plumbing") or () if r.get("record_type") in ("stack", "pipe_segments")}
    for r in ctx.plumbing:
        if r.get("record_type") == "pipe_symbols" and (r.get("track"), str(r.get("plumbing_page_id")), str(r.get("arch_page_id"))) in lined and not r.get("placement_refused") \
                and r.get("level") != C.BELOW_SLAB_LEVEL:
            have = [(q["footprint_arch"]["x"], q["footprint_arch"]["y"]) for q in pipes[X._a_key(r)]]
            for s in r.get("symbols") or []:
                at = s.get("at_arch")
                if at and s.get("through") is not False and not any(math.dist(at, h) <= 3.0 for h in have):
                    pipes[X._a_key(r)].append({"record_type": "stack", "track": r.get("track"), "a_sheet": r.get("a_sheet"), "registration": r.get("registration"), "tag_id": None,
                                               "plumbing_page_id": r.get("plumbing_page_id"), "plumbing_sheet": r.get("plumbing_sheet"), "system": s.get("system"), "pipe_systems": [], "group_systems": [],
                                               "footprint_arch": {"type": "circle", "x": at[0], "y": at[1], "r": float(s.get("r") or 2.25)}})
    boxes: Dict[Tuple, List[dict]] = defaultdict(list)
    for r in ctx.gated.get("sleeves") or []:
        poly = (r.get("footprint_arch") or {}).get("polygon")
        if r.get("kind") != "round" and poly and (str(r.get("system")) in _FOR or kind_unread(r.get("system"))):
            boxes[X._a_key(r)].append({"poly": poly, "floors": [str(r.get("floor"))], "use": _FOR.get(str(r.get("system")), UNREAD), "sleeve": True, "size": r.get("printed_size_in"),
                                       "reg": r.get("registration"), "sheet": (r.get("sheet") or {}).get("sheet_title") or (r.get("sheet") or {}).get("sheet_number"),
                                       "page": str((r.get("sheet") or {}).get("page_id")), "said": True})
    for r in ctx.gated.get("structure") or []:
        if r.get("element") == "slab_opening" and r.get("polygon_a") and (r.get("attrs") or {}).get("material") in (None, "concrete"):
            boxes[X._a_key(r)].append({"poly": r["polygon_a"], "floors": None, "level": r.get("level"), "sleeve": False, "reg": r.get("registration"),
                                       "sheet": (r.get("s_sheet") or {}).get("sheet_number"), "page": str((r.get("s_sheet") or {}).get("page_id"))})
    for key in pipes:
        track, a_pid = key
        ppi = ctx.scales.get(str(a_pid))
        a_ref = next((r.get("a_sheet") for r in pipes[key] if r.get("a_sheet")), {}) or {}
        floors = X.floors_of(a_ref.get("sheet_title"))
        if not ppi or not floors or not boxes.get(key):
            continue
        labels = (ctx.facts.get("labels") or {}).get(str(a_pid)) or []
        rz = X._risers(pipes[key], ppi)
        s = seen.setdefault(track, {"sleeve": set(), "structure": set(), "pages": set()})
        for b in boxes[key]:
            fl = b["floors"] or [f for f in floors if b.get("level") is None or X.level_name(f) == str(b["level"])]
            s["pages"] |= {b["page"], str(a_pid)} | {str((r["row"] or {}).get("plumbing_page_id")) for r in rz}
            xs, ys = [q[0] for q in b["poly"]], [q[1] for q in b["poly"]]
            w, h = (max(xs) - min(xs)) / ppi, (max(ys) - min(ys)) / ppi
            if b["sleeve"]:
                names = [str(l["text"]) for l in labels if C.point_in_poly((l["x"], l["y"]), b["poly"])]
                b["called"] = next((" ".join(t.split()) for t in names if _PIPES_OK.search(t.upper())), None)
            hit = []
            for r in rz:
                p = (r["footprint_arch"]["x"], r["footprint_arch"]["y"])
                if C.point_in_poly(p, b["poly"]):
                    res = X._scaled_residual(r.get("registration"), C._margin_view(b["reg"]) if b.get("reg") else None, ppi)
                    deep = C.boundary_dist(p, b["poly"]) / ppi
                    hit.append({"r": r, "deep": deep, "sure": res is not None and deep > res["residual_in"], "err": None if res is None else res["residual_in"]})
            undecided = False
            if not b["sleeve"]:
                inside = [str(l["text"]) for l in labels if C.point_in_poly((l["x"], l["y"]), b["poly"])]
                b["use"], b["said"] = structural_use(inside, w, h)
                if not b["said"]:                                  # nothing printed in it: a name right beside it, then what is drawn in it
                    by = sorted((C.boundary_dist((l["x"], l["y"]), b["poly"]) / ppi, str(l["text"])) for l in labels)
                    near = [t for d, t in by if d <= BESIDE_IN and (_LIFT.search(t.upper()) or _STAIR.search(t.upper()))]
                    if near:
                        b["use"], b["said"] = structural_use(near[:1], w, h)
                        b["beside"] = near[0]
                if not b["said"] and hit:
                    drawn = plans.drawn_as(str(a_pid), b["poly"], [(q["r"]["footprint_arch"]["x"], q["r"]["footprint_arch"]["y"]) for q in hit], ppi)
                    if drawn == "stair":
                        b["use"], b["said"], b["treads"] = "stair", True, True
                    elif drawn == "shaft":
                        s["structure"].update(fl)
                        continue
                    undecided = b["use"] is None
                if b["use"] == "stair" and b["said"]:              # a pipe that may stand there is no place of the list
                    hit = [q for q in hit if not (q["r"].get("systems") and set(map(str, q["r"]["systems"])) <= MAY_STAND)]
                if b["use"] is None and not undecided:
                    if b["said"]:
                        s["structure"].update(fl)
                    continue
            elif b["use"] == UNREAD and b.get("called"):
                s["sleeve"].update(fl)
                continue                                           # the architect names it a shaft: pipes belong there
            if not undecided:
                s["sleeve" if b["sleeve"] else "structure"].update(fl)
            if hit:
                out.append({"undecided": undecided, "track": track, "floors": fl, "box": b, "hit": hit, "ppi": ppi, "a": a_ref, "a_pid": str(a_pid), "labels": labels, "w": w, "h": h,
                            "c": ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)})
    return out, seen


def _kind_known(r: dict) -> bool:
    """Whether the plumbing plan says what the pipe carries. A tag with letters nobody declares ("SP-1") may be a standpipe: that is not known."""
    from lib.plan_clash_match import KIND_WORDS
    ks = [str(s) for s in r.get("systems") or []]
    return bool(ks) and all(k in KIND_WORDS for k in ks)


def _item(cl: List[dict], ctx: M.Ctx) -> dict:
    from lib.plan_clash_concrete import _floor_rank, _list_words
    from lib.plan_clash_match import kind_word
    from lib.plan_clash import floors_words
    f0, b = cl[0], cl[0]["box"]
    floors = sorted({f for r in cl for f in r["floors"]}, key=_floor_rank)
    called = next((r["box"]["called"] for r in cl if r["box"].get("called")), None)
    sure = [] if called or f0["box"]["use"] == UNREAD else [r for r in cl if b.get("said") and any(h["sure"] and (b["sleeve"] or _kind_known(h["r"])) for h in r["hit"]) and any(M.lined_up(ctx, r["track"], f) for f in r["floors"])]
    pic = (sure or cl)[0]
    ns = [len(r["hit"]) for r in cl]
    n = f"{min(ns)}" if min(ns) == max(ns) else f"{min(ns)} to {max(ns)}"
    one = max(ns) == 1
    tags = sorted({str(h["r"]["tag_id"]) for r in cl for h in r["hit"] if h["r"].get("tag_id")})
    kinds = sorted({kind_word(s) for r in cl for h in r["hit"] for s in (h["r"].get("systems") or [])})
    use = b["use"]
    if b["sleeve"]:
        sizes = list(dict.fromkeys(f"{r['box']['size'][0]:g} x {r['box']['size'][1]:g} in" if isinstance(r["box"]["size"], (list, tuple)) and len(r["box"]["size"]) == 2
                                   else f"{r['w']:.0f} x {r['h']:.0f} in" for r in cl))
        name = f"{use} opening" if use != UNREAD else "opening whose purpose could not be read"
        what = f"The plumbing plan draws {'a pipe' if one else f'{n} pipes'} inside " + (f"the {' and '.join(sizes)} {name} of the sleeve drawing" if use != UNREAD else
                                                                                         f"a {' and '.join(sizes)} opening of the sleeve drawing whose purpose could not be read")
        why = f"The architect calls that place \"{called.lower()}\", so the opening may be meant for the pipe{'' if one else 's'} too." if called else f"It may be meant for {'this pipe' if one else 'these pipes'} or for something else." if use == UNREAD else "The duct needs that opening, so the pipe has no place there." if use == "duct" else "That opening is for something else, so the pipe has no place there."
    else:
        name = f"{use} opening" if b["said"] else "floor opening of the size of a stair or an elevator"
        what = f"The plumbing plan draws {'a pipe' if one else f'{n} pipes'} inside the {f0['w'] / 12:.0f} x {f0['h'] / 12:.0f} ft {name} of the structural plan"
        known = sorted({kind_word(s) for r in cl for h in r["hit"] if _kind_known(h["r"]) for s in h["r"]["systems"]})
        lost = [h for r in cl for h in r["hit"] if not _kind_known(h["r"])]
        which = "It could not be read which pipe it is" if one else "It could not be read which pipes they are" if not known else "It could not be read which pipe each one is"
        why = "Pipes belong in a shaft or a wall." if not b["said"] else " ".join(
            ([f"{_list_words(known).capitalize()} pipes have no place in {'an elevator shaft' if use == 'elevator' else 'a stair'}."] if known else [])
            + ([which + (": a pipe that serves the stair may stand there, any other may not." if use == "stair" else ".")] if lost else []))
    ask = "Flag for engineer review before the pour: ask which drawing is right." if sure else "Check on site which drawing is right before the pour."
    if not sure and not b["sleeve"] and b["said"] and lost and not known:
        ask = f"Check on site which pipe{'' if one else 's'} {'it is' if one else 'they are'} before the pour."
    if called:
        ask = f"Check on site that the pipe{'' if one else 's'} and the {use if use != 'refrigerant pipe' else 'refrigerant pipes'} fit in it together before the pour."
    article = "an" if name[0] in "aeiou" else "a"
    rooms = _near_rooms(pic["labels"], *pic["c"], pic["ppi"])
    deep = [h["deep"] for r in cl for h in r["hit"]]
    err = [h["err"] for r in cl for h in r["hit"] if h["err"] is not None]
    x, y = pic["c"]
    fp = [[h["r"]["footprint_arch"]["x"], h["r"]["footprint_arch"]["y"], float(h["r"]["footprint_arch"].get("r") or 2.25)] for h in pic["hit"]]
    # the rest of the pipes of the same tags are ringed too: the reader sees which of the group stand inside
    detail = [("How far inside", f"the middle of the pipe stands {min(deep):.0f} to {max(deep):.0f} in inside the opening" if max(deep) - min(deep) >= 1 else
               f"the middle of the pipe stands about {max(deep):.0f} in inside the opening")]
    if err:
        detail.append(("Line-up error", f"up to {max(err):.1f} in between the two drawings"))
    if kinds:
        detail.append(("Kinds at this tag", _list_words(kinds) + (": the tag does not say which circle is which" if len(kinds) > 1 else "")))
    if len(cl) > 1 and pic is not cl[0]:
        detail.append(("Picture", f"the picture shows {floors_words(pic['floors'][:1])}"))
    if not sure:
        detail.append(("Why only on site", f"the architect's plan names the opening \"{called.lower()}\"" if called else "the legend of the sleeve drawing does not say what the opening is for" if use == UNREAD else "the opening carries no name" if not b["said"] else "it could not be read what the pipe carries" if not b["sleeve"] and not known else "the pipe stands less far inside than the line-up error, or the two drawings are not proven to line up"))
    it = M.item(kind=KIND, key=("sleeve" if b["sleeve"] else "structure", use, round(f0["c"][0] / f0["ppi"] / 24), round(f0["c"][1] / f0["ppi"] / 24)), track=f0["track"],
                floors=floors, sheets=list(dict.fromkeys([h["r"].get("plumbing_sheet") for r in cl for h in r["hit"]] + [r["box"]["sheet"] for r in cl] + [r["a"].get("sheet_number") for r in cl])),
                tag=", ".join(tags) or None, title=f"{'Pipe' if one else 'Pipes'} drawn inside {article} {name}", place=f"{'Pipe' if one else 'Pipes'}{' ' + ', '.join(tags) if tags else ''}" + (f", by {rooms}" if rooms else ", marked on the picture"),
                story=[f"{what}. {why}", ask], status=M.FLAG if sure else M.SITE, rank=M.EXIT if use in ("stair", "elevator") and b["said"] and not b["sleeve"] else M.FIXTURE,
                crop=M.picture(pic["a_pid"], pic["a"].get("sheet_number"), x, y, marks=fp, hits=[pic["box"]["poly"]]), detail=detail)
    return dict(it, called=called) if called else it


def _over_floors(rows: Sequence[dict]) -> List[List[dict]]:
    """The same opening on several floors is one place."""
    from lib.plan_clash_concrete import _floor_rank
    clusters: List[List[dict]] = []
    for r in sorted(rows, key=lambda r: min(_floor_rank(f) for f in r["floors"])):
        at = (r["c"][0] / r["ppi"], r["c"][1] / r["ppi"])
        for cl in clusters:
            q = cl[0]
            if q["track"] == r["track"] and q["box"]["use"] == r["box"]["use"] and q["box"]["sleeve"] == r["box"]["sleeve"] and not any(set(m["floors"]) & set(r["floors"]) for m in cl) \
                    and ((q["c"][0] / q["ppi"] - at[0]) ** 2 + (q["c"][1] / q["ppi"] - at[1]) ** 2) ** 0.5 <= SAME_PLACE_IN:
                cl.append(r)
                break
        else:
            clusters.append([r])
    return clusters


def _undecided_line(cl: List[dict]) -> dict:
    """Pipes in a structural floor opening nobody could tell the use of: named, never counted as compared."""
    from lib.plan_clash import floors_words
    from lib.plan_clash_concrete import _floor_rank
    f0 = cl[0]
    ns = [len(r["hit"]) for r in cl]
    n = f"{min(ns)}" if min(ns) == max(ns) else f"{min(ns)} to {max(ns)}"
    tags = sorted({str(h["r"]["tag_id"]) for r in cl for h in r["hit"] if h["r"].get("tag_id")})
    rooms = _near_rooms(f0["labels"], *f0["c"], f0["ppi"])
    return M.not_compared(KIND, track=f0["track"], what=f"{n} pipe{'' if n == '1' else 's'}{' (' + ', '.join(tags) + ')' if tags else ''} inside a {f0['w']:.0f} x {f0['h']:.0f} in floor opening of "
                          f"{M._no(f0['box']['sheet']) or 'the structural plan'}{', by ' + rooms if rooms else ''}, {floors_words(sorted({f for r in cl for f in r['floors']}, key=_floor_rank))}",
                          why="nothing printed or drawn there says whether the opening is for pipes, a stair or something else, so check it on site")


def clash_more(ctx: M.Ctx) -> Dict[str, List[dict]]:
    from lib.plan_clash import floors_words
    from lib.plan_clash_concrete import _floor_rank
    rows, seen = _found(ctx)
    undecided = [r for r in rows if r["undecided"]]
    rows = [r for r in rows if not r["undecided"]]
    clusters = _over_floors(rows)
    lines = [_undecided_line(cl) for cl in _over_floors(undecided)]
    for t, s in seen.items():
        bits = [f"{w}, {floors_words(sorted(s[k], key=_floor_rank))}" for k, w in (("sleeve", "the duct and cable openings of the sleeve drawings"),
                                                                                   ("structure", "the stair and elevator openings of the structural plans")) if s[k]]
        if bits:
            lines.append(M.compared(KIND, track=t, text="the pipes read on the plumbing plans against " + " and ".join(bits), page_ids=sorted(s["pages"])))
    return {"items": _own_ids([(_item(cl, ctx), cl[0]) for cl in clusters]), "lines": lines}


def _own_ids(made: Sequence[Tuple[dict, dict]]) -> List[dict]:
    """The items, no two with one id: the id is of the place to 2 ft, and two openings of one use can stand nearer than that. The one nearest the corner of
    the sheet keeps the id of the place, each other one gets the inches of its middle too, so a picture is never another opening's."""
    at = lambda r: (round(r["c"][0] / r["ppi"]), round(r["c"][1] / r["ppi"]))
    ids: Dict[int, str] = {}
    for n in sorted(range(len(made)), key=lambda n: (at(made[n][1]), made[n][1]["floors"])):
        it, r = made[n]
        x, y = at(r)
        tries = [it["id"], f"{it['id']}-{x}-{y}"] + [f"{it['id']}-{x}-{y}-{k}" for k in range(2, len(made) + 2)]
        ids[n] = next(t for t in tries if t not in ids.values())
    return [dict(it, id=ids[n]) for n, (it, _r) in enumerate(made)]


__all__ = ["clash_more", "structural_use", "KIND"]
