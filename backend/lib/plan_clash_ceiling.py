"""PIPES THAT START AT THE CEILING, and do not stand on the floor they are drawn on.

A plumbing plan shows a pipe that turns up out of a sideways pipe as a small circle at the end of that pipe, with the note UP. When the sideways pipes
of the sheet hang under the ceiling of the floor the sheet is titled for, that circle is over a person's head: nothing stands in the room below it. That
is how most offices draw a riser that moves over between two floors, and a garage under apartments has one for every bathroom above. Another office
draws the sideways pipes that lie UNDER the floor of the sheet; then the same circle is a pipe standing in the room. So nothing is taken for granted:

    the note      the pipe's own note says UP and not DN (plan_clash_rooms.way), and the circle is not drawn with the set's sign for a pipe going down.
                  One note "UP & DN" often points at both ends of a pipe that moves over, and now and then a note cannot be read. Such a pipe counts too
                  where the set shows that it draws a pipe going down with an open circle and this circle is closed, and the floor above draws the
                  pipe at the same place: it goes up from here
    the turn      a sideways pipe of the sheet ends at the circle
    the floor below   its plan of the same kind of pipes is in the set (a plan that draws water for water, gas for gas: the drains under the lowest
                  floor are no plan of its water pipes), lies on this one, and draws no pipe at the place: nothing comes up from there
    the ceiling   the set itself shows where its sideways pipes hang (`hangs`): the pipes that turn DOWN out of a sideways pipe stand on their own
                  floor when it hangs under the ceiling, and are in the walls of that floor; the pipes that turn UP are not, and stand anywhere on it.
                  If the sideways pipes lay under the floor it would be the other way round. The difference has to be more than chance

All four, or the pipe is listed as before. The pipes left out are counted in the list, with the reason. Pure of the database."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lib import plan_clash_more as M
from lib import plan_floor_order as FO
from lib import plan_riser_tags as RT

#: a pipe of the floor below stands at the same place: within this (in), of the same kind of pipe, and of any kind
SAME_IN, SAME_ANY_IN = 6.0, 2.0
#: tags that must agree on how two floors' sheets lie on one another (points), and one more where another move is agreed on by nearly as many
FRAME_TAGS, FRAME_TOL_PT = 3, 1.5
#: through so many sheets at most
STEPS = 3
#: the set's sign for up and down (a closed circle, an open one): so many circles with a plain note at least, and so large a share of them that agree
SIGN_LEAST, SIGN_EACH, SIGN_AGREE = 20, 5, 0.9
#: how sure the difference between the pipes going down and the pipes going up has to be, and how many of those going down are in walls at least
CHANCE, DOWN_IN_WALLS = 0.01, 0.7


def family(r: dict) -> Optional[str]:
    """"drain" for the drains of fixtures, which may run under a floor, "other" for vents, storm drains, water and gas; None when it is not told."""
    s = " ".join(str(v or "").lower() for v in [r.get("system"), r.get("tag_system"), *(r.get("pipe_systems") or []), *(r.get("group_systems") or []), *(r.get("systems") or [])])
    if any(w in s for w in ("sanitary", "waste", "soil", "drain")) and "storm" not in s:
        return "other" if "vent" in str(r.get("tag_system") or "").lower() else "drain"
    return "other" if any(w in s for w in ("vent", "storm", "water", "gas")) else None


_SERVICES = {"drain": ("sanitary", "waste", "soil", "drain"), "vent": ("vent",), "storm": ("storm",), "water": ("water",), "gas": ("gas",)}


def services(r: dict) -> frozenset:
    """What runs in this pipe, one by one: drain, vent, storm, water, gas. A plan of the drains under a floor says nothing about the gas and the water."""
    own = str(r.get("tag_system") or r.get("system") or "").lower()
    words = [own, *(str(v or "").lower() for k in ("pipe_systems", "systems") for v in r.get(k) or [])]
    if not any(words):
        words = [str(v or "").lower() for v in r.get("group_systems") or []]
    got = {k for w in words for k, ws in _SERVICES.items() if any(q in w for q in ws) and not (k == "drain" and ("storm" in w or "vent" in w))}
    return frozenset(got)


def said(r: dict) -> frozenset:
    """The direction words of this pipe's own note, lettered or read from its picture: {"UP"}, {"DN"}, both, or none."""
    from lib.plan_clash_rooms import _NOTE_DOWN, _NOTE_UP, notes_of
    note = r.get("note_ocr")
    texts = notes_of([r]) or (list(note.values()) if isinstance(note, dict) else [note] if note else [])
    words = {w for t in texts for w in re.findall(r"[A-Z]+", str(t or "").upper())}
    return frozenset(["UP"] * bool(words & _NOTE_UP) + ["DN"] * bool(words & _NOTE_DOWN))


