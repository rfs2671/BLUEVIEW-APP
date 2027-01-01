"""WHAT THE SLEEVE DRAWING SAYS TODAY OF EVERY PIPE MARKED DROP, FOR THE TAKEOFF, THE CLASH LIST AND THE 3D VIEW: one answer for all four.

The sleeve drawing alone knows it all: what the drawings show (lib.plan_drops), which circle of a row the drop is, and what a person said of it. So the others do not work
it out again. A ring "DROP, no hole" on the sheet is a pipe that ends at its fixture everywhere; a hole on the sheet, sure or to be confirmed, is a pipe that goes through
everywhere, and where it is to be confirmed that is said.

    verdicts(doc)     of a finished floor of the sleeve drawing: one line for each such pipe. Kept with what the 3D takes from that drawing (lib.plan_model3d_systems.risers_of),
                      and made again when an answer that counts for it is given, changed or taken back (`mark`)
    Told(floors)      asked by the place of a pipe
    clash_rows(..)    the stored clash list as it reads with them. The list itself is worked out once, when the drawings are read, and before any answer; so an answer that is taken
                      back leaves it as it was.

Pure."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

#: a pipe of another reading of the same plan stands this near (inches)
SAME_IN = 1.0
#: the answers that say which pipe is a drop that ends, which circle of a row it is, or whether a pipe goes through the slab at all
COUNT = ("drops", "row_order", "row_pattern", "pass")


def counts(answer: dict) -> bool:
    return str(answer.get("id")).split(":")[0] in COUNT


def mark(person: Optional[dict], track: str) -> Optional[str]:
    """What the answers that count here are known again by; None when there is none."""
    mine = [(a.get("id"), a.get("value"), a.get("by"), a.get("at"), a.get("places")) for a in (person or {}).get("answers") or () if counts(a) and a.get("set") == track]
    return hashlib.sha1(json.dumps(sorted(mine, key=lambda a: str(a[0])), default=str, sort_keys=True).encode()).hexdigest()[:16] if mine else None


def alone(person: Optional[dict]) -> Dict[str, Any]:
    """Of what people said: the risers they placed and the answers that count here. The 3D takes nothing else over from the sleeve drawing's answers."""
    return {"added": (person or {}).get("added") or [], "answers": [a for a in (person or {}).get("answers") or () if counts(a)]}


def verdicts(doc: dict) -> List[Dict[str, Any]]:
    """[{"at", "r", "service", "tag", "hole", "sure", "state", "line", "by", "why"}] of a floor's pipes marked DROP that have a place on its plan. `r`: what counts as the same place (points).
    "state": "ends", "called" or "person" (a person said it) without a hole; "open", "through" (a person said it) or "shown" (the drawings do) with one. With "asked" instead of a line: a pipe
    that is no drop, of which a person said whether it goes through."""
    from lib import plan_sleeve_places as P
    r = round(SAME_IN * float((doc.get("frame") or {}).get("ppi") or 1.0), 2)
    out = [{"at": n["at_pt"], "r": r, "service": n.get("service"), "tag": n.get("tag"), "hole": False, "sure": n["drop"]["state"] != "called", "state": n["drop"]["state"], "line": n["drop"]["line"],
            "sheet": n.get("sheet"), "by": n["drop"].get("by"), "why": n["reason"]} for n in P.drops_in(doc) if n.get("at_pt")]
    for s in doc.get("sleeves") or ():
        said, on = s.get("drop_said"), s.get("drop_on")
        of = {"at": s.get("at_pt"), "r": r, "service": s["service"], "tag": s.get("tag"), "hole": True, "sure": True, "sheet": (s.get("source") or {}).get("sheet"), "by": None}
        if not s.get("at_pt"):
            continue
        if said:
            out.append(dict(of, state="through", line=said.get("line"), by=said.get("by"), why=s["passes"]["text"]))
        elif s.get("whole"):
            out.append(dict(of, sure=False, state="open", line=None, why="; ".join(s["whole"].values())))
        elif on:
            out.append(dict(of, state="shown", line=on["line"], why=on["why"]))
        elif (s.get("passes") or {}).get("basis") == "person":
            out.append(dict(of, state="through", line=None, asked=True, why=s["passes"]["text"]))
    return out + [{"at": n["at_pt"], "r": r, "service": n.get("service"), "tag": n.get("tag"), "hole": False, "sure": True, "state": "person", "line": None, "asked": True, "sheet": n.get("sheet"), "by": None,
                   "why": n["reason"]} for n in doc.get("not_placed") or () if n.get("said") == "no" and n.get("at_pt")]


def floor_of(level: Any) -> str:
    """A floor as it is named everywhere: FLOOR_2 and 2 are one."""
    return re.sub(r"^FLOOR_", "", str(level)).lower()


