"""TWO THINGS THE READER OF ROUND TAGS DOES NOT SEE on a plumbing plan, each with a pipe behind it:

  OPEN RINGS   a pipe seen end-on that the drafter trimmed where another pipe runs into it: three quarters of a circle. On a sheet whose strokes carry
               no layer names only closed circles are taken for pipes (lib.plan_stacks.Sheet), so such a pipe was on no list at all.
  BOXED TAGS   a riser's name in two boxes, one on the other, letters over number, where other offices draw a cut circle. Its line and arrow lead to
               the pipe and its note stands beside it, as with the round tag.

An arc is most often a letter (S, 3, 0) or a fitting. It is a pipe only when it is drawn in the pen of this sheet's pipes, is as large as pipes that are
already read there (at least MIN_ALIKE of them), and another line of that pen runs into it through the gap, or the arrow of a tag points at it.

Page in, plain data out. Nothing here knows a project."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_sizes as Z
from lib import plan_stacks as PS

#: how near an open ring's radius is to that of the pipes already read, and how many of those there must be
SAME_R, MIN_ALIKE = 0.04, 3
#: a pen is the pipes' pen within this
SAME_PEN_PT = 0.03
#: a tag's box: its sides, in points
BOX_MIN_PT, BOX_MAX_PT = 7.0, 48.0
#: the most bends of a tag's line
MOST_BENDS = 12
#: letters that name a riser in a tag, beside those lib.plan_stacks knows (leaders and drains)
RISER_LETTERS = set(PS.TAG_SYSTEM) | {"L", "RL", "RWL", "SL", "SD", "LDR", "RD", "OD"}
_LETTERS, _NUMBER = re.compile(r"^[A-Z]{1,4}$"), re.compile(r"^\d{1,3}[A-Z]?$")
OPEN_WHY = "the circle is drawn open, trimmed by the pipe that runs into it, and no tag the app can follow leads to it"


def _enters(ring: dict, segs: np.ndarray) -> bool:
    """Whether a line comes into the ring through its gap."""
    if not len(segs):
        return False
    c, r = np.array([ring["x"], ring["y"]]), ring["r"]
    a, b = segs[:, :2] - c, segs[:, 2:] - c
    u = b - a
    t = np.clip(-(a * u).sum(1) / np.maximum((u * u).sum(1), 1e-9), 0, 1)
    for k in np.nonzero(np.hypot(*(a + u * t[:, None]).T) <= 1.15 * r)[0]:
        for e, f in ((a[k], b[k]), (b[k], a[k])):
            if math.hypot(*f) < 2 * r:
                continue
            d = f - e
            A, B, C = d @ d, 2 * (e @ d), e @ e - r * r
            D = B * B - 4 * A * C
            if D < 0 or not 0 <= (-B + math.sqrt(D)) / (2 * A) <= 1:
                continue
            p = e + d * ((-B + math.sqrt(D)) / (2 * A))
            g = math.atan2(p[1], p[0])
            if not any(lo - 0.03 <= g + z <= hi + 0.03 for lo, hi in ring["intervals"] for z in (0, 2 * math.pi, -2 * math.pi)):
                return True
    return False


def open_rings(page, sheet, radii: Sequence[float], pens: Sequence[Tuple[str, Any]], at: Sequence[Tuple[float, float]] = ()) -> List[Dict[str, Any]]:
    """Every open ring of the pipes' pen and size on a layerless sheet, `sure` when a line runs into its gap. `at`: where a pipe is read already."""
    sizes = [q for q in set(radii) if sum(abs(v - q) <= 0.02 * q for v in radii) >= MIN_ALIKE]
    if not sheet.layerless or not sizes or not pens:
        return []
    mine = lambda d: any(PS.ink_key(d) == ink and (w is None or d.get("width") is not None and abs(float(d["width"]) - float(w)) <= SAME_PEN_PT) for ink, w in pens)
    most, arcs, segs = 2.2 * max(sizes), [], []
    for pid, d in enumerate(page.drawings):
        if d.get("filled") or d["rect"][0] >= sheet.edge or not mine(d):
            continue
        for it in d["items"]:
            if it[0] == "l" and math.dist(it[1], it[2]) > 2 * min(sizes):
                segs.append((*it[1], *it[2]))
        if min(d["rect"][2] - d["rect"][0], d["rect"][3] - d["rect"][1]) <= most and PS.ring_of(d) is None:
            arcs += [dict(a, layer=PS.ink_key(d), width=d.get("width"), pid=pid) for a in PS.arcs_of(d) if any(abs(a["r"] - q) <= 2 * SAME_R * q for q in sizes)]
    segs, out = np.array(segs, float).reshape(-1, 4), []
    for g in PS.pipe_rounds(arcs):
        if g["closed"] or not any(abs(g["r"] - q) <= SAME_R * q for q in sizes) or any(math.dist((g["x"], g["y"]), p) <= g["r"] for p in at):
            continue
        parts = [a for a in arcs if math.dist((a["x"], a["y"]), (g["x"], g["y"])) <= max(PS.SAME_CENTRE_PT, 0.1 * g["r"]) + 1e-6]
        g = {"x": round(g["x"], 2), "y": round(g["y"], 2), "r": round(g["r"], 2), "layer": g["layer"], "width": parts[0]["width"] if parts else None,
             "intervals": [iv for a in parts for iv in a["intervals"]], "closed": False, "system": None, "symbol": True, "pid": parts[0]["pid"] if parts else None}
        out.append(dict(g, sure=_enters(g, segs)))
    return out