def signs_proven(rows: Sequence[dict]) -> bool:
    """Whether this set draws a pipe that only goes down as an open circle, and one that goes up as a closed one: the notes that say only UP or only DN
    agree with it. A pipe that goes both ways, and the lower end of one that comes from above, may be drawn closed."""
    n = Counter((r["pipe_drawn"], *said(r)) for r in rows if r.get("pipe_drawn") in ("open", "closed") and len(r.get("pipe_layers") or []) <= 1 and len(said(r)) == 1)
    good = n[("closed", "UP")] + n[("open", "DN")]
    return min(n[("closed", "UP")], n[("open", "DN")]) >= SIGN_EACH and good >= SIGN_LEAST \
        and n[("open", "UP")] <= (1 - SIGN_AGREE) * (n[("open", "UP")] + n[("open", "DN")]) and n[("closed", "DN")] <= 0.5 * n[("open", "DN")]


def turns(r: dict, way_of) -> str:
    """"up" or "down" for a pipe whose note says only that, or whose circle settles a note with both words; "" for the others."""
    w = way_of(r)
    if len(said(r)) == 2:
        return "down" if r.get("_sign") == "down" else ""
    return w if w in ("up", "down") else ""


def by_chance(down_in: int, down: int, up_in: int, up: int) -> float:
    """How likely so many of the pipes in walls are among those going down, if up and down made no difference (Fisher's exact test, one side)."""
    walls, n = down_in + up_in, down + up
    if not down or not up:
        return 1.0
    return sum(math.comb(walls, k) * math.comb(n - walls, down - k) for k in range(down_in, min(walls, down) + 1) if 0 <= down - k <= n - walls) / math.comb(n, down)


def hangs(read: Sequence[Dict[str, Any]], way_of) -> Dict[str, Dict[str, int]]:
    """{family: {"down_in", "down", "up_in", "up"}} for the kinds of pipe whose sideways pipes this set shows to hang under the ceiling. A pipe drawn on
    several floors at one place is one pipe."""
    seen: Dict[tuple, Tuple[str, str, bool]] = {}
    for sh in read:
        for g in sh["groups"]:
            for r, p in zip(g["rows"], g["places"]):
                fam, w = family(r), turns(r, way_of)
                if fam and r.get("_met") and w in ("up", "down") and p["where"] in ("wall", "chase", "open"):
                    seen.setdefault((fam, w, RT.number(r.get("tag_id")), round(r["_xy"][0] / (12 * sh["ppi"])), round(r["_xy"][1] / (12 * sh["ppi"]))), (fam, w, p["where"] != "open"))
    out = {}
    for fam in ("drain", "other"):
        q = {k: 0 for k in ("down_in", "down", "up_in", "up")}
        for f, w, inside in seen.values():
            if f == fam:
                q[w] += 1
                q[w + "_in"] += inside
        if q["down"] and q["down_in"] >= DOWN_IN_WALLS * q["down"] and by_chance(**q) <= CHANCE:
            out[fam] = q
    return out


