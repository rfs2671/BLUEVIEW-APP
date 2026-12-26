"""PIPE RUNS ON A SHEET WITH NO LAYER NAMES (lane CLASH_PIPES, 2026-12-21).

Baily's P-301 draws its horizontal pipe as heavy black lines labelled in real text
("CW (CLG.)", "S (CLG.)", "ST (CLG.)", "G (CLG.)") across the parking level. The sheet
has no layer names, so `Sheet.pipe_segs` (which keys on P-Pipe-* layers) stored none of
it. This module reads those runs from the ink:

  * the PEN: a pipe is drawn with the pen of the sheet's own pipe circles
    (Sheet.symbols; Baily 1.86pt), in their ink. Leaders, the grey underlay, tag
    rings and lettering are other pens or other inks and never enter.
  * a PIECE is one straight line (or curve) of that pen; a closed outline (the
    detention tank, a drain square) is not a pipe and is dropped; so is any run
    shorter than MIN_RUN_PT (a valve, a hanger, a symbol).
  * a RUN is pieces joined end to end: ends that meet at a bend (exactly two ends,
    nothing else passing through the joint) and DASH-DOT pieces of one straight
    line (gap no longer than the longer dash, same line within a pen width).
    A joint of three or more pipes ends a run: a branch may carry another system.
  * a LABEL is a system word (CW, S, ST, G ...) beside a parenthesised qualifier word
    "(CLG.)", both real text. It names the run whose line lies nearest its text,
    within LABEL_REACH_PT, and only when that run is clearly nearer than every
    other run. A label between two runs is attached to neither - unless one of the
    two is already proven another system by a label of its own: a run has one system.
  * the SYSTEM of a run is taken from its labels ONLY; two labels naming different
    systems on one run leave it null; a run with no label has system null with the
    reason. Only runs of a CONNECTED group of pipes that holds a labelled run are
    stored (a pipe that touches no labelled pipe is not read).

Nothing here runs on a sheet that has layer names: the caller gates on
`sheet.layerless`.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: pieces end on the same joint when their ends are within this (about one pen width)
JOIN_PT = 1.5
#: a dash-dot gap bridged: at most this, and never more than the longer dash
GAP_MAX_PT = 40.0
GAP_LINE_PT = 1.0            # the two dashes lie on one line within this (lateral)
GAP_ANGLE_COS = math.cos(math.radians(2.0))
#: a run shorter than this is a symbol, not a pipe
MIN_RUN_PT = 30.0
#: a label names the run whose line passes this close to its text
LABEL_REACH_PT = 12.0
#: and that run is at least this much nearer than the next other run
LABEL_RATIO = 1.5
#: the system word and its qualifier lie this close (centre to centre)
LABEL_PAIR_PT = 18.0
#: the system word and qualifier share a line (or, rotated, a column) within this
LABEL_LINE_PT = 3.5

_QUALIFIER = re.compile(r"^\([A-Z]{2,5}\.?\)$")
SYSTEM_WORDS = {"CW": "cold water", "HW": "hot water", "HWR": "hot water return",
                "S": "sanitary", "V": "vent", "ST": "storm", "G": "gas"}


def _seg_dist(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _poly_dist(p, pts) -> float:
    return min(_seg_dist(p, pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _flatten(it, n: int = 8) -> List[Tuple[float, float]]:
    if it[0] == "l":
        return [tuple(it[1]), tuple(it[2])]
    p0, c1, c2, p3 = it[1:5]
    out = []
    for k in range(n + 1):
        t = k / n
        out.append(tuple((1 - t) ** 3 * p0[i] + 3 * (1 - t) ** 2 * t * c1[i]
                         + 3 * (1 - t) * t * t * c2[i] + t ** 3 * p3[i] for i in (0, 1)))
    return out


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def read_labels(words: Sequence[Tuple[str, float, float]]) -> List[Dict[str, Any]]:
    """[{system, system_word, text, x, y}]: each "(CLG.)"-style qualifier word with the ONE
    system word beside it on its line (or, rotated text, its column). A qualifier with no
    such word, or two different ones, is not a label."""
    out = []
    quals = [w for w in words if _QUALIFIER.match(str(w[0]).strip())]
    sysw = [w for w in words if str(w[0]).strip() in SYSTEM_WORDS]
    for q in quals:
        cand = []
        for s in sysw:
            dx, dy = s[1] - q[1], s[2] - q[2]
            if math.hypot(dx, dy) > LABEL_PAIR_PT:
                continue
            if abs(dy) <= LABEL_LINE_PT or abs(dx) <= LABEL_LINE_PT:
                cand.append(s)
        names = {c[0].strip() for c in cand}
        if len(names) != 1:
            continue
        s = cand[0]
        out.append({"system": SYSTEM_WORDS[s[0].strip()], "system_word": s[0].strip(),
                    "text": f"{s[0].strip()} {q[0].strip()}",
                    "x": (s[1] + q[1]) / 2, "y": (s[2] + q[2]) / 2})
    return out


def _pieces(drawings, ink, pen, ring_of, edge) -> List[Dict[str, Any]]:
    out = []
    for d in drawings:
        if d.get("filled") or abs((d.get("width") or 0) - pen) > 0.05:
            continue
        if d["rect"][0] >= edge:
            continue
        from lib.plan_stacks import ink_key
        if ink_key(d) != ink:
            continue
        if ring_of(d) is not None:                       # a pipe seen end-on, not a run
            continue
        its = d["items"]
        # a closed outline drawn as ONE shape (a drain square, the tank) is no pipe
        if len(its) >= 3 and its[0][0] == "l" and its[-1][0] == "l" \
                and math.dist(its[0][1], its[-1][2]) <= JOIN_PT:
            continue
        for it in its:
            if it[0] not in ("l", "c"):
                continue
            pts = _flatten(it)
            ln = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
            if ln <= 0:
                continue
            out.append({"pts": pts, "a": pts[0], "b": pts[-1], "len": ln, "kind": it[0]})
    return out


def pipe_runs(drawings: Sequence[dict], words: Sequence[Tuple[str, float, float]],
              symbols: Sequence[dict], edge: float) -> Dict[str, Any]:
    """{"runs": [...], "segs": [(a, b, layer)], "curves": [(pts, layer)], "why": str|None}.

    `segs`/`curves` use the layer string "run:<system>#<k>" (layer_system reads the system
    after "run:", empty for none) so the existing pipe_segment_row formats them; `runs[k]`
    carries that run's reason."""
    from lib.plan_stacks import ring_of
    if not symbols:
        return {"runs": [], "segs": [], "curves": [], "why": "the sheet draws no pipe circle, so no pen to read pipes by"}
    pen_of = Counter((s["layer"], round(s.get("width") or 0, 2)) for s in symbols)
    (ink, pen), _n = pen_of.most_common(1)[0]
    pcs = _pieces(drawings, ink, pen, ring_of, edge)
    n = len(pcs)
    if not n:
        return {"runs": [], "segs": [], "curves": [], "why": "no line in the pipe pen"}
    labels = read_labels(words)

    # ── joints: which piece ends meet which ────────────────────────────────
    ends = [(i, e) for i, p in enumerate(pcs) for e in (0, 1)]
    cell = 4.0
    grid: Dict[Tuple[int, int], List[int]] = defaultdict(list)       # piece index by cell of its bbox
    for i, p in enumerate(pcs):
        xs = [q[0] for q in p["pts"]]
        ys = [q[1] for q in p["pts"]]
        for gx in range(int((min(xs) - JOIN_PT) // cell), int((max(xs) + JOIN_PT) // cell) + 1):
            for gy in range(int((min(ys) - JOIN_PT) // cell), int((max(ys) + JOIN_PT) // cell) + 1):
                grid[(gx, gy)].append(i)

    def near_pieces(pt):
        got = set()
        for gx in (int(pt[0] // cell) - 0, ):
            for gy in (int(pt[1] // cell), ):
                got.update(grid.get((gx, gy), ()))
        return got

    touch_end: Dict[Tuple[int, int], List[Tuple[int, int]]] = defaultdict(list)   # (i,e) -> other ends
    passers: Dict[Tuple[int, int], List[int]] = defaultdict(list)                 # (i,e) -> pieces through
    for (i, e) in ends:
        pt = pcs[i]["a"] if e == 0 else pcs[i]["b"]
        for j in near_pieces(pt):
            if j == i:
                continue
            pj = pcs[j]
            hit_end = False
            for f in (0, 1):
                q = pj["a"] if f == 0 else pj["b"]
                if math.dist(pt, q) <= JOIN_PT:
                    touch_end[(i, e)].append((j, f))
                    hit_end = True
            if not hit_end and _poly_dist(pt, pj["pts"]) <= JOIN_PT:
                passers[(i, e)].append(j)

    chain = _UF(n)
    comp = _UF(n)
    linked = set()                         # piece ends joined into a chain
    for (i, e), others in touch_end.items():
        for j, _f in others:
            comp.union(i, j)
    for (i, e), ps in passers.items():
        for j in ps:
            comp.union(i, j)
    for (i, e), others in touch_end.items():
        if len(others) == 1 and not passers.get((i, e)):
            j, f = others[0]
            # the other end must agree: exactly this one piece and nothing passing through
            if len(touch_end.get((j, f), ())) == 1 and not passers.get((j, f)):
                chain.union(i, j)
                linked.update({(i, e), (j, f)})
    # ── dash-dot: dashes on one straight line, free end to free end ────────
    free = [(i, e) for (i, e) in ends if not touch_end.get((i, e)) and not passers.get((i, e))
            and pcs[i]["kind"] == "l"]
    best: Dict[Tuple[int, int], Tuple[float, Tuple[int, int]]] = {}
    for (i, e) in free:
        a = pcs[i]["a"] if e == 0 else pcs[i]["b"]
        o = pcs[i]["b"] if e == 0 else pcs[i]["a"]
        ux, uy = a[0] - o[0], a[1] - o[1]
        ul = math.hypot(ux, uy)
        ux, uy = ux / ul, uy / ul
        for (j, f) in free:
            if j == i:
                continue
            b = pcs[j]["a"] if f == 0 else pcs[j]["b"]
            g = math.dist(a, b)
            if g <= JOIN_PT or g > min(GAP_MAX_PT, max(pcs[i]["len"], pcs[j]["len"])):
                continue
            vx, vy = (b[0] - a[0]) / g, (b[1] - a[1]) / g
            if ux * vx + uy * vy < GAP_ANGLE_COS:
                continue
            if abs((b[0] - a[0]) * uy - (b[1] - a[1]) * ux) > GAP_LINE_PT:
                continue
            c = pcs[j]["b"] if f == 0 else pcs[j]["a"]
            wx, wy = c[0] - b[0], c[1] - b[1]
            wl = math.hypot(wx, wy)
            if (wx * ux + wy * uy) / wl < GAP_ANGLE_COS:
                continue
            if (i, e) not in best or g < best[(i, e)][0]:
                best[(i, e)] = (g, (j, f))
    for (i, e), (g, (j, f)) in best.items():
        if best.get((j, f), (None, None))[1] == (i, e):        # each is the other's nearest
            chain.union(i, j)
            comp.union(i, j)
            linked.update({(i, e), (j, f)})

    # ── runs ───────────────────────────────────────────────────────────────
    by_run: Dict[int, List[int]] = defaultdict(list)
    for i in range(n):
        by_run[chain.find(i)].append(i)
    runs = []
    for r, idx in by_run.items():
        xs = [q[0] for i in idx for q in pcs[i]["pts"]]
        ys = [q[1] for i in idx for q in pcs[i]["pts"]]
        length = sum(pcs[i]["len"] for i in idx)
        diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
        ends_free = sum(1 for i in idx for e in (0, 1) if (i, e) not in linked)
        closed = len(idx) >= 3 and ends_free == 0
        runs.append({"key": r, "idx": idx, "length": length, "diag": diag, "closed": closed,
                     "comp": comp.find(idx[0])})
    runs = [x for x in runs if not x["closed"] and x["diag"] >= MIN_RUN_PT]
    # (a closed chain of pieces - the tank outline drawn as four lines - and anything
    # smaller than a valve are not pipes)

    # ── labels onto runs ───────────────────────────────────────────────────
    def run_dist(x, lab):
        return min(_poly_dist((lab["x"], lab["y"]), pcs[i]["pts"]) for i in x["idx"])
    lab_to = []
    for lab in labels:
        ds = sorted(((run_dist(x, lab), k) for k, x in enumerate(runs)), key=lambda a: a[0])
        lab_to.append(ds[:3])
    proven: Dict[int, set] = defaultdict(set)
    attached: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    undecided = []
    for lab, ds in zip(labels, lab_to):
        if not ds or ds[0][0] > LABEL_REACH_PT:
            lab["attach"] = None
            lab["why"] = "no pipe run within %.0fpt of the label" % LABEL_REACH_PT
            continue
        if len(ds) == 1 or ds[1][0] > LABEL_REACH_PT or ds[1][0] >= LABEL_RATIO * ds[0][0]:
            attached[ds[0][1]].append(lab)
            proven[ds[0][1]].add(lab["system"])
            lab["attach"] = ds[0][1]
        else:
            undecided.append((lab, [k for d_, k in ds if d_ <= LABEL_REACH_PT
                                    and d_ < LABEL_RATIO * ds[0][0] * 1.0 + 1e-9 or d_ == ds[0][0]]))
    for lab, ks in undecided:
        # a run has ONE system: a candidate already proven another system is not this label's run
        left = [k for k in ks if not proven.get(k) or lab["system"] in proven[k]]
        if len(left) == 1:
            attached[left[0]].append(lab)
            lab["attach"] = left[0]
            lab["via"] = "elimination: the other run(s) beside the label already carry another system"
        else:
            lab["attach"] = None
            lab["why"] = "the label lies between %d runs equally" % len(ks)

    # ── which groups are stored: connected to a labelled run ───────────────
    labelled_comp = {runs[k]["comp"] for k in attached}
    out_runs, segs, curves = [], [], []
    for k, x in enumerate(runs):
        if x["comp"] not in labelled_comp:
            continue
        labs = attached.get(k, [])
        systems = sorted({l["system"] for l in labs})
        if len(systems) == 1:
            system, why = systems[0], "labelled " + ", ".join(sorted({l["text"] for l in labs}))
        elif len(systems) > 1:
            system, why = None, "labels name %s on one run" % " and ".join(systems)
        else:
            joined = sorted({l["text"] for kk in attached for l in attached[kk]
                             if runs[kk]["comp"] == x["comp"]})
            system, why = None, ("no label on this run; it joins labelled pipe (%s) at a "
                                 "junction, and a branch may be another system" % ", ".join(joined))
        rid = len(out_runs)
        layer = f"run:{system or ''}#{rid}"
        for i in x["idx"]:
            p = pcs[i]
            if p["kind"] == "l":
                segs.append((p["a"], p["b"], layer))
            else:
                curves.append((p["pts"], layer))
        xs = [q[0] for i in x["idx"] for q in pcs[i]["pts"]]
        ys = [q[1] for i in x["idx"] for q in pcs[i]["pts"]]
        out_runs.append({"run": rid, "system": system, "system_why": why,
                         "labels": [l["text"] for l in labs], "length_pt": round(x["length"], 1),
                         "pieces": len(x["idx"]), "pen_pt": pen,
                         "bbox": [round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)]})
    return {"runs": out_runs, "segs": segs, "curves": curves, "why": None,
            "labels": len(labels),
            "labels_unattached": [{"text": l["text"], "x": round(l["x"], 1), "y": round(l["y"], 1),
                                   "why": l.get("why")} for l in labels if l.get("attach") is None]}
