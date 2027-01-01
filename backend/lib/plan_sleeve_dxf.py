"""THE SLEEVE DRAWING FOR A CAD PROGRAM: one floor in real units, each sort of thing on a layer with a plain name.

Written as DXF release 12, the oldest and simplest form, which every CAD program opens; no package is needed for it. ONE UNIT IS ONE INCH of the building, y up the sheet.
The zero is the engineer's own when the framing plan prints one, else the crossing of the first grid line of each direction, else the plan's lower left corner;
the file says which. The tags and dimensions stand where they stand on the sheet (lib.plan_sleeve_sheet), as lines and text.

Pure: a floor document in, the file's bytes out."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_added_sheet as AS
from lib import plan_sleeve_drop_sheet as DP
from lib import plan_sleeve_duct_sheet as DS
from lib import plan_sleeve_lacks as LA
from lib import plan_sleeve_outlet_sheet as O
from lib import plan_sleeve_sheet as H
from lib import plan_sleeve_spread as SP
from lib import plan_sleeve_under as U

DRAFT = H.DRAFT
#: AutoCAD's colour numbers, as near the sheet's as they come
_COLOUR = {"sanitary": 34, "vent": 94, "storm": 204, "cold water": 5, "hot water": 30, "hot water return": 6, "gas": 52, "sprinkler": 134, "drain": 8, "duct": 62}
RED = 1
#: the trade of what shares the numbers D-..
_TRADE_OF = {"duct": "MECHANICAL", "sprinkler": "SPRINKLER", "standpipe": "STANDPIPE"}


def sleeve_layer(service: str) -> str:
    return "PLUMBING-SLEEVE-" + (service.upper().replace(" ", "-") if service in H.SERVICES else "SERVICE-NOT-KNOWN")


_LETTERS = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2026": "...", "\u00d8": "DIA", "\u00f8": "dia", "\u00bd": "1/2", "\u00bc": "1/4", "\u00be": "3/4", "\u00df": "ss",
            "\u0141": "L", "\u0142": "l", "\u00a0": " ", "\u00c6": "AE", "\u00e6": "ae", "\u0131": "i"}


def _plain(text: Any) -> str:
    """Words in the letters of the oldest CAD programs: an accent is left off its letter, a curly mark becomes a straight one. What is left over (another
    alphabet) is written as its number, the way CAD programs read it. What a person typed is never one of their codes: %%U underlines, %%D is a degree mark, \\U+ a
    letter by its number, and ^ makes a control mark. The programs do not agree on how a doubled % is written, so a space parts it."""
    import unicodedata
    t = unicodedata.normalize("NFKD", "".join(_LETTERS.get(c, c) for c in str(text)))
    t = "".join(" " if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\\(?=[UM]\+)", r"\\ ", re.sub(r"%(?=%)", "% ", t.replace("^", "^ ")))
    return "".join(c if ord(c) < 128 else f"\\U+{ord(c):04X}" if ord(c) < 65536 else "?" for c in t)


class _File:
    def __init__(self):
        self.layers: Dict[str, Tuple[int, str]] = {}
        self.out: List[str] = []

    def layer(self, name: str, colour: int = 7, line: str = "CONTINUOUS") -> str:
        self.layers.setdefault(name, (colour, line))
        return name

    def put(self, *pairs: Tuple[int, Any]):
        for code, v in pairs:
            self.out.append(f"{code:>3}\r\n{v:.4f}\r\n" if isinstance(v, float) else f"{code:>3}\r\n{v}\r\n")

    def line(self, layer: str, a, b, colour: Optional[int] = None):
        self.put((0, "LINE"), (8, layer), *(((62, colour),) if colour else ()), (10, float(a[0])), (20, float(a[1])), (30, 0.0), (11, float(b[0])), (21, float(b[1])), (31, 0.0))

    def path(self, layer: str, pts: Sequence[Sequence[float]]):
        """A run of lines of the background, to a hundredth of an inch."""
        q = [(round(x, 2), round(y, 2)) for x, y in pts]
        for a, b in zip(q, q[1:]):
            if a != b:
                self.out.append(f"  0\r\nLINE\r\n  8\r\n{layer}\r\n 10\r\n{a[0]:.2f}\r\n 20\r\n{a[1]:.2f}\r\n 30\r\n0.0\r\n 11\r\n{b[0]:.2f}\r\n 21\r\n{b[1]:.2f}\r\n 31\r\n0.0\r\n")

    def circle(self, layer: str, c, r: float, colour: Optional[int] = None, line: Optional[str] = None):
        self.put((0, "CIRCLE"), (8, layer), *(((6, line),) if line else ()), *(((62, colour),) if colour else ()), (10, float(c[0])), (20, float(c[1])), (30, 0.0), (40, float(r)))

    def ring(self, layer: str, pts: Sequence[Sequence[float]]):
        self.put((0, "POLYLINE"), (8, layer), (66, 1), (10, 0.0), (20, 0.0), (30, 0.0), (70, 1))
        for p in pts:
            self.put((0, "VERTEX"), (8, layer), (10, float(p[0])), (20, float(p[1])), (30, 0.0))
        self.put((0, "SEQEND"), (8, layer))

    def text(self, layer: str, p, high: float, text: Any, angle: float = 0.0, side: int = 0, colour: Optional[int] = None):
        """`side`: 0 begins at p, 1 has its middle there, 2 ends there."""
        t = _plain(text)
        x, y = float(p[0]), float(p[1])
        self.put((0, "TEXT"), (8, layer), *(((62, colour),) if colour else ()), (10, x), (20, y), (30, 0.0), (40, float(high)), (1, t), (50, float(angle)), (41, 0.85), (7, "LEVELOG"))
        if side:
            self.put((72, side), (11, x), (21, y), (31, 0.0))

    def bytes(self, lo, hi) -> bytes:
        body, self.out = self.out, []
        p = self.put
        p((999, DRAFT), (999, "One unit is one inch"))
        p((0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1009"), (9, "$INSBASE"), (10, 0.0), (20, 0.0), (30, 0.0), (9, "$EXTMIN"), (10, float(lo[0])), (20, float(lo[1])), (30, 0.0),
          (9, "$EXTMAX"), (10, float(hi[0])), (20, float(hi[1])), (30, 0.0), (9, "$LTSCALE"), (40, 1.0), (9, "$LUNITS"), (70, 4), (9, "$LUPREC"), (70, 3), (0, "ENDSEC"))
        p((0, "SECTION"), (2, "TABLES"))
        lines = {"CONTINUOUS": ("Solid line", ()), "CENTER": ("Center ____ _ ____", (32.0, -6.0, 6.0, -6.0)), "DASHED": ("Dashed __ __", (6.0, -3.0))}
        p((0, "TABLE"), (2, "LTYPE"), (70, len(lines)))
        for name, (say, d) in lines.items():
            p((0, "LTYPE"), (2, name), (70, 0), (3, say), (72, 65), (73, len(d)), (40, float(sum(abs(x) for x in d))), *((49, float(x)) for x in d))
        p((0, "ENDTAB"), (0, "TABLE"), (2, "LAYER"), (70, len(self.layers) + 1), (0, "LAYER"), (2, "0"), (70, 0), (62, 7), (6, "CONTINUOUS"))
        for name, (colour, line) in self.layers.items():
            p((0, "LAYER"), (2, name), (70, 0), (62, colour), (6, line))
        p((0, "ENDTAB"), (0, "TABLE"), (2, "STYLE"), (70, 1), (0, "STYLE"), (2, "LEVELOG"), (70, 0), (40, 0.0), (41, 0.85), (50, 0.0), (71, 0), (42, 6.0), (3, "arial.ttf"), (4, ""),
          (0, "ENDTAB"), (0, "ENDSEC"), (0, "SECTION"), (2, "BLOCKS"), (0, "ENDSEC"), (0, "SECTION"), (2, "ENTITIES"))
        out = "".join(self.out) + "".join(body) + "  0\r\nENDSEC\r\n  0\r\nEOF\r\n"
        return out.encode("ascii", "replace")


def _zero(plan) -> Tuple[Tuple[float, float], str]:
    g = plan.doc["grids"]
    if g["status"] == "proven" and g.get("datum"):
        return plan.at(g["datum"]["at_pt"]), f"the zero point the structural engineer prints on {g['source_sheet']}"
    from lib.plan_grid_lines import CROSS_DEG, _cross, _meet, twice
    twins = set(twice(g["lines"], g.get("left_out") or ()))
    ends = sorted((e for e in plan.grid_ends() if e[0]["name"] not in twins), key=lambda e: (e[0]["family"], len(e[0]["name"]), e[0]["name"]))
    for i, (l1, p, _q, u) in enumerate(ends):              # the first two lines that cross, whichever of a building's wings they are of
        for l2, r, _s, v in ends[i + 1:]:
            d = u[0] * v[1] - u[1] * v[0]
            if l2["family"] != l1["family"] and _cross(l1["angle_deg"], l2["angle_deg"]) >= CROSS_DEG and _meet(l1, l2):
                t = ((r[0] - p[0]) * v[1] - (r[1] - p[1]) * v[0]) / d
                return (p[0] + u[0] * t, p[1] + u[1] * t), f"where grid lines {l1['name']} and {l2['name']} cross"
    return (plan.on[0], plan.on[3]), "the lower left corner of this plan" + ("" if g["status"] == "proven" else ". No grid line of this floor could be proven")


#: a sleeve that stands where no plan draws it is on a layer that says so
SUGGESTED = "-SUGGESTED-NOT-ON-PLANS"


#: the architect's own plan under a floor whose walls were not read: a layer that can be turned off and is not to be measured
ORIENT = "ARCHITECT-PLAN-ORIENTATION-ONLY"


def dxf(doc: dict, meta: Optional[dict] = None, under: Optional[Dict[str, bytes]] = None) -> bytes:
    """One floor. A floor without a plan gives a file that says so. `under`: the kept lines that may lie under it (plan_sleeve_store.under_ids)."""
    f = _File()
    f.layer("DRAFT-NOTE", RED)
    meta = meta or {}
    head = [f"{DRAFT}. Do not build from this drawing.", *([f"{H.sketch_words(doc)}."] if H.sketch_words(doc) else []), *([f"SUGGESTED SPREAD OF RISER PIPES, {SP.MARK}"] if SP.done(doc) else []), f"{meta.get('project') or 'Project'}   {H.title_of(doc)}   {meta.get('date') or ''}"]
    made = H.plan_alone(doc, under)
    if made is None:
        why = doc.get("reason") or "no plan of this floor could be used"
        from lib.plan_sleeve_pdf import wrap
        lines = head + [ln for t in (f"No sleeve plan of this floor can be drawn: {why}", *(x["text"] for x in LA.of(doc)), *AS.text_lines(doc)) for ln in wrap(t, 1.0, 50.0)]      # what the sheet says of electric and of the risers people put through here
        for i, t in enumerate(lines):
            f.text("DRAFT-NOTE", (0.0, -14.0 * i), 8.0, t)
        return f.bytes((0.0, -14.0 * len(lines)), (600.0, 20.0))
    plan, notes = made
    head += [x["text"] for x in LA.of(doc)]
    k = plan.ppi
    (ox, oy), zero = _zero(plan)

    def at(p) -> Tuple[float, float]:
        return (p[0] - ox) / k, (oy - p[1]) / k

    def on(p):
        return at(plan.at(p))
    if plan.arch_words:
        x0, y0, x1, y1 = plan.on
        for r in U.inside([r + np.array([plan.dx, plan.dy]) for r in plan.arch or ()], (x0 - 34, y0 - 34, x1 + 34, y1 + 34)):
            f.path(f.layer(ORIENT, 9), [at(p) for p in r.tolist()])
        head.append(plan.arch_words + (" It is a scan, so it is in the PDF alone." if plan.arch_picture else " They are in the PDF alone." if plan.rooms and not plan.arch else ""))
    for m in doc["frame_members"]:
        name = f.layer("STRUCTURE-" + ("UNDER-THIS-SLAB-" if m.get("under") else "") + str(m["kind"]).upper().replace("_", "-"), 8, "DASHED" if "beam" in m["kind"] or m.get("under") else "CONTINUOUS")
        f.ring(name, [on(p) for p in m["polygon_pt"]])
    for o in doc["openings"]:
        f.ring(f.layer("STRUCTURE-OPENING", 9, "DASHED"), [on(p) for p in o["polygon_pt"]])
    f.layer("GRID", 7, "CENTER")
    f.layer("GRID-NAMES", 7)
    for ln, p, q, u in plan.grid_ends():
        f.line("GRID", at(p), at(q))
        r, words = plan.bubble(ln["name"])
        for e, way in ((p, -1), (q, 1)):
            c = at((e[0] + way * u[0] * r, e[1] + way * u[1] * r))
            f.circle("GRID-NAMES", c, r / k)
            for t, size, down in words if len(words) > 1 else ((ln["name"], 9.0 / 0.7, 4.4),):
                f.text("GRID-NAMES", (c[0], c[1] - down / k), 0.7 * size / k, t, side=1)
    g = doc["grids"]
    if g["status"] == "proven" and g.get("datum"):
        x0, y0, x1, y1 = plan.on
        f.line("GRID", (0.0, 0.0), ((x1 - ox) / k, 0.0))
        f.line("GRID", (0.0, 0.0), (0.0, (oy - (y0 if g["datum"].get("y_up") else y1)) / k))
        for (a, b), name in plan.datum_lines(g["datum"]):
            f.line("GRID", at(a), at(b))
            low = at(b) if name.startswith("X") else at(a)
            f.text("GRID-NAMES", (low[0], low[1] - 9 / k) if name.startswith("X") else (low[0] - 4 / k, low[1]), 6 / k, name, side=1 if name.startswith("X") else 2)
        f.circle("GRID-NAMES", (0.0, 0.0), 8 / k)
        f.text("GRID-NAMES", (-10 / k, -16 / k), 6 / k, "X 0'-0\"  Y 0'-0\"", side=2)
    for s in doc["sleeves"]:
        name = f.layer(sleeve_layer(s["service"]) + (SUGGESTED if s.get("moved") else ""), _COLOUR.get(s["service"], 7))
        if s.get("moved"):                                 # where the plan draws the pipe, and the step from there
            was = f.layer("PLUMBING-PLAN-PLACE-OF-MOVED-SLEEVE", 9, "DASHED")
            f.circle(was, on(s["plan_at_pt"]), s["hole"]["d_in"] / 2, None, "DASHED")
            f.line(was, on(s["plan_at_pt"]), on(s["at_pt"]))
        c = RED if H.is_red(s) else None
        x, y = on(s["at_pt"])
        d, p = s["hole"].get("d_in"), s["pipe_size"].get("inches")
        r = (d or p or 0.0) / 2
        if r:
            f.circle(name, (x, y), r, c, None if d else "DASHED")
        else:
            r = 3.0 / k
            f.ring(name, [(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)])
        r += 1.5
        f.line(name, (x - r, y), (x + r, y), c)
        f.line(name, (x, y - r), (x, y + r), c)
    for s in DS.things(doc):                               # ducts and risers, each on a layer of its own
        layer, colour = DS.LAYER[s["kind"]]
        name = f.layer(layer if s["sure"] else layer + "-SIZE-TO-CONFIRM", colour, "CONTINUOUS" if s["sure"] else "DASHED")
        x, y = on(s["at_pt"])
        q = [(x + a / k, y - b / k) for a, b in s["rel"]]
        f.ring(name, q)
        n = len(q)
        f.line(name, q[0], q[n // 2], RED if H.is_red(s) else None)
        f.line(name, q[n // 4], q[3 * n // 4], RED if H.is_red(s) else None)
    AS.dxf(f, doc, on, k, H.is_red)                        # electric and what else a person placed
    for n in doc["not_placed"]:                            # the marks that could not be read: a "?" at each, as on the sheet
        if n.get("mark") and n.get("at_pt"):
            name = f.layer("PLUMBING-MARK-NOT-READ", 9)
            x, y = on(n["at_pt"])
            f.circle(name, (x, y), 5.0 / k)
            f.text(name, (x, y - 2.4 / k), 5.6 / k, "?", side=1)
    O.dxf(f, doc, notes, on, at, k)
    DP.dxf(f, doc, notes, on, at, k)
    trade = {s["no"]: _TRADE_OF.get(s["kind"]) or AS.LOOK[s["kind"]][2] if "rel" in s else "PLUMBING" for s in H._all(doc)}
    for s, x, foot, _w, p, e in notes["tags"]:             # the writing of each trade on a layer of its own: a trade is put out of sight with all it says
        c, name = RED if H.is_red(s) else None, f.layer(trade[s["no"]] + "-TAGS", 7)
        f.line(name, at(p), at(e), c)
        f.text(name, at((x, foot)), 0.70 * H.S_TAG / k, f"{s['no']}  {H.tag_words(s)}" + (f"  [{', '.join(map(str, s['trouble']))}]" if s["trouble"] else "") + (f"  SUGGESTED, moved {s['moved']['text']}" if s.get("moved") else ""), colour=c)
    for d in notes["dims"]:
        name = f.layer(trade[d["of"][0]] + "-DIMENSIONS", 7)
        run = [d["a"], d["b"]] if d["kind"] == "line" else d["line"]
        for a, b in zip(run, run[1:]):
            f.line(name, at(a), at(b))
        if d["kind"] == "line":
            f.line(name, at(d["ext"][0]), at(d["ext"][1]))
            for e in (d["a"], d["b"]):
                c, t = at(e), math.radians(d["angle"] + 45)
                f.line(name, (c[0] - 2 * math.cos(t), c[1] - 2 * math.sin(t)), (c[0] + 2 * math.cos(t), c[1] + 2 * math.sin(t)))
        f.text(name, at(d["foot"]), 0.70 * H.S_DIM / k, d["text"], angle=d["angle"], side=1 if d["kind"] == "line" else 2 if d["back"] else 0)
    x0, y0 = at((plan.on[0] - H.AROUND, plan.on[1] - H.AROUND))
    x1, y1 = at((plan.on[2] + H.AROUND, plan.on[3] + H.AROUND))
    high = 9.0 / k
    say = head + [H.clear_words(doc)[0], *H.not_held(doc), *(f"{x['sheet']} says of openings: \"{x['text']}\"" for x in doc.get("opening_notes") or ()), *(f"TO CONFIRM, sleeve{'s' if len(nos) > 1 else ''} {', '.join(map(str, nos))}: {t}." for nos, t in H.doubts(doc)),
                  *(f"TO CONFIRM, {DS.nos(nos)}: {t}." for nos, t in DS.confirms(doc)),
                  *DP.text_lines(doc),
                  *AS.text_lines(doc),
                  f"One unit is one inch. The zero is {zero}.", *H.note_lines(doc, "the PDF sheet, under NOT PLACED,"), "Sheets used: " + ", ".join(dict.fromkeys(
        [str(doc["frame"].get("a_sheet"))] + [str(s["sheet_number"]) for s in doc["sheets_used"] if s["lineup"].get("usable")] + [str(s["sheet"]) for s in (doc.get("duct_info") or {}).get("sheets") or () if s["used"]])) + ".", "Size of the holes: " + H.rule_words(doc["hole_rule"]), *O.text_lines(doc)]
    f.text("DRAFT-NOTE", (x0, y0 + 2 * high), 2 * high, DRAFT + (f"   SUGGESTED SPREAD, {SP.MARK.split(', ')[1]}" if SP.done(doc) else ""))
    from lib.plan_sleeve_pdf import wrap
    rows = [(ln, "DRAFT-NOTE") for t in say for ln in wrap(t, 1.0, 100.0 * 0.5)]
    trouble = doc["trouble"]
    rows += [("", None), ("ENGINEER MUST DECIDE. The number in [ ] beside a hole is the line here.", "ENGINEER-MUST-DECIDE")] if trouble else []
    f.layer("ENGINEER-MUST-DECIDE", RED)
    rows += [(ln if i else f"{t['no']}.  {ln}", "ENGINEER-MUST-DECIDE") for t in trouble for i, ln in enumerate(wrap(t["text"], 1.0, 50.0))]
    for i, (t, layer) in enumerate(rows):
        if t:
            f.text(layer, (x1 + 2 * high, y0 - 1.7 * high * i), high * 0.8, t)
    lo = (x0, min(y1, y0 - 1.7 * high * len(rows)))
    return f.bytes(lo, (x1 + 2 * high + 55 * high, y0 + 4 * high))


__all__ = ["dxf", "sleeve_layer"]