class Below:
    """What the floor under each sheet draws at a place."""

    def __init__(self, ctx: "M.Ctx", track: Any, read: Sequence[Dict[str, Any]]):
        from lib import plan_clash_concrete as X
        self.read = {str(q["page"]["page_id"]): q for q in read}
        self.pipes: Dict[str, List[Tuple[float, float, Optional[str], Optional[str], frozenset]]] = defaultdict(list)
        self.under: Dict[str, bool] = {}
        titles = {str(p.get("page_id")): p.get("sheet_title") for p in ctx.pages}
        for r in ctx.plumbing:
            pid = str(r.get("plumbing_page_id"))
            if r.get("track") != track or pid not in titles:
                continue
            k = ctx.page_scale.get(pid, 1.0)
            kind = r.get("record_type", "stack")
            if kind == "stack" and r.get("stack_at"):
                self.pipes[pid].append((r["stack_at"][0] * k, r["stack_at"][1] * k, family(r), r.get("tag_id"), services(r)))
            elif kind == "pipe_symbols":
                self.pipes[pid] += [(q["x"] * k, q["y"] * k, family(q), None, services(q)) for key in ("symbols", "unread", "unproven") for q in r.get(key) or [] if isinstance(q, dict) and "x" in q and "y" in q]
            else:
                continue
            self.under[pid] = r.get("level") == "BELOW_SLAB"
        self.floors = {pid: X.floors_of(titles[pid]) for pid in self.pipes}
        named = {f for p in ctx.pages for f in X.floors_of(p.get("sheet_title"))}
        known = {f for f in named if FO.placed(f)}
        # a floor whose place is not known may lie between two others: then no floor is known to be the one under another. The top of a roof or of a
        # bulkhead lies under none
        self.order = FO.ordered(known) if all(any(w in FO.key(f) for w in ("roof", "bulkhead")) for f in named - known) else []
        self._moves: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}
        self._ways: Dict[Tuple[str, str], Optional[Tuple[float, float]]] = {}

    def goes_on(self, pid: str, r: dict, ppi: float) -> bool:
        """Whether the plan of the floor over this one draws the same kind of pipe at this place."""
        fl, fam, mine = self.floors.get(pid) or [], family(r), services(r)
        k = self.order.index(fl[0]) + 1 if len(fl) == 1 and fl[0] in self.order else 0
        if not fam or not 0 < k < len(self.order):
            return False
        for q, f in self.floors.items():
            if self.order[k] in f and not self.under[q]:
                mv = self._move(pid, q)
                if mv is not None and any(f2 == fam and mine & k2 and math.dist((u - mv[0], v - mv[1]), r["_xy"]) <= SAME_IN * ppi for u, v, f2, _t, k2 in self.pipes[q]):
                    return True
        return False

    def _sheets(self, pid: str, r: dict) -> List[str]:
        """The sheets of the floor under this one when they draw every kind of this pipe; [] when that floor is not known, or not drawn for one of them."""
        fl = self.floors.get(pid) or []
        if len(fl) != 1 or fl[0] not in self.order:
            return []
        k = self.order.index(fl[0])
        if k:
            got = [q for q, f in self.floors.items() if self.order[k - 1] in f and not self.under[q]]
        else:
            got = [q for q in self.pipes if self.under[q]]
        mine = services(r)
        return got if mine and mine <= {k for q in got for p in self.pipes[q] for k in p[4]} else []

    def _tags(self, a: str, b: str) -> Optional[Tuple[float, float]]:
        """The move from `a` to `b` that the pipes with the same tag on both agree on."""
        votes: List[Tuple[float, float, str]] = []
        at = defaultdict(list)
        for x, y, _f, tag, _k in self.pipes[b]:
            if tag:
                at[tag].append((x, y))
        for x, y, _f, tag, _k in self.pipes[a]:
            votes += [(u - x, v - y, tag) for u, v in at.get(tag, ())]
        tags = {t for *_d, t in votes}
        best: set = set()
        mv = None
        for dx, dy, _t in votes:
            same = {t for u, v, t in votes if abs(u - dx) <= FRAME_TOL_PT and abs(v - dy) <= FRAME_TOL_PT}
            if len(same) > len(best):
                best, mv = same, (dx, dy)
        if mv is None or len(best) < FRAME_TAGS or 2 * len(best) < len(tags):
            return None
        other = max((len({t for u, v, t in votes if abs(u - dx) <= FRAME_TOL_PT and abs(v - dy) <= FRAME_TOL_PT}) for dx, dy, _t in votes
                     if abs(dx - mv[0]) > 2 * FRAME_TOL_PT or abs(dy - mv[1]) > 2 * FRAME_TOL_PT), default=0)
        return mv if 2 * other <= len(best) else None

    def _step(self, a: str, b: str) -> Optional[Tuple[float, float]]:
        """The move from `a` to `b` the two show by themselves: both lie on one architect's plan, or their tags agree."""
        if (a, b) not in self._moves:
            A, B = self.read.get(a), self.read.get(b)
            if A and B and A.get("arch") and A["arch"] == B.get("arch") and A.get("offset") and B.get("offset") and abs(A["ppi"] - B["ppi"]) <= 1e-6:
                mv = (B["offset"][0] - A["offset"][0], B["offset"][1] - A["offset"][1])
            else:
                mv = self._tags(a, b)
            self._moves[(a, b)] = mv
        return self._moves[(a, b)]

    def _move(self, a: str, b: str) -> Optional[Tuple[float, float]]:
        """What moves a point of sheet `a` onto sheet `b`: the two show it by themselves, or through sheets between them (the drains of this floor lie on
        its water pipes, and those on the water pipes of the floor below), or they draw the same walls. None: not shown."""
        if (a, b) not in self._ways:
            seen, row = {a: (0.0, 0.0)}, [a]
            for _step in range(STEPS):
                row = [(q, m) for q in row for m in list(self.pipes) if m not in seen]
                nxt = []
                for q, m in row:
                    mv = self._step(q, m) if m not in seen else None
                    if mv is not None:
                        seen[m] = (seen[q][0] + mv[0], seen[q][1] + mv[1])
                        nxt.append(m)
                row = nxt
                if b in seen or not row:
                    break
            got = seen.get(b)
            A, B = self.read.get(a), self.read.get(b)
            if got is None and A is not None and B is not None:
                from lib.plan_clash_rooms import _one_frame
                got = _one_frame(A, B)
            self._ways[(a, b)] = got
        return self._ways[(a, b)]

    def nothing(self, pid: str, r: dict, ppi: float) -> bool:
        """PROOF that no pipe comes up from the floor below at this pipe's place."""
        fam = family(r)
        got = self._sheets(pid, r) if fam else []
        if not got:
            return False
        for q in got:
            mv = self._move(pid, q)
            if mv is None:
                return False
            x, y = r["_xy"][0] + mv[0], r["_xy"][1] + mv[1]
            if any(math.dist((u, v), (x, y)) <= (SAME_IN if f in (fam, None) else SAME_ANY_IN) * ppi for u, v, f, _t, _k in self.pipes[q]):
                return False
        return True