# ── a tag of two boxes ─────────────────────────────────────────────────────

def _box_of(d: dict) -> Optional[Tuple[float, float, float, float]]:
    """The box, when the path is one upright rectangle of a tag's size."""
    r, its = d["rect"], d.get("items") or ()
    if d.get("filled") or not (BOX_MIN_PT <= r[2] - r[0] <= BOX_MAX_PT and BOX_MIN_PT <= r[3] - r[1] <= BOX_MAX_PT):
        return None
    if len(its) == 1 and its[0][0] == "re":
        return tuple(r)
    if len(its) not in (4, 5) or any(it[0] != "l" for it in its):
        return None
    sides = set()
    for _l, p, q in ((it[0], it[1], it[2]) for it in its):
        if math.dist(p, q) <= PS.JOIN_PT:
            continue
        for k, v in enumerate(r):
            i = k % 2
            if abs(p[i] - v) <= PS.JOIN_PT and abs(q[i] - v) <= PS.JOIN_PT and abs(p[1 - i] - q[1 - i]) >= 0.95 * (r[3 - i] - r[1 - i]):
                sides.add(k)
                break
        else:
            return None
    return tuple(r) if len(sides) == 4 else None


def box_tags(page, sheet) -> List[Dict[str, Any]]:
    """Every pair of like boxes one on the other with lettering in both: {"x", "y", "box", "layer", "name" | None}."""
    from lib import plan_stroke_text as T
    boxes = []
    for pid, d in enumerate(page.drawings):
        layer = PS.ink_key(d) if sheet.layerless else d.get("layer") or ""
        if d["rect"][0] >= sheet.edge or not PS.is_own_layer(layer):
            continue
        b = _box_of(d)
        if b and not any(o[1] == layer and max(abs(p - q) for p, q in zip(o[0], b)) <= PS.JOIN_PT for o in boxes):
            boxes.append((b, layer, pid))
    over = {}
    for i, (a, la, _p) in enumerate(boxes):
        for j, (b, lb, _q) in enumerate(boxes):
            if i != j and la == lb and abs(a[3] - b[1]) <= PS.JOIN_PT and abs(a[0] - b[0]) <= PS.JOIN_PT and abs(a[2] - b[2]) <= PS.JOIN_PT:
                over.setdefault(i, []).append(j)
    under = [j for js in over.values() for j in js]
    out = []
    for i, js in over.items():
        if len(js) != 1 or i in under or js[0] in over:             # three boxes and more on each other are a table
            continue
        (a, layer, p), (b, _l, q) = boxes[i], boxes[js[0]]
        text = []
        for x0, y0, x1, y1 in (a, b):
            inside = [pl for k in sheet.strokes_within((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) / 2) for pl, _la, pid in [sheet.strokes[k]]
                      if pid not in (p, q) and pl and all(x0 < v[0] < x1 and y0 < v[1] < y1 for v in pl)]
            if inside:
                try:
                    text.append("".join(T.read_block(inside)).replace(" ", "").upper())
                except Exception:                                    # lettering that cannot be read is a tag without a name
                    text.append("?")
            else:
                words = [str(w[0]) for w in page.directed_word_boxes if x0 < (w[1] + w[3]) / 2 < x1 and y0 < (w[2] + w[4]) / 2 < y1]
                text.append("".join(words).upper())
        if not all(text):
            continue
        name = "-".join(text) if _LETTERS.match(text[0]) and _NUMBER.match(text[1]) else None
        out.append({"x": (a[0] + a[2]) / 2, "y": a[3], "box": (a[0], a[1], a[2], b[3]), "layer": layer, "name": name, "letters": text[0] if name else None,
                    "number": text[1] if name else None, "pids": (p, q)})
    return out


