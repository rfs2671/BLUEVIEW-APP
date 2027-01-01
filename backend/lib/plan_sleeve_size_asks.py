"""THE PIPE SIZES THE ENGINEER IS ASKED FOR: one item for each kind of question with every sleeve it is about, never one for a hole.

    by_the_floors(sizes, docs)     gives the risers of a service whose diagram carries no tags their size, by the floors each goes through (in place)
    asks(doc) -> [{"ids", "text"}] the items of one floor, as lib.plan_sleeve_engineer puts them on its list; adds to the items about pipes a diagram ends the size it prints

A size the app gives and is not sure of is in the list as well: it is used, and it is asked.

Pure: documents in, documents out."""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence

from lib import plan_riser_tags as RT
from lib import plan_sleeve_sizes as Z


def by_the_floors(sizes, docs: Sequence[dict]) -> None:
    by: Dict[str, Dict[str, List[tuple]]] = defaultdict(lambda: defaultdict(list))
    spelled = RT.Spelled()
    for d in docs:
        for s in d.get("sleeves") or ():
            if len(RT.split(s.get("tag"))) == 1:
                by[str(s["service"])][spelled(s["tag"])].append((d, s))
    for service, risers in by.items():
        got = sizes.by_floors(service, {t: {d["floor"]["key"] for d, _s in rows} for t, rows in risers.items()})
        for tag, g in got.items():
            rows = risers[tag]
            if len({d["floor"]["key"] for d, _s in rows}) != len(rows):           # two pipes of one tag on a floor: which one it is, the floors do not say
                continue
            for d, s in rows:
                z = s["pipe_size"]
                if z["status"] == "printed":
                    continue
                new = {"status": "printed", "inches": g["inches"], "text": g["text"], "quote": g["quote"], "why": None, "sheet": g["sheet"], "on_plan": False, "riser": g["says"], "basis": g["says"]}
                hole = Z.hole_for(new, d["hole_rule"])
                s["confirm"] = [c for c in s["confirm"] if c != z.get("why")] + ([hole["why"]] if hole.get("why") else [])
                s["pipe_size"], s["hole"] = new, hole