def settle(ctx: "M.Ctx", track: Any, read: Sequence[Dict[str, Any]], way_of) -> Dict[str, Any]:
    """Takes the pipes that start at the ceiling out of the groups of `read`. {"rows": [(sheet, pipe)], "proof": hangs(...)}."""
    proof = hangs(read, way_of)
    out: Dict[str, Any] = {"rows": [], "proof": {}}
    if not proof:
        return out
    under = Below(ctx, track, read)
    for sh in read:
        pid = str(sh["page"]["page_id"])
        for n, g in enumerate(sh["groups"]):
            look = [r for r in (g.get("open_rows") or []) + g["unsure"] if r.get("_met") and r.get("_sign") != "down" and family(r) in proof
                    and (way_of(r) == "up" or r.get("_sign") == "not down" and len(said(r)) != 1)]
            gone = {id(r) for r in look if under.nothing(pid, r, sh["ppi"]) and (way_of(r) == "up" or under.goes_on(pid, r, sh["ppi"]))}
            if not gone:
                continue
            for r in g["rows"]:
                if id(r) in gone:
                    out["rows"].append((sh, r))
                    out["proof"][family(r)] = proof[family(r)]
            left = [r for r in g["rows"] if id(r) not in gone]
            again = g.get("_again")
            if g["where"] == "open" and any(id(r) not in gone for r in g["open_rows"]) and again:
                sh["groups"][n] = again(left)                      # what stays is read by itself: the place was measured at another pipe of the group
                continue
            places = [p for r, p in zip(g["rows"], g["places"]) if id(r) not in gone]
            g.update(rows=left, places=places, unsure=[r for r in g["unsure"] if id(r) not in gone])
            if g["where"] == "open":
                g["open_rows"] = [r for r in g["open_rows"] if id(r) not in gone]
            if not g.get("open_rows"):
                g["where"] = "unknown" if g["unsure"] else "in"
    return out


def words(got: Dict[str, Any], names) -> str:
    """The sentence of the "compared" line that counts the pipes left out, and says how it is known."""
    n = len(got["rows"])
    if not n:
        return ""
    from lib.plan_clash_rooms import _names
    q = {k: sum(p[k] for p in got["proof"].values()) for k in ("down_in", "down", "up_in", "up")}
    one = n == 1
    return (f"; {n} pipe{'' if one else 's'} on {_names([names(sh['page']) for sh, _r in got['rows']])} only {'goes' if one else 'go'} up from a pipe hung under the ceiling and {'does' if one else 'do'} "
            f"not stand on that floor, so {'it is' if one else 'they are'} not listed: the floor below draws no pipe there, and in this set {q['down_in']} of the {q['down']} places where a sideways pipe "
            f"turns down are in a wall of the same floor, against {q['up_in']} of the {q['up']} where one turns up")


__all__ = ["settle", "hangs", "signs_proven", "family", "Below", "words"]