def _on_rim(p, box) -> bool:
    x0, y0, x1, y1 = box
    return PS._point_seg(p, (x0, y0), (x1, y0)) <= PS.JOIN_PT or PS._point_seg(p, (x0, y1), (x1, y1)) <= PS.JOIN_PT or \
        PS._point_seg(p, (x0, y0), (x0, y1)) <= PS.JOIN_PT or PS._point_seg(p, (x1, y0), (x1, y1)) <= PS.JOIN_PT


def leaders(sheet, tag: dict) -> List[Dict[str, Any]]:
    """The lines that leave the tag's boxes and end in an arrowhead. A line that forks, or meets another, is not followed."""
    x0, y0, x1, y1 = tag["box"]
    out_of = lambda p: not (x0 - PS.JOIN_PT <= p[0] <= x1 + PS.JOIN_PT and y0 - PS.JOIN_PT <= p[1] <= y1 + PS.JOIN_PT)
    segs = [(k, a, b) for k, (a, b, la) in enumerate(sheet.segs) if la == tag["layer"] and k not in sheet.arrow_segs]
    out = []
    for k, a, b in segs:
        for p, e in ((a, b), (b, a)):
            if not (_on_rim(p, tag["box"]) and out_of(e)):
                continue
            path, used = [p, e], {k}
            for _ in range(MOST_BENDS):
                head = PS.arrowhead_at(sheet, e, tag["layer"])
                if head:
                    out.append({"path": path + [head["tip"]], "tip": head["tip"], "dir": head["dir"], "arrow_len": head["length"], "layer": tag["layer"]})
                    break
                on = [(j, s if PS._near(q, e) else q) for j, q, s in segs if j not in used and (PS._near(q, e) or PS._near(s, e))]
                if len(on) != 1:
                    break
                used.add(on[0][0])
                e = on[0][1]
                path.append(e)
    return out


def _note(sheet, tag: dict, tags: Sequence[dict], paths: Sequence[Sequence[Tuple[float, float]]]) -> Optional[Dict[str, List[str]]]:
    """{side: [line, ...]} beside the boxes, level with them."""
    x0, y0, x1, y1 = tag["box"]
    line = [p for path in paths for p in path]
    out: Dict[str, List] = {"left": [], "right": []}
    for pl, layer, pid in sheet.strokes:
        if not pl or PS.PIPE_LAYER.search(layer) or not all(y0 - 1 <= p[1] <= y1 + 1 for p in pl) or any(pid in t["pids"] for t in tags):
            continue
        if len(pl) == 2 and any(PS._near(p, q) for p in pl for q in line) or any(all(t["box"][0] <= p[0] <= t["box"][2] and t["box"][1] <= p[1] <= t["box"][3] for p in pl) for t in tags):
            continue
        if all(x1 < p[0] <= x1 + PS.NOTE_REACH_PT for p in pl):
            out["right"].append(pl)
        elif all(x0 - PS.NOTE_REACH_PT <= p[0] < x0 for p in pl):
            out["left"].append(pl)
    return PS._note_by_strokes(out, tag["x"], (x1 - x0) / 2)