class Told:
    """`floors`: [{"page_id", "floor", "drops": verdicts}] as they are kept for one set of drawings."""

    def __init__(self, floors: Iterable[dict] = ()):
        self.by: Dict[Tuple[str, str], List[dict]] = defaultdict(list)
        self.known = False
        for f in floors or ():
            if "drops" in f:
                self.known = True
                self.by[(str(f.get("page_id")), floor_of(f["floor"]))] += list(f["drops"] or ())

    def __bool__(self) -> bool:
        return any(self.by.values())

    def of(self, page: Any, level: Any, at: Optional[Sequence[float]], service: Optional[str] = None, asked: bool = False) -> Optional[dict]:
        """What is said of the pipe at a point of the architect's page, or None when it is no drop. `asked`: also of a pipe that is no drop, when a person said whether it goes through."""
        near = [(math.dist(at, v["at"]), i, v) for i, v in enumerate(self.by.get((str(page), floor_of(level)), ())) if (service is None or v["service"] == service) and (asked or not v.get("asked"))] if at else []
        near = [n for n in near if n[0] <= n[2]["r"]]
        return min(near)[2] if near else None

    def row(self, row: Dict[str, Any], level: Any) -> Dict[str, Any]:
        """A circle of the pipe step as it stands on a floor: with "drop" where the sheet draws a ring there, without it where the sheet draws a hole."""
        fp = row.get("footprint_arch") or {}
        v = self.of(row.get("arch_page_id") or (row.get("a_sheet") or {}).get("page_id"), level, (fp["x"], fp["y"])) if fp.get("x") is not None and fp.get("y") is not None else None
        if v is None:
            return row
        out = {k: x for k, x in row.items() if k not in ("drop", "drop_goes_on")}
        return dict(out, **{"drop_goes_on" if v["sure"] else "drop_open": v["why"]}) if v["hole"] else dict(out, drop={"line": v["line"], "service": v["service"], "state": v["state"], "why": v["why"]})

    def settled(self, got: Dict[str, Any], places: Sequence[Tuple[Any, Sequence[float]]], level: Any, service: str) -> Dict[str, Any]:
        """What lib.plan_drops.proofs found of one line of a note, as the sheet has it at the circles of its tag."""
        from lib.plan_drops import NO_HOLE
        vs = [v for page, at in places for v in [self.of(page, level, at, service)] if v]
        if vs and all(not v["hole"] for v in vs):
            return got if got["state"] in NO_HOLE else {"state": "ends", "proofs": [{"by": "person", "sheets": [], "why": f"confirmed by {vs[0]['by']}" if vs[0]["by"] else vs[0]["why"]}], "missing": [], "short": ""}
        if any(v["hole"] and v["sure"] for v in vs):
            return {"state": "through", "proofs": [], "missing": [], "short": ""}
        if vs and got["state"] != "open":                       # the sheet keeps the hole until somebody confirms it, whatever a part of the drawings says here
            return {"state": "open", "proofs": [], "missing": list(dict.fromkeys(v["why"] for v in vs if v["hole"])), "short": ""}
        return got


def proven(row: Optional[dict]) -> Optional[dict]:
    """The drop a circle is, when the drawings SHOW its end: nobody is asked about such a one, so no answer changes it. One that is only called a drop may still be said to go on:
    the clash list is worked out as if it did, and `clash_rows` takes out what the sheet does not have."""
    d = (row or {}).get("drop")
    return d if d and d.get("state") != "called" else None


# ── the stored clash list ───────────────────────────────────────────────────