def _and(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _nos(rows: Iterable[dict]) -> str:
    from lib import plan_sleeve_engineer as E
    return _and(E.runs([s["no"] for s in rows]))


def _known(rows: Sequence[dict], lead: str) -> str:
    """The sizes that stand near without being the pipe's for sure: said, never used."""
    by: Dict[float, List[dict]] = defaultdict(list)
    for s in rows:
        if s["pipe_size"].get("maybe"):
            by[s["pipe_size"]["maybe"]].append(s)
    if not by:
        return ""
    return f". {lead}: " + ", ".join(f"{Z.said(v)}{'' if len(by) == 1 and len(ss) == len(rows) else ' at ' + _nos(ss)}" for v, ss in sorted(by.items(), reverse=True))


def _reason(s: dict, open_rows: bool, open_corner: bool) -> Optional[str]:
    z = s["pipe_size"]
    if z["status"] == "printed":
        return {"shared": "vent", "likely": "drain", "next": "next"}.get(z.get("unsure_kind")) if z.get("unsure") else None
    if s.get("ended"):                                       # whether it goes through at all comes first, and has its own item
        return None
    if str(s["service"]).startswith("one of "):
        return None if open_rows else "row"
    if z.get("corner"):
        return None if open_corner else "corner"
    if z.get("only_below") and "different sizes" not in str(z.get("why")):
        return "below"
    if z.get("against") or z.get("differ") or "different sizes" in str(z.get("why")):
        return "differ"
    return "not_through" if z.get("not_through") else "none"


def asks(doc: dict) -> List[Dict[str, Any]]:
    asked = {str(q["id"]).split(":")[0] for q in doc.get("questions") or ()}
    by: Dict[tuple, List[dict]] = defaultdict(list)
    waits = {n for q in doc.get("questions") or () if str(q["id"]).split(":")[0] == "drops" for n in q["sleeve_nos"]}      # whether a drop goes through at all comes before its size
    for s in doc.get("sleeves") or ():
        why = None if s["no"] in waits else _reason(s, bool(asked & {"row_order", "row_pattern"}), "riser_corner" in asked)
        if why:
            by[(why, s["service"] if why in ("none", "not_through") else "")].append(s)
    out = []
    for (why, service), rows in sorted(by.items(), key=lambda x: ("vent", "drain", "next", "below", "differ", "not_through", "none", "row", "corner").index(x[0][0])):
        n, z = len(rows), rows[0]["pipe_size"]
        many = n > 1
        if why in ("vent", "drain"):
            sizes = _and(sorted({s["pipe_size"]["text"] for s in rows}))
            sheets = _and(sorted({str(s["pipe_size"]["sheet"]) for s in rows}))
            mixed = [s for s in rows if str(s["service"]).startswith("one of ")]
            text = (f"the {sizes} printed at each storey on {sheets} stands beside the drain and its vent, and no other size is printed for the vent"
                    + (f". {_nos(mixed)} stand{'s' if len(mixed) == 1 else ''} in a row of pipes that the plan does not tell apart, the vent among them" if mixed else "") + f". {'Are these vents' if many else 'Is this vent'} {sizes}? The holes are drawn for it until you say"
                    if why == "vent" else
                    f"the {sizes} printed at each storey on {sheets} stands beside the drain and its vent. At other risers of the sheet it is the drain's; here the drawing does not show it. {'Are these drains' if many else 'Is this drain'} {sizes}?")
        elif why == "next":
            text = "no size is printed right under or over this floor. The one of the next storey is used: " + "; ".join(f"{t}" + (f" ({_nos(ss)})" if len(rows) > len(ss) else "") for t, ss in _same(rows, lambda s: s["pipe_size"]["unsure"].split("; ")[0].split(" and nothing")[0])) + f". Is it the size here{' too' if not many else ', for each of them'}?"
        elif why == "below":
            text = "; ".join((f"{_nos(ss)}: " if len(rows) > len(ss) else "") + t for t, ss in _same(rows, lambda s: s["pipe_size"]["only_below"])) + f". {'Are those these pipes' if many else 'Is that this pipe'}?"
        elif why == "differ":
            text = "the sheets print two sizes for one pipe, or two in one place. Which holds? " + "; ".join((f"{_nos(ss)}: " if len(rows) > len(ss) else "") + str(t).rstrip(".") for t, ss in _same(rows, lambda s: s["pipe_size"]["why"]))
        elif why == "not_through":
            text = f"the plans show {'these' if many else 'this'} {service} pipe{'s' if many else ''} going through the slab, and the riser diagrams do not draw {'them' if many else 'it'} through this floor's line. {'Do they' if many else 'Does it'} go through, and at what size?" + _known(rows, "The diagrams print in the storey beside it").lstrip(".")
        elif why == "none":
            text = f"no size that is surely {'theirs' if many else 'its own'} is printed for {'these' if many else 'this'} {service} pipe{'s' if many else ''} at this floor, on the plans or on the riser diagrams that could be read. What size {'are they' if many else 'is it'}?" + _known(rows, "Printed near, and not sure").lstrip(".")
        elif why == "row":
            text = f"the plans do not say which pipe of the row {'each of these' if many else 'this'} is, and the pipes of the row have different sizes or none. Which is which?" + "".join(
                f" {_nos(ss)}: at most {Z.said(v)}." for v, ss in _same([s for s in rows if s["pipe_size"].get("at_most")], lambda s: s["pipe_size"]["at_most"]))
        else:
            text = f"one size stands in the corner of the riser and its branch ({_and(sorted({str(s['pipe_size'].get('quote')) for s in rows}))}). Is it the riser's? If not, what size is the riser?"
        out.append({"ids": [s["id"] for s in rows], "text": text.rstrip(".")})
    for x in doc.get("disagree") or ():
        if x["kind"] == "diagram" and " Size printed " not in x["text"]:
            rows = [s for s in doc["sleeves"] if s["id"] in x["ids"] and s["pipe_size"]["status"] != "printed" and s["pipe_size"].get("not_through")]
            more = _known(rows, "Size printed for the part above, for the case that they go through")
            x["text"] = x["text"].rstrip(".") + more
    return out


def _same(rows: Sequence[dict], key) -> List[tuple]:
    by: Dict[Any, List[dict]] = {}
    for s in rows:
        by.setdefault(key(s), []).append(s)
    return list(by.items())


__all__ = ["by_the_floors", "asks"]