def read(page, symbols: Dict[str, Any], stacks: Sequence[dict], place=None) -> Dict[str, List[dict]]:
    """{"stacks": rows like lib.plan_stacks makes for a round tag, "unread": open rings no tag leads to, "tags_lost": boxed riser tags whose line was not
    followed}. `symbols`: this sheet's stored row of marks; `stacks`: its stored riser rows; `place(x, y)`: the point on the architect's page, or None."""
    from lib.plan_sheet_edge import within
    page = within(page)
    sheet = PS.Sheet(page)
    here = lambda x, y: None if place is None else [round(float(v), 2) for v in place(x, y)]
    have = [(s["stack_at"][0], s["stack_at"][1]) for s in stacks if s.get("stack_at")]
    known = [u for k in ("symbols", "unread") for u in symbols.get(k) or () if u.get("x") is not None]
    radii = [float(s["stack_radius_pt"]) for s in stacks if s.get("stack_radius_pt")] + [float(u["r"]) for u in known if u.get("r")]
    rings = open_rings(page, sheet, radii, [tuple(p) for p in symbols.get("pen") or ()], have + [(u["x"], u["y"]) for u in known])
    base = {k: symbols[k] for k in ("track", "plumbing_sheet", "plumbing_page_id", "plumbing_file", "plumbing_page", "a_sheet", "arch_page_id", "registration", "level", "typical",
                                    "typical_floors", "sheet_title", "placement_refused") if k in symbols}
    out: Dict[str, List[dict]] = {"stacks": [], "unread": [], "tags_lost": []}
    tags, named = box_tags(page, sheet), []
    pipes = PS.pipe_circles(sheet) + rings
    for t in tags:
        ways = leaders(sheet, t)
        note = _note(sheet, t, tags, [w["path"] for w in ways])
        lines = {side: Z.note_lines({"note_strokes": {side: ls}, "boxed": True}) for side, ls in (note or {}).items()}
        if any(lines.values()):                                      # what stands on the far side and says nothing of a pipe is no note of this tag
            note = {side: note[side] for side, got in lines.items() if got}
        said = [p for got in lines.values() for p in got]
        got = [(w, PS.stack_at(w, pipes)[0]) for w in ways]
        got = [(w, s) for w, s in got if s and not any(math.dist((s["x"], s["y"]), p) <= PS.SAME_CENTRE_PT + 0.1 for p in have)]
        services = {p["service"] for p in said if p["service"]}
        system = PS.TAG_SYSTEM.get(t["letters"] or "") or (next(iter(services)) if len(services) == 1 else None)
        if not (system or t["letters"] in RISER_LETTERS or said):
            continue                                                 # a box of something else: a heater, a key note
        for w, s in got:
            have.append((s["x"], s["y"]))
            named.append((s["x"], s["y"]))
            out["stacks"].append({**base, "record_type": "stack", "boxed": True, "tag_id": t["name"], "tag_letter": t["letters"], "tag_number": t["number"], "tag_at": [round(t["x"], 2), round(t["y"], 2)],
                                  "tag_system": system, "note_strokes": note, "stack_at": [round(s["x"], 2), round(s["y"], 2)], "stack_radius_pt": round(s["r"], 2), "pipe_layers": s["layers"],
                                  "pipe_systems": s["systems"], "pipe_drawn": s["drawn"], "leader_tip": [round(v, 2) for v in w["tip"]], "status": "located", "row_index": None,
                                  "at_arch": here(s["x"], s["y"])})
        if not got and not any(PS.stack_at(w, pipes)[0] for w in ways):
            out["tags_lost"].append({"x": round(t["x"], 2), "y": round(t["y"], 2), "text": t["name"], "system": system, "at_arch": None,
                                     "why": "the line from it could not be followed to a pipe"})
    out["unread"] = [{"x": g["x"], "y": g["y"], "r": g["r"], "why": OPEN_WHY, "at_arch": here(g["x"], g["y"])} for g in rings
                     if g["sure"] and not any(math.dist((g["x"], g["y"]), p) <= PS.SAME_CENTRE_PT + 0.1 for p in named)]
    return out


def joined(plumbing: Sequence[dict], more: Optional[Dict[str, Dict[str, List[dict]]]]) -> List[dict]:
    """The stored rows with what `read` found on each page ({plumbing_page_id: ...}); the stored rows themselves are not changed."""
    if not more:
        return list(plumbing)
    out, done = [], set()
    for r in plumbing:
        pid = str(r.get("plumbing_page_id"))
        got = more.get(pid)
        if r.get("record_type") == "pipe_symbols" and got and pid not in done:
            done.add(pid)
            lost = r.get("tags_lost")
            r = dict(r, unread=list(r.get("unread") or ()) + got["unread"], tags_lost=(list(lost) if isinstance(lost, (list, tuple)) else []) + got["tags_lost"])
            out += got["stacks"]
        out.append(r)
    return out


__all__ = ["open_rings", "box_tags", "leaders", "read", "joined"]