def clash_rows(rows: Iterable[dict], told: Dict[str, Told]) -> List[dict]:
    """The rows of the clash list, with what the sleeve drawing says today: a pipe that ends at its fixture misses no hole, and where it stands at a beam or a wall that is said.
    A pipe at a beam is what its stored place and today's word of its way through the slab make it (plan_clash_beam_floor.class_of), a finding or a place to check on site."""
    from lib import plan_clash_concrete as X
    out, less, why, member = [], defaultdict(list), defaultdict(list), defaultdict(list)
    of = lambda r: (r.get("track"), str(r.get("floor")), str(_page(r)))                                   # noqa: E731
    for r in rows:
        t = told.get(str(r.get("track") or "filed"))
        if t and r.get("floor") is not None and r.get("record_type") == "clash_inconsistency" and r.get("difference") == "no_sleeve":
            pipes, slots = _ended(r, t)
            if pipes:
                less[of(r)] += [r["slots"][i]["state"] for i in slots]
                why[of(r)] += [_words(v) for i in pipes for v in [t.of(_page(r), r["floor"], (r["entries"][i]["x"], r["entries"][i]["y"]))]]
                r = X.without_pipes(r, pipes, slots)
            maybe = [v for e in (r or {}).get("entries") or () for v in [t.of(_page(r), r["floor"], (e["x"], e["y"]))] if v and v["hole"] and not v["sure"]]
            if maybe:
                r = dict(r, drops_open=sorted({f"{v['line']} on {_no(v['sheet'])}" for v in maybe}))
        elif t and r.get("floor") is not None and r.get("entries"):
            r = _at_concrete(r, t)
            if r["entries"] and all("measured" in e for e in r["entries"]):
                fr = r["frame"]
                member[(of(r), r["source"], str(fr.get("tag")), str(fr["polygon_a"]))].append(len(out))
        out.append(r)
    for at in member.values():
        rows = X.classed_again([out[i] for i in at])
        for i in at:
            out[i] = None
        for i, r in zip([*at, *[at[-1]] * len(rows)], rows):
            out[i] = r if out[i] is None else [*(out[i] if isinstance(out[i], list) else [out[i]]), r]
    flat = [r for x in out if x is not None for r in (x if isinstance(x, list) else [x])]
    return [X.recounted(r, less[of(r)], why[of(r)]) if r.get("difference") == "summary" and of(r) in less and r.get("counts") else r for r in flat]


def _words(v: dict) -> str:
    """What makes a drop one that ends, in a few words."""
    return f"{v['line']} on {_no(v['sheet'])}" + (f"; confirmed by {v['by']}" if v["state"] == "person" else "; to be checked" if v["state"] == "called" else "")


def _no(sheet: Any) -> str:
    return re.sub(r"[.]00$", "", str(sheet or ""))


def _page(r: dict) -> Any:
    return (r.get("a_sheet") or {}).get("page_id")


def _ended(r: dict, t: Told) -> Tuple[List[int], List[int]]:
    """(the pipes of a stored place that the sleeve drawing ends at their fixture, the slots that were theirs), as places in its lists."""
    from lib import plan_clash_concrete as X
    pipes, slots = [], []
    for i, e in enumerate(r.get("entries") or ()):
        v = t.of(_page(r), r["floor"], (e["x"], e["y"]))
        if v is None or v["hole"]:
            continue
        pipes.append(i)
        left = [k for k in range(len(r.get("slots") or ())) if k not in slots]
        mine = [k for k in left if v["service"] in (r["slots"][k].get("kinds") or (r["slots"][k].get("kind"),))] or [k for k in left if not r["slots"][k].get("kinds")]
        if mine:                                             # the one that lacks its hole, and says the most of whose it is
            slots.append(min(mine, key=lambda k: (r["slots"][k]["state"] not in X.NO_HOLE + ("not_drawn",), len(r["slots"][k].get("kinds") or ()))))
    return pipes, slots


def _at_concrete(r: dict, t: Told) -> dict:
    from lib import plan_clash_beam_floor as B
    new = []
    for e in r["entries"]:
        # (a pipe of the floor under this one that comes up through its slab is another floor's, and so is what is said of it)
        v = t.of(_page(r), r["floor"], (e["x"], e["y"]), asked="measured" in e) if e.get("x") is not None and e.get("y") is not None and e.get("what") == "riser" and not e.get("from_below") else None
        if v is not None:
            words = None if v["hole"] or v.get("asked") else _words(v)
            e = {**{k: x for k, x in e.items() if k != "called_drop"}, **({"called_drop": words} if words else {})}
            if "measured" in e:                                            # where it stands at a beam
                line = v["line"] or str((e.get("passes") or {}).get("line") or "DROP")
                why = B.drop_words(line, v["state"], v["by"]) if not v.get("asked") else B.said_through(v["by"]) if v["hole"] else B.not_through(v["by"])
                e = B.class_of(e, {"state": v["state"], "why": why, "line": line})
        new.append(e)
    return dict(r, entries=new) if new != r["entries"] else r


#: said over a list while the sleeve drawing is worked out again after an answer
COMING = ("The app is taking the pipes marked DROP from the sleeve drawing again, after an answer or a new reading of the drawings. That takes a minute or two. "
          "Until then these pipes are shown going through the floor, unless the drawings themselves show that they end.")


def known_by(told: Dict[str, Told], coming: bool) -> str:
    """What the four products were made with is known again by."""
    return hashlib.sha1(json.dumps([coming, sorted((t, sorted((list(k), v) for k, v in x.by.items())) for t, x in told.items())], default=str).encode()).hexdigest()[:16]


__all__ = ["COUNT", "COMING", "counts", "mark", "alone", "known_by", "verdicts", "Told", "proven", "clash_rows"]
