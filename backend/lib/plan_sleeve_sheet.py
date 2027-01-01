"""THE SLEEVE SHOP DRAWING OF ONE FLOOR, as sheets: the plan at the architect's own scale over the structure, the grid lines, each sleeve with its tag and
dimensions, what the engineer must decide, the schedule, the notes and the title block.

Made from one `sleeve_floor` document (lib.plan_sleeve_places) and the lines kept by the reading (lib.plan_sleeve_under): no drawing is opened here.

WHAT IT NEVER DOES. It draws the document's sleeves and no others; a pipe that is not placed is listed with its reason. A hole whose size is not known is
drawn as a marker that says so. A floor without proven grid lines gets no dimensions and says why. DRAFT FOR ENGINEER REVIEW stands on every sheet, and
the space for the engineer's stamp is left empty.

Pure: plain data in, a PDF out. The picture on the screen is made from that PDF."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from lib import plan_sleeve_added_sheet as AS
from lib import plan_sleeve_drop_sheet as DP
from lib import plan_sleeve_duct_sheet as DS
from lib import plan_sleeve_engineer as E
from lib import plan_sleeve_outlet_sheet as O
from lib import plan_sleeve_place_text as T
from lib import plan_sleeve_spread as SP
from lib import plan_sleeve_titles as N
from lib import plan_sleeve_under as U
from lib.plan_sheet_pieces import after_its_name
from lib.plan_sleeve_pdf import Page, width, wrap, write
from lib.plan_sleeve_sizes import said
from lib.plan_text import SHEET_LEAD

DRAFT = "DRAFT FOR ENGINEER REVIEW"
#: sheets a print shop has (points, wide first); the smallest that holds the plan at its own scale is used
PAPERS = (("24 x 36 in", 2592.0, 1728.0), ("30 x 42 in", 3024.0, 2160.0), ("36 x 48 in", 3456.0, 2592.0))
EDGE, STRIP, BAND = 26.0, 452.0, 34.0
#: room round the plan for grid bubbles, their dimensions and writing beside the outer walls
AROUND = 104.0
#: the same where no grid line and no dimension is drawn
AROUND_BARE = 28.0
#: the architect's own plan under a floor whose walls were not read: light, and still to be seen on a print
ORIENT = (0.66, 0.68, 0.70)
#: the scales a plan is drawn at, inches of paper to a foot
SCALES = (1 / 16, 3 / 32, 1 / 8, 3 / 16, 1 / 4, 5 / 16, 3 / 8, 1 / 2, 3 / 4, 1.0)
INK, GREY, PALE, PAPER = (0.10, 0.12, 0.15), (0.42, 0.45, 0.49), (0.80, 0.82, 0.84), (1.0, 1.0, 1.0)
RED, GRID = (0.80, 0.05, 0.08), (0.20, 0.23, 0.28)
#: the engineer's own X and Y across the building where no grid line is named: one every DATUM_EVERY_FT feet, paler than a grid line
GRID_FAINT, DATUM_EVERY_FT = (0.54, 0.59, 0.67), 10
#: a column or wall that ends under the slab: it holds the slab and does not go on through this floor
UNDER = (0.45, 0.30, 0.62)
#: letters are 3/32 of an inch high at least, as an engineer's office asks of a sheet that is printed
S_TAG, S_DIM = 9.6, 9.5

#: service: (its letters, the colour of its ring). The letters stand in the tag too: the sheet reads the same printed in black
SERVICES: Dict[str, Tuple[str, Tuple[float, float, float]]] = {
    "sanitary": ("S", (0.47, 0.27, 0.06)), "vent": ("V", (0.05, 0.47, 0.22)), "storm": ("ST", (0.37, 0.18, 0.56)), "cold water": ("CW", (0.05, 0.33, 0.78)),
    "hot water": ("HW", (0.87, 0.42, 0.0)), "hot water return": ("HWR", (0.70, 0.10, 0.54)), "gas": ("G", (0.52, 0.44, 0.0)), "sprinkler": ("SP", (0.0, 0.48, 0.52)),
    "drain": ("FD", (0.28, 0.33, 0.40)), "duct": ("DUCT", (0.35, 0.40, 0.10)),
    **{f"added {k}": (k[0].upper(), v[1]) for k, v in AS.LOOK.items()}}
_SAY = {"drain": "floor drain"}


# ── words ──────────────────────────────────────────────────────────────────

def service_word(service: str) -> str:
    return _SAY.get(service, service)


def service_short(service: str) -> str:
    """The service for a narrow column. A pipe that is one of several: their letters."""
    if not service.startswith("one of "):
        return service_word(service)
    codes = [code_of(x.strip()) for x in service[7:].split(",")]
    return ", ".join(codes[:-1]) + " or " + codes[-1] if len(codes) > 1 else service_word(service)


def code_of(service: str) -> str:
    return SERVICES[service][0] if service in SERVICES else "?"


def colour_of(service: str) -> Tuple[float, float, float]:
    return SERVICES[service][1] if service in SERVICES else (0.25, 0.25, 0.25)


def step_of(tolerance_in: Optional[float]) -> float:
    """A dimension is written no finer than the drawings can be read: to the half inch when they are read to an inch or worse, else to the quarter."""
    return 0.5 if (tolerance_in or 1.0) >= 1.0 else 0.25


def feet(v: float, step: float = 0.25) -> str:
    q = round(abs(v) / step) * step
    ft = int(q // 12)
    rest = q - 12 * ft
    whole = int(rest)
    part = {0.0: "", 0.25: " 1/4", 0.5: " 1/2", 0.75: " 3/4"}[round((rest - whole) * 4) / 4]
    return f"{ft}'-{whole}{part}\""


def dim_words(d: Optional[dict], tolerance_in: Optional[float], datum: Optional[dict], short: bool = False) -> str:
    """One dimension in words, the same on the sheet, in the schedule and in the DXF: 4'-6 1/2" right of 4, or the engineer's own coordinate X 16'-4"."""
    if not d:
        return ""
    v = feet(d["distance_in"], step_of(tolerance_in))
    if datum:
        minus = d["side"] == "left" or d["side"] == ("below" if datum.get("y_up") else "above")
        return f"{d['grid']} {'-' if minus and d['distance_in'] >= 0.25 else ''}{v}"
    if d["distance_in"] < step_of(tolerance_in) / 2:
        return f"on {d['grid']}"
    return f"{v} to {d['grid']}" if short else f"{v} {d['side']}{' of' if d['side'] in ('left', 'right') else ''} {d['grid']}"


def hole_words(s: dict) -> str:
    h = s["hole"]
    if h.get("d_in"):
        return said(h["d_in"])
    if h.get("w_in") and h.get("l_in"):
        return f"{said(h['w_in'])} x {said(h['l_in'])}"
    return "to confirm"


def pipe_words(s: dict) -> str:
    return s["pipe_size"].get("text") or "to confirm"


def tag_words(s: dict) -> str:
    """What stands beside the sleeve's number: its riser, its service when the riser's letters do not say it, its hole, and (?) when something of it is not sure."""
    if s.get("words"):
        return s["words"]
    return _tag_words(s) + (" (?)" if s.get("doubt") else "")


def _tag_words(s: dict) -> str:
    code = code_of(s["service"])
    tag = s.get("tag") or ""
    name = tag if tag and code != "?" and re.match(re.escape(code) + r"\b", tag) else f"{tag} {code}".strip()
    if s["hole"].get("d_in"):
        return f"{name}  {said(s['hole']['d_in'])} hole"
    return f"{name}  {s['pipe_size']['text']} pipe" if s["pipe_size"].get("text") else f"{name}  size to confirm"


KNOWN = {"both_floors": "both plans", "up_dn_note": "note on plan", "drain": "drain mark", "person": "a person"}


def scale_words(ppi: float) -> str:
    v = ppi * 12 / 72                              # inches of paper to a foot
    for n, d in ((1, 16), (3, 32), (1, 8), (3, 16), (1, 4), (5, 16), (3, 8), (1, 2), (3, 4), (1, 1)):
        if abs(v - n / d) < 1e-3:
            return f"{n}/{d}\" = 1'-0\"" if d != 1 else "1\" = 1'-0\""
    return f"{v:.3f}\" = 1'-0\""


_SHORT = {"mezzanine": "MEZZ", "bulkhead": "BULK", "basement": "BSMT"}


def number_of(floor: dict) -> str:
    k = str(floor["key"])
    return "SL-" + (f"{int(k):02d}" if k.isdigit() else _SHORT.get(k.lower(), k.replace("_", " ").upper()))


def in_plain_words(doc: dict) -> dict:
    """The document with the reasons it was given said for somebody who builds: words of the program do not get out. Nothing else is changed."""
    from lib.plan_clash_pages import is_program, plain_reason

    def program(t):
        return is_program(re.sub(r"\b" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?", "", t)) or "pipe circle" in t

    def say(t):
        titled = N.title_refused(t) if t else t                      # a sheet refused for its title is said with the title, whatever else its sentence holds
        if titled != t and not program(titled):
            return titled
        if not t or not program(t):
            return t
        first, *more = re.split(r"\. (?=[A-Z][a-z]* [a-z])", t)      # what the app adds behind the program's own sentence is said as it stands
        return ". ".join([plain_reason(first)] + [x for x in more if not program(x)])
    lead = "the plan could not be lined up with the architect's plan: "

    def reason(t):
        t = str(t)
        if t.startswith(lead):
            return "its plan could not be used: " + re.sub("^" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?: ", "", say(t[len(lead):]))
        return say(t)
    out = dict(doc)
    out["not_placed"] = [dict(n, reason=reason(n["reason"])) for n in doc["not_placed"]]
    out["sheets_used"] = [dict(x, lineup=dict(x["lineup"], why_not=say(x["lineup"].get("why_not")))) for x in doc["sheets_used"]]
    if (doc.get("checked") or {}).get("not_held"):
        def inner(t):
            m = re.fullmatch(r"(.*?: it could not be used \()(.*)(\))", str(t), re.S)
            if not m or not program(m[2]):
                return t
            return m[1] + "; ".join(dict.fromkeys(say(x) for x in m[2].split("; "))) + m[3]
        out["checked"] = dict(doc["checked"], not_held=[inner(t) for t in doc["checked"]["not_held"]])
    why = doc.get("reason")
    for x in doc["sheets_used"]:
        raw = x["lineup"].get("why_not")
        if why and raw and raw in why:
            why = why.replace(raw, re.sub("^" + SHEET_LEAD + r"[A-Z]{1,3}-?\d+(?:\.\d+)?: ", "", say(raw)))
    out["reason"] = say(why) if why else why
    return out


def lacks(doc: dict) -> List[str]:
    """What a drawing with holes on it does not have, in red beside its title: a floor whose ducts are drawn and whose pipes are not must never look like a whole one."""
    bare = "PLUMBING: NOT IN THIS DRAWING. No plumbing plan of this floor was read. The plumber must give the place and size of each hole."
    return [bare] * bool(doc.get("no_plan") and not doc.get("failed")) + list(doc.get("failed") or ())


def title_of(doc: dict) -> str:
    return f"{doc['floor']['label'].upper()} {'' if doc.get('ducts') or doc.get('added') else 'PLUMBING '}SLEEVE PLAN"


def _all(doc: dict) -> List[dict]:
    """Everything that stands on the plan with a number: the pipes' sleeves, then the holes of ducts and risers, then those a person placed."""
    return list(doc["sleeves"]) + DS.things(doc) + AS.things(doc)


# ── what goes into the columns of writing ──────────────────────────────────

class _Block:
    """A heading and rows that may go on in the next column under the same heading."""

    def __init__(self, title: str, rows: List[Tuple[float, Callable]], head: Optional[Tuple[float, Callable]] = None, colour=INK):
        self.title, self.rows, self.head, self.colour = title, rows, head, colour


def _flow(blocks: Sequence[_Block], columns: List[List[float]], new_column: Optional[Callable[[], List[float]]] = None) -> List[_Block]:
    """The blocks into columns [page, x, y, width, bottom], in order; gives back what did not fit."""
    todo = list(blocks)
    k = 0
    while todo:
        b = todo[0]
        if k >= len(columns):
            if new_column is None:
                return todo
            columns.append(new_column())
        c = columns[k]
        page, x, y, w, bottom = c
        top = 17.0 + (b.head[0] if b.head else 0.0)
        first = b.rows[0][0] if b.rows else 0.0
        if y + top + first + min(24.0, sum(r[0] for r in b.rows[1:3])) > bottom:
            k += 1
            continue
        page.text(x, y + 10, b.title, 10.5, b.colour, bold=True)
        page.line([(x, y + 14), (x + w, y + 14)], b.colour, 0.9)
        y += 17.0
        if b.head:
            b.head[1](page, x, y, w)
            y += b.head[0]
        n = 0
        while n < len(b.rows) and y + b.rows[n][0] <= bottom:
            b.rows[n][1](page, x, y, w)
            y += b.rows[n][0]
            n += 1
        c[2] = y + 12.0
        if n < len(b.rows):
            todo[0] = _Block(b.title if b.title.endswith("(continued)") else b.title + " (continued)", b.rows[n:], b.head, b.colour)
            k += 1
        else:
            todo.pop(0)
    return []


#: the sizes the lists are written in, largest first: the largest that lets everything stand on the sheet
LETTERS = (10.6, 9.5)


class _Blank:
    """A page that takes no ink: to see whether a list fits before it is written."""

    def __getattr__(self, _name):
        return lambda *a, **k: None


def _para(text: str, w: float, size: float, lead: str = "", colour=INK, bold: bool = False, gap: float = 2.5) -> List[Tuple[float, Callable]]:
    """One paragraph as a row; `lead`: its number, set out to the left."""
    pad = 2.0 * size if lead else 0.0
    lines = wrap(text, size, w - pad, bold)
    step = size + 2.2

    def ink(page, x, y, _w):
        if lead:
            page.text(x, y + size, lead, size, colour, bold=True)
        for i, ln in enumerate(lines):
            page.text(x + pad, y + size + i * step, ln, size, colour, bold=bold)
    return [(len(lines) * step + gap, ink)] if lines else []


def _triangle(page: Page, x: float, y: float, no: Any, size: float = 10.2):
    """The number of a line of the engineer's list, in a red triangle whose middle is (x, y)."""
    h = size * 0.62
    page.polygon([(x, y - h * 1.12), (x + h * 1.12, y + h * 0.74), (x - h * 1.12, y + h * 0.74)], PAPER, RED, 0.9)
    page.text(x, y + h * 0.55, str(no), size * (0.74 if len(str(no)) < 2 else 0.62), RED, bold=True, anchor="middle")


def _marker(page: Page, s: dict, x: float, y: float, ppi: float, colour=None):
    """A sleeve: a ring as large as the hole is, a cross on its centre. Without a hole size: a broken ring of the pipe's size, or a small square that is to no scale."""
    c = colour or (RED if is_red(s) else colour_of(s["service"]))
    if "each" in s:
        return AS.mark(page, s, x, y, c)
    if "rel" in s:
        return DS.mark(page, s, x, y, c)
    d, p = s["hole"].get("d_in"), s["pipe_size"].get("inches")
    if d:
        r = d / 2 * ppi
        page.circle(x, y, r, tuple(0.82 + 0.18 * v for v in c), c, 1.3)
    elif p:
        r = p / 2 * ppi
        page.circle(x, y, r, PAPER, c, 1.0, (1.6, 1.1))
    else:
        r = 3.0
        page.rect(x - r, y - r, x + r, y + r, PAPER, c, 1.1)
    k = r + 2.4
    page.line([(x - k, y), (x + k, y)], c, 0.45)
    page.line([(x, y - k), (x, y + k)], c, 0.45)


def _radius_pt(s: dict, ppi: float) -> float:
    if "r_pt" in s:
        return s["r_pt"]
    d = s["hole"].get("d_in") or s["pipe_size"].get("inches")
    return d / 2 * ppi if d else 3.0


# ── the plan ───────────────────────────────────────────────────────────────

def walls_unread(doc: dict) -> bool:
    """A floor that shows no column and no wall: nothing says where on it a hole is."""
    return not (doc.get("checked") or {}).get("framing") and not doc["frame_members"]


def _larger(doc: dict, k: float) -> dict:
    """The floor with its places on paper `k` times as large."""
    def grow(v):
        return v * k if isinstance(v, (int, float)) else type(v)(grow(x) for x in v) if isinstance(v, (list, tuple)) else v

    def walk(o, key=""):
        if isinstance(o, dict):
            return {a: walk(b, str(a)) for a, b in o.items()}
        if key == "ppi" or re.search(r"_pts?$", key) and "sheet" not in key and not (o and isinstance(o, (list, tuple)) and isinstance(o[0], dict)):
            return grow(o)
        return [walk(x) for x in o] if isinstance(o, (list, tuple)) and any(isinstance(x, (dict, list, tuple)) for x in o) else o
    return walk(doc)


class _Plan:
    """One floor's plan put on the sheet: `at(p)` takes a point of the architect's sheet to this one, at the same scale. `k`: how much larger than on that sheet
    `doc` has its places (larger())."""

    def __init__(self, doc: dict, under: Dict[str, bytes], k: float = 1.0):
        self.doc, self.ppi, self.k = doc, float(doc["frame"]["ppi"]), k
        self.around = AROUND if k == 1.0 else AROUND_BARE
        self.rooms, self.frame, self.background = self._lines(under)
        self.arch, self.arch_picture, self.arch_words = self._architect(under)
        self.box = self._box()
        self.dx = self.dy = 0.0
        self.stand: Optional[List[tuple]] = None         # where each number stands on the sheet, once asked for

    def _lines(self, under):
        best, frame, note = None, None, None
        for s in self.doc["sheets_used"]:
            data, lu = under.get(str(s.get("page_id"))), s["lineup"]
            if not data or not lu.get("usable"):
                continue
            if s["role"] == "framing" and frame is None:
                frame = (s["sheet_number"], U.placed(data, lu))
            elif s["role"] == "plumbing" and (best is None or len(data) > best[2]):
                best = (s["sheet_number"], lu, len(data), data)
        for s in (self.doc.get("duct_info") or {}).get("sheets") or () if best is None else ():     # no plumbing sheet drew the rooms: a duct or sprinkler plan did
            data = under.get(str(s.get("page_id")))
            if data and s.get("used") and s.get("lineup") and (best is None or len(data) > best[2]):
                best = (s["sheet"], s["lineup"], len(data), data)
        rooms = U.placed(best[3], best[1]) if best else None
        note = {"rooms": best[0] if best else None, "frame": frame[0] if frame else None}
        big = lambda runs: [r * self.k for r in runs] if runs and self.k != 1.0 else runs                                       # noqa: E731
        return big(rooms), big(frame[1]) if frame else None, note

    def _architect(self, under):
        """(the lines of the architect's own plan, or a picture of it, what the sheet says of it) for a floor whose walls no framing plan gave. Shown only where it is
        proven that the holes lie on it: a sheet that draws them is lined up with it, and that sheet's grey copy of the plan, when it has one, lies on the plan's own lines."""
        d, fr = self.doc, self.doc["frame"]
        if not walls_unread(d):
            return None, None, None
        name = f"The architect's plan{' ' + str(fr['a_sheet']) if fr.get('a_sheet') else ''}"
        copy = f"The rooms under the holes are the architect's plan as {self.background['rooms']} draws it, shown for orientation only, not to scale off." if self.rooms else None
        lined = any(s["lineup"].get("usable") for s in d["sheets_used"] if s["role"] == "plumbing") or any(s.get("used") for s in (d.get("duct_info") or {}).get("sheets") or ())
        if not (lined or d.get("added")):                # a hole a person placed was placed on this very plan
            return None, None, f"{name} is not shown under the holes: no sheet that draws them is lined up with it."
        data = under.get(str(fr.get("a_page_id")))
        if not data:
            return None, None, copy or f"{name} is not shown under the holes: it was not kept with this reading. Read the drawings again to have it."
        pic = U.picture(data)
        if pic and lined and not self.rooms:             # it has no lines for the sheet to be lined up with
            return None, None, f"{name} is not shown under the holes: it is a scan, and no sheet that draws them has a copy of it, so where the holes lie on it is not proven."
        lines = None if pic else [r * self.k for r in U.placed(data, None)]
        if self.rooms and not (U.lies_true_on_picture([r / self.k for r in self.rooms], pic) if pic else U.lies_true(self.rooms, lines) if lines else True):
            of, self.rooms, self.background["rooms"] = self.background["rooms"], None, None
            return None, None, f"{name} is not shown under the holes: its lines and the copy of it on {of} do not fall on one another, so where the holes lie on it is not proven."
        return lines, pic, f"{name} is shown for orientation only, not to scale off."

    def _box(self) -> T.Box:
        d = self.doc
        pts = [p for m in d["frame_members"] + d["openings"] for p in m["polygon_pt"]] + [s["at_pt"] for s in _all(d)] + O.points(d) + DP.points(d)
        pts += [n["at_pt"] for n in d["not_placed"] if n.get("mark") and n.get("at_pt")]
        rooms = self.rooms or self.arch
        if rooms:                                        # all of the building the background draws; a lot line or a stray note far out does not stretch the plan
            a = np.concatenate(rooms)
            k = 3.0 if len(d["frame_members"]) >= 6 else 0.6
            b = _building(rooms, pts)
            pts += [b[:2], b[2:]] if b else [tuple(np.percentile(a, k, axis=0)), tuple(np.percentile(a, 100 - k, axis=0))]
        if not pts and self.frame:
            a = np.concatenate(self.frame)
            pts += [tuple(np.percentile(a, 5, axis=0)), tuple(np.percentile(a, 95, axis=0))]
        if not pts:
            pts = [(0.0, 0.0), (d["frame"].get("page_w_pt") or 1800.0, d["frame"].get("page_h_pt") or 1200.0)]
        a = np.array(pts, float)
        return float(a[:, 0].min()) - 8, float(a[:, 1].min()) - 8, float(a[:, 0].max()) + 8, float(a[:, 1].max()) + 8

    def at(self, p: Sequence[float]) -> Tuple[float, float]:
        return p[0] + self.dx, p[1] + self.dy

    def put(self, x0: float, y0: float):
        """The plan's box starts at (x0, y0) of the sheet."""
        self.dx, self.dy = x0 - self.box[0], y0 - self.box[1]
        b = self.box
        self.on = (b[0] + self.dx, b[1] + self.dy, b[2] + self.dx, b[3] + self.dy)

    # ── ink, from the bottom up ─────────────────────────────────────────────
    def underlay(self, page: Page):
        x0, y0, x1, y1 = self.on
        pad = min(34.0, self.around)
        page.clip(x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        d = np.array([self.dx, self.dy])
        if self.arch_picture:
            (grey, (w, h)), k = self.arch_picture, self.k
            page.picture(255 - (255 - grey) // 3, *self.at((0.0, 0.0)), *self.at((w * k, h * k)))
        elif self.arch:
            b = self.box
            page.lines([r + d for r in U.inside(self.arch, (b[0] - 34, b[1] - 34, b[2] + 34, b[3] + 34))], ORIENT, 0.45)
        elif self.rooms:
            page.lines([r + d for r in self.rooms], (0.80, 0.82, 0.84), 0.35)
        if self.frame:
            page.lines([r + d for r in self.frame], (0.66, 0.72, 0.79), 0.5)
        page.unclip()

    def members(self, page: Page, taken: Optional[T.Taken] = None):
        for o in self.doc["openings"]:
            q = [self.at(p) for p in o["polygon_pt"]]
            page.polygon(q, None, GREY, 0.8, (4, 2))
            xs, ys = [p[0] for p in q], [p[1] for p in q]
            page.line([(min(xs), min(ys)), (max(xs), max(ys))], GREY, 0.4)
            page.line([(min(xs), max(ys)), (max(xs), min(ys))], GREY, 0.4)
        order = {"beam": 0, "transfer_beam": 0, "stair": 0}
        for m in sorted(self.doc["frame_members"], key=lambda m: order.get(m["kind"], 1)):
            q = [self.at(p) for p in m["polygon_pt"]]
            if m.get("under"):
                page.polygon(q, None, UNDER, 0.9, (3, 2))
            elif m["kind"] in ("beam", "transfer_beam"):
                page.polygon(q, None, (0.40, 0.47, 0.56), 0.8, (6, 3))
            elif m["kind"] == "stair":
                page.polygon(q, None, GREY, 0.7)
            elif m["kind"] in ("column", "post", "hold_down", "shear_wall", "wall", "bearing_wall"):
                heavy = m["kind"] in ("column", "shear_wall", "post")
                page.polygon(q, (0.70, 0.74, 0.78) if heavy else (0.87, 0.89, 0.91), (0.30, 0.34, 0.40), 0.9 if heavy else 0.6)
            else:
                continue
            xs, ys = [p[0] for p in q], [p[1] for p in q]
            b = (min(xs), min(ys), max(xs), max(ys))
            if taken is not None and m["kind"] in ("column", "shear_wall", "post"):
                taken.solid.append(b)

    def names(self, page: Page, taken: Optional[T.Taken] = None):
        """The names of columns and walls, each on its own member, clear of grid lines and writing; one that has no clear place on it is left out."""
        for m in self.doc["frame_members"]:
            if not m.get("tag") or m.get("under") or m["kind"] not in ("column", "shear_wall", "wall"):
                continue
            q = [self.at(p) for p in m["polygon_pt"]]
            xs, ys = [p[0] for p in q], [p[1] for p in q]
            wide, high = max(xs) - min(xs), max(ys) - min(ys)
            strips = _strips(q) if m["kind"] != "column" else [((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(wide, high), min(wide, high), high > wide)]
            best = None
            for cx, cy, long, thick, tall in strips:
                size = min(8.0, 0.82 * thick)
                w = width(m["tag"], size, True)
                if size < 4.5 or w > 1.02 * long:
                    continue
                for k in (0.0, 0.12, -0.12, 0.24, -0.24, 0.36, -0.36):
                    x, y = cx + (0 if tall else k * long), cy + (k * long if tall else 0)
                    if abs(k) * long + w / 2 > long / 2 + 1:
                        continue
                    foot = (x + (0.36 * size if tall else 0), y + (0 if tall else 0.36 * size))
                    box = T.text_box(*foot, w, size, 90.0 if tall else 0.0, 0.5)
                    c = taken.cost([box], []) if taken else 0.0
                    c -= T.SOLID * int(T._over(np.array(taken.solid, float).reshape(-1, 4), box).sum()) if taken and taken.solid else 0.0
                    if best is None or c < best[0] - 1e-6:
                        best = (c, foot, size, tall)
            if best and best[0] < T.TEXT:
                page.text(*best[1], m["tag"], best[2], INK, bold=True, angle=90 if best[3] else 0, anchor="middle")

    @staticmethod
    def bubble(name: str) -> Tuple[float, List[Tuple[str, float, float]]]:
        """(radius, [(words, size, how far under the middle)]) of a grid line's bubble: a coordinate is written on two lines, its letter over its figure."""
        if len(name) <= 4 or " " not in name:
            size = 13.0 if len(name) < 3 else 9.5
            return 13.0, [(name, size, 0.36 * size)]
        a, b = name.split(" ", 1)
        size = min(7.6, 7.6 * 32.0 / max(width(b, 7.6, True), 1e-6))
        return 18.0, [(a, 8.6, -2.2), (b, size, 3.4 + 0.72 * size)]

    def grid_ends(self) -> List[Tuple[dict, Tuple[float, float], Tuple[float, float], np.ndarray]]:
        """The proven grid lines, each as long as the building with a little over, whatever the framing plan drew: (line, end, end, direction)."""
        g = self.doc["grids"]
        x0, y0, x1, y1 = self.on
        out = []
        for ln in g["lines"] if g["status"] == "proven" and not g.get("datum") else ():
            a, b = np.array(self.at(ln["p1_pt"])), np.array(self.at(ln["p2_pt"]))
            u = (b - a) / max(float(np.hypot(*(b - a))), 1e-6)
            hit = _through_box(a, u, (x0 - 30, y0 - 30, x1 + 30, y1 + 30))
            if hit:
                out.append((ln, hit[0], hit[1], u))
        return out

    def grid(self, page: Page, taken: T.Taken):
        g = self.doc["grids"]
        if g.get("datum"):
            return self._datum(page, taken, g["datum"]) if g["status"] == "proven" else None
        fams: Dict[Any, List[dict]] = defaultdict(list)
        bubbles: List[Tuple[float, float]] = []
        for ln, p, q, u in self.grid_ends():
            ends = []
            r, words = self.bubble(ln["name"])
            for e, way in ((p, -1), (q, 1)):             # two lines close together: the second bubble stands farther out, on its own line
                c = next(c for k in range(4) for c in [(e[0] + way * u[0] * r * (1 + 2.1 * k), e[1] + way * u[1] * r * (1 + 2.1 * k))] if k == 3 or all(math.dist(c, o) >= 2 * r + 1 for o in bubbles))
                bubbles.append(c)
                ends.append((c, (c[0] - way * u[0] * r, c[1] - way * u[1] * r)))
            page.line([e for _c, e in ends], GRID, 1.15, (16, 4, 3, 4))
            taken.add("grid", segs=[(*ends[0][1], *ends[1][1])])
            for c, _e in ends:
                page.circle(*c, r, PAPER, GRID, 1.4)
                for t, size, down in words:
                    page.text(c[0], c[1] + down, t, size, INK, bold=True, anchor="middle")
                taken.add("grid", boxes=[(c[0] - r - 1, c[1] - r - 1, c[0] + r + 1, c[1] + r + 1)])
            fams[ln["family"]].append(dict(ln, u=u, p=p))
        printed = {frozenset((str(c["from"]), str(c["to"]))): c["printed_text"] for c in g.get("checks") or () if c.get("ok")}
        for lines in fams.values():
            u = lines[0]["u"]
            n = np.array([-u[1], u[0]])
            lines.sort(key=lambda ln: float(np.dot(ln["p"], n)))
            for a, b in zip(lines, lines[1:]):
                t = printed.get(frozenset((a["name"], b["name"])))
                if not t:
                    continue
                # the engineer's own printed distance, between the bubbles
                p, q = np.array(a["p"]) + u * 9, np.array(b["p"]) + u * 9
                self._dimension(page, taken, "grid", p, q, t, GRID, 0.6, 8.4)

    def _dimension(self, page, taken, who, p, q, text, colour, w, size):
        page.line([p, q], colour, w)
        ang = _readable(math.degrees(math.atan2(-(q[1] - p[1]), q[0] - p[0])))
        for e in (p, q):
            _tick(page, e, ang, colour)
        up = _up(ang)
        tw = width(text, size, True)
        if tw + 6 > math.dist(p, q):
            size, tw = size * 0.8, tw * 0.8
        m = ((p[0] + q[0]) / 2 + up[0] * 2.6, (p[1] + q[1]) / 2 + up[1] * 2.6)
        box = T.text_box(*m, tw, size, ang, 0.5)
        page.rect(*box, PAPER)
        page.text(*m, text, size, INK, bold=True, angle=ang, anchor="middle")
        taken.add(who, [box], [(*p, *q)])

    def datum_lines(self, z: dict) -> List[Tuple[Tuple[Tuple[float, float], Tuple[float, float]], str]]:
        """[((from, to), its name)]: the engineer's X and Y drawn across the building as grid lines, one every DATUM_EVERY_FT, the zero lines first."""
        x0, y0, x1, y1 = self.on
        ox, oy = self.at(z["at_pt"])
        up = -1 if z.get("y_up") else 1
        step = DATUM_EVERY_FT * 12 * self.ppi
        far = (oy - y0 if up < 0 else y1 - oy) + 6
        out = [(((ox + k * step, min(y0, oy) - 6), (ox + k * step, max(y1, oy) + 26)), f"X {DATUM_EVERY_FT * k}'-0\"") for k in range(int(max(x1 + 6 - ox, 0) // step) + 1)]
        return out + [(((min(x0, ox) - 26, oy + up * k * step), (max(x1, ox) + 6, oy + up * k * step)), f"Y {DATUM_EVERY_FT * k}'-0\"") for k in range(int(max(far, 0) // step) + 1)]

    def _datum(self, page: Page, taken: T.Taken, z: dict):
        """The engineer's own X and Y: the zero point, and a rule along two sides every five feet."""
        x0, y0, x1, y1 = self.on
        ox, oy = self.at(z["at_pt"])
        up = -1 if z.get("y_up") else 1
        ty, tx = max(y1, oy) + 26, min(x0, ox) - 26
        for (a, b), _name in self.datum_lines(z):          # right across the building, faint, under everything the sheet says
            page.line([a, b], GRID_FAINT, 0.7, (14, 4, 3, 4))
        page.line([(ox, ty), (x1 + 6, ty)], GRID, 1.0)
        page.line([(tx, oy), (tx, (y0 - 6) if up < 0 else (y1 + 6))], GRID, 1.0)
        five = 60 * self.ppi
        k = 0
        while ox + k * five <= x1 + 6:
            x = ox + k * five
            page.line([(x, ty), (x, ty - (7 if k % 2 == 0 else 4))], GRID, 0.8)
            if k % 2 == 0:
                page.text(x, ty + 10, f"X {5 * k}'-0\"", 8, GRID, bold=True, anchor="middle")
            k += 1
        k = 0
        while (oy + up * k * five >= y0 - 6) if up < 0 else (oy + k * five <= y1 + 6):
            y = oy + up * k * five
            page.line([(tx, y), (tx + (7 if k % 2 == 0 else 4), y)], GRID, 0.8)
            if k % 2 == 0:
                page.text(tx - 4, y, f"Y {5 * k}'-0\"", 8, GRID, bold=True, angle=90, anchor="middle")
            k += 1
        page.circle(ox, oy, 8, PAPER, GRID, 1.4)
        page.polygon([(ox, oy), (ox + 8, oy), (ox, oy - 8)], GRID)
        page.line([(ox - 13, oy), (ox + 13, oy)], GRID, 0.8)
        page.line([(ox, oy - 13), (ox, oy + 13)], GRID, 0.8)
        taken.add("grid", [(ox - 14, oy - 14, ox + 14, oy + 14), (ox, ty - 8, x1 + 6, ty + 13), (tx - 13, y0 - 6, tx + 8, oy)])


CELL = 24.0


def _building(runs: Sequence[np.ndarray], core: Sequence[Sequence[float]]) -> Optional[T.Box]:
    """How far the drawn building goes: the lines that hang together with its structure and sleeves (`core`), without the single lines that run on from it (a
    lot line, a street). None when that is larger than any sheet."""
    a = np.concatenate([r[:-1] for r in runs if len(r) > 1] or [np.zeros((0, 2))]).astype(float)
    if not len(a):
        return None
    b = np.concatenate([r[1:] for r in runs if len(r) > 1]).astype(float)
    n = np.minimum(np.ceil(np.hypot(*(b - a).T) / CELL).astype(int) + 1, 400)
    i = np.repeat(np.arange(len(a)), n)
    t = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)) / np.maximum(np.repeat(n, n) - 1, 1)
    p = a[i] + (b - a)[i] * t[:, None]
    on_page = p[(p >= 0).all(1)]                          # what a file keeps outside the page, tried without when all of it is too large
    for q in (p, on_page) if 0 < len(on_page) < len(p) else (p,):
        got = _hangs_together(q, core)
        if got:
            return got
    return None


def _pieces(on: np.ndarray) -> np.ndarray:
    """The number of the piece each marked cell is in (cells that touch, corners too, are one piece), 0 for the rest. Pieces are numbered as they are met row by
    row. scipy does the same, and loading it once took longer than drawing a small floor."""
    edge = np.diff(np.pad(on.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    (row, a), b = np.nonzero(edge == 1), np.nonzero(edge == -1)[1]     # runs of marked cells: [a, b) of a row
    top = list(range(len(row)))

    def find(i):
        while top[i] != i:
            top[i] = top[top[i]]
            i = top[i]
        return i
    R, A, B = row.tolist(), a.tolist(), b.tolist()
    first = np.searchsorted(row, np.arange(on.shape[0] + 1)).tolist()
    for i, y in enumerate(R):
        for j in range(first[y - 1], first[y]) if y else ():
            if A[j] > B[i]:
                break
            if B[j] >= A[i]:
                p, q = find(i), find(j)
                top[max(p, q)] = min(p, q)
    roots = [find(i) for i in range(len(R))]
    no = {k: n + 1 for n, k in enumerate(sorted(set(roots)))}
    out = np.zeros(on.shape, int)
    out[on] = np.repeat([no[k] for k in roots], b - a) if roots else 0
    return out


def _hangs_together(p: np.ndarray, core: Sequence[Sequence[float]]) -> Optional[T.Box]:
    lo = p.min(0)
    c = ((p - lo) // CELL).astype(int)
    on = np.zeros(tuple(c.max(0) + 1), bool)
    on[c[:, 0], c[:, 1]] = True
    near = np.zeros_like(on)                              # lines nearer than two cells hang together
    X, Y = np.nonzero(on)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            near[np.clip(X + dx, 0, on.shape[0] - 1), np.clip(Y + dy, 0, on.shape[1] - 1)] = True
    lab = _pieces(near)
    keep = set()
    if core:
        q = np.array(core, float)
        u = np.clip(((q - lo) // CELL).astype(int), 0, np.array(on.shape) - 1)
        x0, y0 = u.min(0)
        x1, y1 = u.max(0)
        keep = set(np.unique(lab[x0:x1 + 1, y0:y1 + 1])) - {0}
    if not keep:                                          # one sleeve in the middle of a room: the largest thing drawn
        keep = {int(np.bincount(lab[on])[1:].argmax()) + 1}
    m = on & np.isin(lab, list(keep))
    box = []
    for axis in (0, 1):
        n = m.sum(1 - axis)
        many = np.nonzero(n >= max(2, 0.1 * n.max()))[0]  # a building ends in a wall, not in one or two lines that run on
        if not len(many):
            return None
        box.append((lo[axis] + many[0] * CELL, lo[axis] + (many[-1] + 1) * CELL))
    in_ = (p[:, 0] >= box[0][0]) & (p[:, 0] <= box[0][1]) & (p[:, 1] >= box[1][0]) & (p[:, 1] <= box[1][1])
    x0, y0, x1, y1 = *p[in_].min(0), *p[in_].max(0)
    big = PAPERS[-1]
    if x1 - x0 + 2 * AROUND > big[1] - 2 * EDGE - STRIP or y1 - y0 + 2 * AROUND + 34 > big[2] - 2 * EDGE - BAND:
        return None
    return float(x0), float(y0), float(x1), float(y1)


def _strips(q) -> List[Tuple[float, float, float, float, bool]]:
    """The straight lengths of a wall, longest first: (middle x, y, length, thickness, whether it stands upright on the page)."""
    P = np.array(q, float)
    out = []
    sides = [(math.dist(a, b), a, b) for a, b in zip(q, q[1:] + q[:1])]
    thick = min((s[0] for s in sides if s[0] > 3.0), default=0.0)
    for n, a, b in sorted(sides, key=lambda s: (-round(s[0], 1), s[1]))[:4]:
        if n < 2 * thick:
            continue
        m, u = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
        for w in (1, -1):
            p = (m[0] - w * u[1] * thick / 2, m[1] + w * u[0] * thick / 2)
            if _inside(P, p):
                out.append((p[0], p[1], n, thick, abs(u[1]) > abs(u[0])))
                break
    return out


def _inside(P: np.ndarray, p) -> bool:
    a, b = P, np.roll(P, -1, axis=0)
    c = (a[:, 1] > p[1]) != (b[:, 1] > p[1])
    with np.errstate(divide="ignore", invalid="ignore"):
        x = a[:, 0] + (p[1] - a[:, 1]) * (b[:, 0] - a[:, 0]) / (b[:, 1] - a[:, 1])
    return bool((c & (p[0] < x)).sum() % 2)


def _through_box(a, u, box):
    lo, hi = -1e9, 1e9
    for k in (0, 1):
        if abs(u[k]) < 1e-9:
            if not box[k] <= a[k] <= box[k + 2]:
                return None
        else:
            t0, t1 = (box[k] - a[k]) / u[k], (box[k + 2] - a[k]) / u[k]
            lo, hi = max(lo, min(t0, t1)), min(hi, max(t0, t1))
    return None if hi <= lo else ((a[0] + u[0] * lo, a[1] + u[1] * lo), (a[0] + u[0] * hi, a[1] + u[1] * hi))


def _readable(angle: float) -> float:
    a = (angle + 180) % 360 - 180
    if a > 90.01:
        a -= 180
    elif a <= -89.99:
        a += 180
    return a


def _up(angle: float) -> Tuple[float, float]:
    """From the foot of the letters to their head, on the page."""
    r = math.radians(angle)
    return -math.sin(r), -math.cos(r)


def _tick(page: Page, e, angle: float, colour, k: float = 3.2):
    r = math.radians(angle + 45)
    c, s = math.cos(r) * k, -math.sin(r) * k
    page.line([(e[0] - c, e[1] - s), (e[0] + c, e[1] + s)], colour, 1.0)


# ── tags and dimensions, each placed clear of the others ───────────────────

NEAR_PT, MOST = 34.0, 7
_FAR = (11.0, 18.0, 27.0, 38.0, 51.0, 66.0, 84.0, 105.0, 130.0, 160.0, 195.0, 235.0, 280.0)
_ASIDE = (0.0, 11.0, -11.0, 22.0, -22.0, 35.0, -35.0, 50.0, -50.0, 68.0, -68.0, 90.0, -90.0, 118.0, -118.0, 150.0, -150.0, 190.0, -190.0, 235.0, -235.0)


def _clusters(sleeves: Sequence[dict], at) -> List[List[dict]]:
    """Sleeves that stand together: one list of tags serves them."""
    left = sorted(sleeves, key=lambda s: DS.order(s["no"]))
    out = []
    while left:
        g = [left.pop(0)]
        while len(g) < MOST:
            near = [(min(math.dist(at(s["at_pt"]), at(q["at_pt"])) for q in g), DS.order(s["no"]), s) for s in left]
            if not near or min(near)[0] > NEAR_PT:
                break
            s = min(near)[2]
            g.append(s)
            left.remove(s)
        out.append(g)
    return out


def _tag_thing(k: int, g: List[dict], plan: _Plan) -> T.Thing:
    pitch = S_TAG + 3.4
    at = {s["no"]: plan.at(s["at_pt"]) for s in g}
    rad = {s["no"]: _radius_pt(s, plan.ppi) for s in g}
    words = {s["no"]: (str(s["no"]), tag_words(s)) for s in g}
    size = {n: width(w[0], S_TAG, True) + 5 + width(w[1], S_TAG) for n, w in words.items()}
    wide = max(size[s["no"]] + 14.0 * len(s["trouble"]) for s in g)
    xs, ys = [p[0] for p in at.values()], [p[1] for p in at.values()]
    cx0, cx1, cy = min(xs), max(xs), (min(ys) + max(ys)) / 2
    high = pitch * len(g)
    orders = [sorted(g, key=lambda s: (round(at[s["no"]][1], 1), at[s["no"]][0]))]
    if cx1 - cx0 > 4:
        by_x = sorted(g, key=lambda s: at[s["no"]][0])
        orders += [by_x, by_x[::-1]]
    choices = []
    for side in (1, -1):
        for d in _FAR:
            for a in _ASIDE:
                for o in range(len(orders)):
                    choices.append((math.hypot(d, 0.9 * a) + (0 if side > 0 else 0.5) + 0.3 * o, (side, d, a, o)))

    def made(how):
        side, d, a, o = how
        x = cx1 + d if side > 0 else cx0 - d - wide
        y = cy + a - high / 2
        boxes, segs, ink = [], [], []
        for i, s in enumerate(orders[o]):
            n = s["no"]
            foot = y + (i + 0.78) * pitch
            row = size[n] + 14.0 * len(s["trouble"])
            left = x if side > 0 else x + wide - row
            boxes.append((left - 1, y + i * pitch, left + row + 1, y + (i + 1) * pitch))
            e = (x - 2.0, foot - 0.32 * S_TAG) if side > 0 else (x + wide + 2.0, foot - 0.32 * S_TAG)
            p = at[n]
            q = math.dist(p, e)
            r = rad[n] + 0.6
            start = (p[0] + (e[0] - p[0]) * r / q, p[1] + (e[1] - p[1]) * r / q) if q > r else p
            segs.append((*start, *e))
            ink.append((s, left, foot, size[n], start, e))
        return boxes, segs, ink
    own = [_symbol_box(at[n], rad[n]) for n in at]
    return T.Thing(("tag", k), choices, made, own)


def _symbol_box(p, r) -> T.Box:
    return p[0] - r - 1.5, p[1] - r - 1.5, p[0] + r + 1.5, p[1] + r + 1.5


def _values(ss: List[dict], axis: str, plan: _Plan, datum) -> List[dict]:
    """The different dimensions of a group along one axis: sleeves in line with one another share one."""
    out: List[dict] = []
    for s in sorted(ss, key=lambda s: (s["dims"][axis]["distance_in"], DS.order(s["no"]))):
        d = s["dims"][axis]
        text = dim_words(d, s["tolerance_in"], datum, short=True)
        if out and out[-1]["text"] == text and d["distance_in"] - out[-1]["d"] <= 1.0:
            out[-1]["of"].append(s)
        else:
            out.append({"text": text, "d": d["distance_in"], "of": [s]})
    return out


def _named(values: List[dict]) -> List[dict]:
    nos = lambda v: ", ".join(E.runs(v, "" if E.order(v[0])[0] == 0 else str(v[0]).split("-")[0] + "-"))
    return [dict(v, text=f"No. {nos([s['no'] for s in v['of']])}:  {v['text']}") for v in values]


def _dim_things(k: int, g: List[dict], plan: _Plan, numbered: bool = False) -> List[T.Thing]:
    """`numbered`: the words begin with the numbers of their sleeves."""
    datum = plan.doc["grids"].get("datum")
    out = []
    own = [_symbol_box(plan.at(s["at_pt"]), _radius_pt(s, plan.ppi)) for s in g]
    for axis in ("x", "y"):
        ss = [s for s in g if s.get("dims")]
        if not ss:
            continue
        if datum:
            vals = _values(ss, axis, plan, datum)
            out.append(_coordinate_thing((axis, k), _named(vals) if numbered else vals, axis, plan, own))
            continue
        groups: Dict[tuple, List[dict]] = defaultdict(list)
        for s in ss:
            groups[(s["dims"][axis]["grid"], s["dims"][axis]["side"])].append(s)
        for key, v in sorted(groups.items()):
            vals = _values(v, axis, plan, None)
            out.append(_line_thing((axis, k) + key, _named(vals) if numbered else vals, axis, plan, own))
    return out


def _astray(d: dict, plan: _Plan) -> bool:
    """Whether the words of a dimension stand nearer to a sleeve they are not of than to their own: a reader would give them to that one."""
    x, y = (d["box"][0] + d["box"][2]) / 2, (d["box"][1] + d["box"][3]) / 2
    if plan.stand is None:
        plan.stand = [(s["no"], plan.at(s["at_pt"]), _radius_pt(s, plan.ppi)) for s in _all(plan.doc)]
    far = {n: math.dist(p, (x, y)) - r for n, p, r in plan.stand}
    other = min((v for n, v in far.items() if n not in d["of"]), default=1e9)
    return other < min(far[n] for n in d["of"]) and other < ASTRAY_PT


#: words of a dimension farther than this (points) from every strange sleeve are not taken for theirs
ASTRAY_PT = 90.0


def _line_thing(who, values: List[dict], axis: str, plan: _Plan, own) -> T.Thing:
    """Dimension lines from a grid line to the sleeves, the short ones nearest the sleeves."""
    first = values[-1]["of"][0]
    p, f = np.array(plan.at(first["at_pt"])), np.array(plan.at(first["dims"][axis]["foot_pt"]))
    n = float(np.hypot(*(p - f)))
    u = (p - f) / n if n > 0.05 else np.array([1.0, 0.0] if axis == "x" else [0.0, 1.0])
    ang = _readable(math.degrees(math.atan2(-u[1], u[0])))
    head = np.array(_up(ang))
    step = S_DIM + 2.8
    pts = {s["no"]: np.array(plan.at(s["at_pt"])) for v in values for s in v["of"]}
    feet_ = {s["no"]: np.array(plan.at(s["dims"][axis]["foot_pt"])) for v in values for s in v["of"]}
    rad = {s["no"]: _radius_pt(s, plan.ppi) for v in values for s in v["of"]}
    choices = [(d + 0.6 * i + (0.0 if w > 0 else 0.2), (w, d, t)) for w in (1, -1) for d in _FAR for i, t in enumerate((0.5, 0.3, 0.7, 0.15, 0.85, 1.2, -0.2))]

    def made(how):
        way, d, t = how
        v = np.array([-u[1], u[0]]) * way
        edge = max(float(np.dot(q, v)) for q in pts.values())
        boxes, segs, ink = [], [], []
        for i, val in enumerate(values):
            s = val["of"][0]
            level = edge + d + step * i
            b = pts[s["no"]] + v * (level - float(np.dot(pts[s["no"]], v)))
            a = feet_[s["no"]] + v * (level - float(np.dot(feet_[s["no"]], v)))
            segs.append((*a, *b))
            back = min(val["of"], key=lambda q: float(np.dot(pts[q["no"]], v)))
            start = pts[back["no"]] + v * (rad[back["no"]] + 1.0)
            ext = (tuple(start), tuple(b + v * 2.5))
            segs.append((*ext[0], *ext[1]))
            w = width(val["text"], S_DIM)
            long = float(np.hypot(*(b - a)))
            along = np.array([math.cos(math.radians(ang)), -math.sin(math.radians(ang))])
            if long >= w + 9 and 0 <= t <= 1:
                k = min(max(t, (w / 2 + 4) / long), 1 - (w / 2 + 4) / long)
                foot, back_ = a + (b - a) * k + head * 2.4, 0.5
            else:                                                             # too short for its words: they stand past an end, on the line drawn on
                far = b if t >= 0.5 else a
                out_ = (b - a) / long if long > 0.05 else u
                out_ = out_ if t >= 0.5 else -out_
                foot = far + out_ * (w / 2 + 6) - head * (0.32 * S_DIM)
                back_ = 0.5
            box = T.text_box(*foot, w, S_DIM, ang, back_)
            boxes.append(box)
            ink.append({"kind": "line", "a": tuple(a), "b": tuple(b), "ext": ext, "text": val["text"], "foot": tuple(foot), "angle": ang, "box": box, "of": [q["no"] for q in val["of"]], "axis": axis})
        return boxes, segs, ink
    return T.Thing(who, choices, made, own)


def _coordinate_thing(who, values: List[dict], axis: str, plan: _Plan, own) -> T.Thing:
    """The engineer's own X or Y written at the end of a line from the sleeve; lines too near one another are spread before their figures."""
    pts = [np.array(plan.at(v["of"][0]["at_pt"])) for v in values]
    i0 = 0 if axis == "x" else 1
    order = sorted(range(len(values)), key=lambda i: pts[i][i0])
    pitch = S_DIM + 1.6
    allp = [np.array(plan.at(s["at_pt"])) for v in values for s in v["of"]]
    rad = max(_radius_pt(s, plan.ppi) for v in values for s in v["of"])
    want = [float(pts[i][i0]) for i in order]
    # the figures' own places along the axis: as near their sleeves as one line height lets them stand
    y = list(want)
    for _ in range(60):
        calm = True
        for i in range(len(y) - 1):
            short = pitch - (y[i + 1] - y[i])
            if short > 1e-3:
                y[i] -= short / 2
                y[i + 1] += short / 2
                calm = False
        if calm:
            break
    choices = [(d + 0.55 * abs(a) + (0 if w > 0 else 0.4), (w, d, a)) for w in ((-1, 1) if axis == "x" else (1, -1)) for d in _FAR for a in _ASIDE[:13]]
    j = 1 - i0
    known: Dict[int, list] = {}

    def of_side(way):
        """What does not change with how far the figures stand: (the farthest sleeve, [(value, where its line starts, its words turned that way)])."""
        if way not in known:
            rows = []
            for i in order:
                v = values[i]
                near = min(v["of"], key=lambda q: plan.at(q["at_pt"])[j] * way)
                p = [float(c) for c in plan.at(near["at_pt"])]
                p[j] += way * (_radius_pt(near, plan.ppi) + 1.0)
                ang, back = (90.0, 0.0 if way < 0 else 1.0) if axis == "x" else (0.0, 0.0 if way > 0 else 1.0)
                rows.append((v, tuple(p), ang, back, T.text_box(0.0, 0.0, width(v["text"], S_DIM), S_DIM, ang, back)))
            known[way] = [max(float(p[j]) * way for p in allp) * way + way * rad, rows]
        return known[way]

    def made(how):
        way, d, aside = how
        edge, rows = of_side(way)
        edge += way * d
        bend_at = edge - way * min(8.0, d * 0.6)
        boxes, segs, feet_ = [], [], []
        dx, dy = (0.34 * S_DIM, way * 2.5) if axis == "x" else (way * 2.5, 0.34 * S_DIM)
        for k, (_v, p, _ang, _back, b) in enumerate(rows):
            place = y[k] + aside
            bend, end = ((p[0], bend_at), (place, edge)) if axis == "x" else ((bend_at, p[1]), (edge, place))
            segs.append((*p, *bend))
            segs.append((*bend, *end))
            foot = (end[0] + dx, end[1] + dy)
            feet_.append(foot)
            boxes.append((b[0] + foot[0], b[1] + foot[1], b[2] + foot[0], b[3] + foot[1]))

        def ink():
            return [{"kind": "coordinate", "line": [p, segs[2 * k][2:], segs[2 * k + 1][2:]], "text": v["text"], "foot": feet_[k], "angle": ang, "back": back, "box": boxes[k], "of": [q["no"] for q in v["of"]], "axis": axis}
                    for k, (v, p, ang, back, _b) in enumerate(rows)]
        return boxes, segs, ink
    return T.Thing(who, choices, made, own)


def annotate(plan: _Plan, taken: T.Taken) -> Dict[str, List[Any]]:
    """The tags and dimensions of a floor with their places: {"tags", "dims", "conflicts"}."""
    ss = _all(plan.doc)
    for i, n in enumerate(plan.doc["not_placed"]):
        if n.get("mark") and n.get("at_pt"):
            x, y = plan.at(n["at_pt"])
            taken.add(("mark", i), [(x - 6, y - 6, x + 6, y + 6)], open=True)
    for s in ss:
        taken.add(("sleeve", s["no"]), [_symbol_box(plan.at(s["at_pt"]), _radius_pt(s, plan.ppi))])
    O.hold(plan, taken)
    DP.hold(plan, taken)
    groups = _clusters(plan.doc["sleeves"], plan.at) + _clusters(ss[len(plan.doc["sleeves"]):], plan.at)
    groups.sort(key=lambda g: (-len(g), DS.order(g[0]["no"])))
    things = [t for k, g in enumerate(groups) for t in [_tag_thing(k, g, plan)] + _dim_things(k, g, plan)]
    T.settle(things, taken)
    out: Dict[str, List[Any]] = {"tags": [], "dims": [], "conflicts": [], "left": []}
    # a group's dimensions that found no clear room together look for it one by one
    for t in [t for t in things if t.who[0] != "tag" and t.at and t.at["conflicts"] >= T.THROUGH and len(groups[t.who[1]]) > 1]:
        if taken.looked > 2 * T.ENOUGH:
            break
        axis, k = t.who[:2]
        apart = [x for i, s in enumerate(groups[k]) for x in _dim_things((k, i), [s], plan) if x.who[0] == axis and (len(t.who) == 2 or x.who[2:] == t.who[2:])]
        own = [_symbol_box(plan.at(s["at_pt"]), _radius_pt(s, plan.ppi)) for s in groups[k]]
        held, was = t.at, t.at["conflicts"]
        taken.lift(t.who)
        for x in apart:
            x.own = own
            x.place(taken)
        if len(apart) > 0 and sum(x.at["conflicts"] if x.at else 1e9 for x in apart) < was - 1e-6:
            things.remove(t)
            things += apart
        else:
            for x in apart:
                taken.lift(x.who)
            taken.add(t.who, held["boxes"], held["segs"])
    # and one that still would stand on other words is not written on the plan: the schedule has it, and the notes say so
    for t in [t for t in things if t.who[0] != "tag" and t.at and t.at["conflicts"] >= T.TEXT]:
        out["left"] += [n for q in t.at["ink"] for n in q["of"]]
        taken.lift(t.who)
        things.remove(t)
    # words that stand nearer to a strange sleeve than to their own carry their own number
    groups_of = {id(t): t for t in things if t.who[0] != "tag" and t.at and any(_astray(d, plan) for d in t.at["ink"])}
    for t in groups_of.values():
        axis, nos = t.who[0], {n for d in t.at["ink"] for n in d["of"]}
        new = [x for x in _dim_things(t.who[1], [s for s in ss if s["no"] in nos], plan, True) if x.who[0] == axis and x.who[2:] == t.who[2:]]
        held = t.at
        taken.lift(t.who)
        for x in new:
            x.who, x.own = t.who, t.own
            x.place(taken)
        if len(new) == 1 and new[0].at and new[0].at["conflicts"] < max(T.THROUGH, held["conflicts"] + 1e-6):
            things.remove(t)
            things += new
        else:                                             # no clear room for the longer words: they stay as they were, on their line
            taken.lift(t.who)
            taken.add(t.who, held["boxes"], held["segs"])
    out["left"] = sorted(set(out["left"]), key=DS.order)
    for t in things:
        if t.at:
            out["tags" if t.who[0] == "tag" else "dims"] += t.at["ink"]
            if t.at["conflicts"] >= T.THROUGH:
                out["conflicts"].append((t.who, t.at["conflicts"]))
    out["outlets"], tight = O.tags(plan, taken)
    out["drops"], more = DP.tags(plan, taken)
    out["conflicts"] += tight + more
    return out


def plan_alone(doc: dict, under: Optional[Dict[str, bytes]] = None) -> Optional[Tuple[_Plan, Dict[str, List[Any]]]]:
    """The plan of a floor with its tags and dimensions placed, without a sheet round it: for a drawing file. None when the floor has no plan."""
    if not (doc["frame"].get("ppi") and doc["frame"].get("a_page_id") and (_all(doc) or doc["frame_members"] or O.points(doc) or DP.points(doc))):
        return None
    plan = _Plan(doc, under or {})
    plan.put(0.0, 0.0)
    x0, y0, x1, y1 = plan.on
    taken = T.Taken((x0 - AROUND, y0 - AROUND, x1 + AROUND, y1 + AROUND))
    nothing = _Blank()
    plan.members(nothing, taken)
    plan.grid(nothing, taken)
    return plan, annotate(plan, taken)


def _draw_notes(page: Page, plan: _Plan, notes: Dict[str, List[Any]]):
    by_no = {s["no"]: s for s in _all(plan.doc)}
    red = {n for n, s in by_no.items() if is_red(s)}
    ink = (0.16, 0.20, 0.27)
    for d in notes["dims"]:
        c = ink
        if d["kind"] == "line":
            page.line([d["a"], d["b"]], c, 0.5)
            page.line(d["ext"], c, 0.35)
            _tick(page, d["a"], d["angle"], c)
            _tick(page, d["b"], d["angle"], c)
        else:
            page.line(d["line"], c, 0.4)
    for s, x, foot, w, p, e in notes["tags"]:
        c = RED if s["no"] in red else colour_of(s["service"])
        page.line([p, e], c, 0.5)
    O.leaders(page, notes)
    DP.leaders(page, notes)
    # a line that has to pass under words stops at them
    for d in notes["dims"]:
        page.rect(*d["box"], PAPER)
    for s, x, foot, w, _p, _e in notes["tags"]:
        page.rect(x - 1, foot - 0.86 * S_TAG, x + w + 1 + 14.0 * len(s["trouble"]), foot + 0.3 * S_TAG, PAPER)
    O.papers(page, notes)
    DP.papers(page, notes)
    # every mark, the large ones first: a duct's hole does not hide the pipe or the outlet that stands in it
    marks = [(5.2, lambda n=n: _unread_mark(page, *plan.at(n["at_pt"]))) for n in plan.doc["not_placed"] if n.get("mark") and n.get("at_pt")] + O.marks(page, plan) + DP.marks(page, plan)
    for s in by_no.values():                               # under the holes: where the plan draws a pipe that a suggested spread moved
        if s.get("moved"):
            page.line([plan.at(s["plan_at_pt"]), plan.at(s["at_pt"])], GREY, 0.6)
            page.circle(*plan.at(s["plan_at_pt"]), _radius_pt(s, plan.ppi), None, GREY, 0.6, (1.6, 1.2))
    marks += [(_radius_pt(s, plan.ppi), lambda s=s: _marker(page, s, *plan.at(s["at_pt"]), plan.ppi)) for s in by_no.values()]
    for _r, draw in sorted(marks, key=lambda m: -m[0]):
        draw()
    # and the words last: nothing is drawn over a word
    for d in notes["dims"]:
        page.text(*d["foot"], d["text"], S_DIM, INK, angle=d["angle"], anchor="middle" if d["kind"] == "line" else "end" if d["back"] else "start")
    DP.words(page, notes)
    O.words(page, notes, lambda x, y, n: _triangle(page, x, y, n))
    for s, x, foot, w, _p, _e in notes["tags"]:
        c = RED if s["no"] in red else INK
        a = str(s["no"])
        page.text(x, foot, a, S_TAG, c, bold=True)
        page.text(x + width(a, S_TAG, True) + 5, foot, tag_words(s), S_TAG, c)
        for i, n in enumerate(s["trouble"]):
            _triangle(page, x + w + 9.5 + 14.0 * i, foot - 0.30 * S_TAG, n)


# ── the writing beside the plan ────────────────────────────────────────────

def _unread_mark(page: Page, x: float, y: float):
    """A pipe mark of the plumbing plan that the app could not read: a grey question mark, so it cannot be taken for a sleeve."""
    page.circle(x, y, 5.2, PAPER, GREY, 0.8, (1.6, 1.2))
    page.text(x, y + 3.3, "?", 9.0, INK, bold=True, anchor="middle")


def _legend(doc: dict, w: float, f: float) -> _Block:
    rows: List[Tuple[float, Callable]] = []
    ppi = 1.5
    count: Dict[str, int] = defaultdict(int)
    for s in doc["sleeves"]:
        count[s["service"]] += 1

    def mark(sample, text, draw=None):
        lines = wrap(text, f, w - 32)

        def ink(page, x, y, _w):
            (draw or (lambda pg, a, b: _marker(pg, sample, a, b, ppi)))(page, x + 12, y + 7)
            for i, ln in enumerate(lines):
                page.text(x + 32, y + 7 + 0.35 * f + (f + 2.2) * i, ln, f, INK)
        rows.append((max(15.0, 5 + (f + 2.2) * len(lines)), ink))
    base = {"hole": {"d_in": 6.0}, "pipe_size": {"inches": 4.0, "text": '4"'}, "trouble": [], "service": "sanitary"}

    def head(trade, what=""):
        rows.extend(_para(trade + (f"   {what}" if what else ""), w, f, bold=True, gap=2.0))
    kinds = [t for t, any_ in (("1, 2 ..  sleeves of pipes", doc["sleeves"]), ("F-1 ..  outlets of fixtures", O.rows_of(doc)), ("DR-1 ..  drops, no hole", DP.rows_of(doc))) if any_]
    if kinds:
        head("PLUMBING", ",  ".join(kinds))
    for sv, n in sorted(count.items(), key=lambda kv: (code_of(kv[0]) == "?", kv[0])):
        mark(dict(base, service=sv), f"{code_of(sv)}   {service_word(sv)}  ({n})")
    O.legend(doc, mark)
    DP.legend(doc, mark)
    for trade, _t, ks, _one, _many in DS.TABLES:
        if DS.rows_of(doc, ks):
            head(trade)
            for sample, text in DS.legend(doc, ks):
                mark(sample, text)
    for k, T_ in AS.TRADES.items():
        if AS.rows_of(doc, k):
            head(T_.head)
            for sample, text in AS.legend(doc, k):
                mark(sample, text)
        elif k == "electric" and doc.get("electric"):
            rows.extend(_para("ELECTRIC   not in this drawing", w, f, colour=RED, bold=True, gap=2.0))
    if kinds or doc.get("ducts") or doc.get("added"):
        head("ALL TRADES")
    if doc["trouble"]:
        mark(dict(base, trouble=[1]), "Red: the engineer must decide. The number in the triangle is the line of the list.")
        if any(E.only_side_by_side(s) for s in doc["sleeves"]):
            mark(dict(base, trouble=[1], side_by_side=True), "Its own colour and a triangle: only how far apart the pipes of its riser go is to decide.")
    if SP.done(doc):
        mark(None, f"Grey broken ring: where the plan draws the pipe. The hole a grey line runs to is {SP.MARK}", lambda page, x, y: (page.circle(x - 5, y, 4.5, None, GREY, 0.7, (1.6, 1.2)), page.line([(x - 5, y), (x + 8, y)], GREY, 0.7)))
    if any(not s["hole"].get("d_in") and s["pipe_size"].get("inches") for s in doc["sleeves"]):
        mark(dict(base, hole={}), "Broken ring: the hole's size is to confirm. The ring is the size of the pipe, not of the hole.")
    if any(not s["pipe_size"].get("inches") for s in doc["sleeves"]):
        mark(dict(base, hole={}, pipe_size={}), "Square: size to confirm. The mark is to no scale.")

    def solid(page, x, y):
        page.rect(x - 9, y - 4, x + 9, y + 4, (0.70, 0.74, 0.78), (0.30, 0.34, 0.40), 0.9)
    if any(not m.get("under") for m in doc["frame_members"]):
        mark(None, "Columns and structural walls of this floor, from the framing plan", solid)
    if any(m.get("under") for m in doc["frame_members"]):
        mark(None, "Broken outline: a column or wall of the floor below that ends under this slab and holds it", lambda page, x, y: page.rect(x - 9, y - 4, x + 9, y + 4, None, UNDER, 0.9, (3, 2)))

    def shut(page, x, y):
        page.rect(x - 9, y - 5, x + 9, y + 5, None, GREY, 0.8, (4, 2))
        page.line([(x - 9, y - 5), (x + 9, y + 5)], GREY, 0.4)
        page.line([(x - 9, y + 5), (x + 9, y - 5)], GREY, 0.4)
    if doc["openings"]:
        mark(None, "Opening the framing plan already draws in the slab", shut)
    if any(n.get("mark") and n.get("at_pt") for n in doc["not_placed"]):
        mark(None, "A pipe mark on the plumbing plan that could not be read. No sleeve is drawn: see NOT PLACED", _unread_mark)
    unsure = any(s.get("doubt") for s in _all(doc) + O.rows_of(doc))
    if doc["sleeves"] or unsure:
        rows += _para(("Beside each sleeve: its number, its riser, its service, its hole." if doc["sleeves"] else "") + (" (?): something of it is not sure, see TO CONFIRM." if unsure else ""), w, f)
    return _Block("LEGEND", rows)


def day_of(stamp: Any):
    """The day of a time, as a date of New York, where the jobs are: a sheet made there in the evening does not carry the next day. None when it is no time."""
    import datetime
    from zoneinfo import ZoneInfo
    t = str(stamp or "").strip()
    try:
        if len(t) <= 10:
            return datetime.date.fromisoformat(t)
        d = datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).astimezone(ZoneInfo("America/New_York")).date()


def day_words(stamp: Any) -> str:
    """2026-12-24T.. -> December 24, 2026, as the title block writes it."""
    d = day_of(stamp)
    return f"{d:%B} {d.day}, {d.year}" if d else str(stamp)[:10]


def is_red(s: dict) -> bool:
    return bool(s["trouble"]) and not E.only_side_by_side(s)


QUOTE = '"'


def _with_bare(before: str, rule: dict) -> str:
    """No sheet that is read says how thick the insulation of a pipe is."""
    return before if rule.get("over") == "insulation" else f"{before}{' ' if before.rstrip(QUOTE).endswith('.') else '. '}{INSULATION}"


INSULATION = "The hole is for the bare pipe: where the pipe's insulation goes through the slab too, the hole must be larger."


def rule_words(rule: dict) -> str:
    if rule.get("source") == "project_note":
        where = " ".join(x for x in (rule.get("sheet"), f"note {rule['note']}" if rule.get("note") else None) if x)
        return _with_bare(f"{_cap(rule['text'])}. From the project's own notes, {where}: \"{rule.get('quote')}\"", rule)
    if rule.get("source") == "user_choice":
        by = f", picked by {rule['chosen_by']}" if rule.get("chosen_by") else ""
        on = f" on {day_words(rule['chosen_at'])}" if rule.get("chosen_at") else ""
        own = " It is the app's suggestion, not the engineer's." if rule.get("suggested_by_app") else ""
        note = rule.get("project_note")
        also = f" The project's own notes say otherwise ({note.get('sheet')}): \"{note.get('quote')}\"" if note else ""
        return _with_bare(f"{_cap(rule['text'])}{by}{on}.{own}{also}", rule)
    return "TO CONFIRM. " + _cap(rule.get("why") or "no rule has been picked") + ". Nobody has picked a rule yet, so no hole size is given on this sheet."


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:]


def note_lines(doc: dict, listed: str = "NOT PLACED", left: Sequence[int] = ()) -> List[str]:
    """The notes of the sheet, in the order they are numbered. `listed`: where the pipes that are not placed are listed."""
    tol = doc.get("tolerance")
    g = doc["grids"]
    joists = bool(doc.get("joists"))
    out = ["This drawing was made by a program from the sheets listed here. The engineer and each trade must review it before any use."]
    out += SP.words(doc)
    if g["status"] == "proven" and _all(doc):
        what = (f"X and Y are the structural engineer's own, measured from the zero point he prints on {g['source_sheet']}" if g.get("datum")
                else f"Dimensions run from the grid lines of {g['source_sheet']}, each proven against the {'distance printed between them' if g.get('checks') else 'coordinates they are named by'}")
        out.append(f"{what}, to the centre of the {'hole' if doc.get('ducts') or doc.get('added') else 'sleeve'}. They are read from the drawings"
                   + (f" to within {said(tol['total_in'])} either way, and written to the nearest {said(step_of(tol['total_in']))}" if tol else "") + (". Measure on the floor before any hole is cut." if joists else ". Measure on the deck before the pour."))
        if g.get("from"):
            out.append(g["from"]["text"] + ".")
        if g.get("datum") and g["datum"].get("off"):
            from lib.plan_sleeve_places import off_columns
            out.append(f"{g['source_sheet']}: {g['datum']['columns']} of the {g['datum']['of']} columns stand where the sheet prints them" + off_columns(g["datum"]) + ".")
        if left:
            said_ = E.names(left)
            out.append(f"There was no clear room on the plan for every dimension of {said_[0].lower() + said_[1:]}: {'they are' if len(left) > 1 else 'it is'} in the schedule.")
    elif _all(doc):
        out.append("NO DIMENSIONS ON THIS FLOOR: " + (g.get("why") or "no grid lines could be proven") + ". No hole may be laid out from this sheet: it shows which pipes go through and about where, and its places are not to be scaled off.")
        if tol:
            out.append(f"Places are read from the drawings to within {said(tol['total_in'])} either way.")
    if g.get("left_out"):
        by: Dict[str, List[str]] = defaultdict(list)
        for x in g["left_out"]:
            by[str(x.get("why") or "it could not be proven")].append(str(x["name"]))
        out.append(f"Grid lines of {g.get('source_sheet')} that no dimension runs to: " + "; ".join(f"{', '.join(dict.fromkeys(n))} ({w})" for w, n in by.items()) + ".")
    blind = [s["no"] for s in doc["sleeves"] if not (s["hole"].get("d_in") or s["pipe_size"].get("inches"))]
    if blind:
        from lib.plan_sleeve_places import LEAST_HOLE_IN
        out.append(f"{E.names(blind)} ha{'ve' if len(blind) > 1 else 's'} no size: {'they were' if len(blind) > 1 else 'it was'} checked for overlap as the smallest hole that is formed, {said(LEAST_HOLE_IN)}. Check again when the sizes are known.")
    unread = [s["no"] for s in doc["sleeves"] if s.get("tag_unread")]
    if unread:
        one = len(unread) == 1
        out.append(f"The plan has a riser tag at {E.names(unread).lower()}, and its name could not be read (\"not read\" in the schedule): write {'it' if one else 'them'} in from the plumbing plan before the sheet is given out.")
    out.append("This floor is framed with joists. Do not cut or notch a joist, a header, a track or a stud for a sleeve." if joists else
               "Do not cut or move reinforcing, stud rails or steel for a sleeve. Reinforcing was not checked.")
    out += list(doc.get("not_read") or ())
    out += [n for n in doc.get("notes") or () if isinstance(n, str)] + [n["text"] for n in doc.get("notes") or () if isinstance(n, dict) and n.get("text")]
    n = sum(x.get("count") or 1 for x in doc["not_placed"] if not x.get("settled") and not x.get("drop"))
    if n:
        out.append(f"{n} pipe{'s' if n > 1 else ''} or pipe end{'s' if n > 1 else ''} the plans draw {'are' if n > 1 else 'is'} NOT on this plan. Each is listed {'under ' if listed == 'NOT PLACED' else 'on '}{listed} with the reason, and may still need a hole.")
    out.append("Fire stopping at each hole is by the contractor. The architect must review slab edges and openings.")
    return out


def _decide(doc: dict, w: float, f: float) -> _Block:
    rows = []
    for t in doc["trouble"]:
        lines = wrap(t["text"], f, w - 24)

        def ink(page, x, y, _w, t=t, lines=lines):
            _triangle(page, x + 9, y + 8, t["no"], 12)
            for i, ln in enumerate(lines):
                page.text(x + 24, y + 8 + 0.35 * f + (f + 2.2) * i, ln, f, INK)
        rows.append((max(17.0, 6 + (f + 2.2) * len(lines)), ink))
    text, bad = clear_words(doc)
    rows += _para(text, w, f, colour=RED if bad else INK, bold=bad)
    lost = not_held(doc)
    for t in lost:
        rows += _para(t, w, f, colour=RED, bold=True)
    for x in doc.get("opening_notes") or ():
        rows += _para(f"{x['sheet']} says of openings: \"{x['text']}\"", w, f)
    return _Block("ENGINEER MUST DECIDE", rows, colour=RED if doc["trouble"] or bad or lost else INK)


def not_held(doc: dict) -> List[str]:
    """What the set draws and the sleeves were not held against, a line each."""
    return [f"NOT CHECKED against {t}." for t in (doc.get("checked") or {}).get("not_held") or ()] if _all(doc) or O.rows_of(doc) else []


def clear_words(doc: dict) -> Tuple[str, bool]:
    """(what the sleeves were held against, whether that is a warning): never an all-clear for what was not looked at."""
    c = doc.get("checked") or {"framing": False, "text": "NOT CHECKED against columns, walls, beams or stairs"}
    more = bool(O.rows_of(doc) or doc.get("ducts") or doc.get("added"))
    if not doc["sleeves"] and not more:
        return "No sleeve is drawn on this sheet, so nothing was checked.", False
    word = "hole" if more else "sleeve"
    what = [t for t, any_ in (("the sleeves", doc["sleeves"]), ("the outlets", O.rows_of(doc)), ("the holes of ducts and risers", doc.get("ducts")), ("the holes a person placed", doc.get("added"))) if any_]
    each = f"{_cap(' and '.join(', '.join(what).rsplit(', ', 1)))} were held against one another too. " if more else ""
    bare = "A duct whose hole has no size yet was held at the size of the duct. " if any(r["kind"] == "duct" and not r["hole"].get("text") for r in doc.get("ducts") or ()) else ""
    bare += "A drain whose hole has no size yet was held at the size of its pipe. " if unholed(doc) else ""
    if not c["framing"]:
        low = c.get("under")
        bare = (f"{c['shafts']} " if c.get("shafts") else "") + bare
        return (c["text"] + f". The {word}s were held against each other" + (f" and against the columns and walls under this slab ({', '.join(low)})" if low else "") + (". " if c.get("shafts") else " only. ") + bare).rstrip(), True
    return ("" if doc["trouble"] else f"Nothing was found that a {word} touches. ") + c["text"] + ". " + (f"{c['shafts']} " if c.get("shafts") else "") + each + bare + "What was not read is in the notes.", False


def doubts(doc: dict) -> List[Tuple[List[int], str]]:
    """[(sleeves, what is not sure of them)] beside the sizes, one line for each reason: whole, where a few words of it stand at the hole ("whole")."""
    by: Dict[str, List[int]] = defaultdict(list)
    for s in doc["sleeves"]:
        for t in s.get("doubt") or ():
            by[(s.get("whole") or {}).get(t, t)].append(s["no"])
    return sorted(((v, t) for t, v in by.items()), key=lambda x: x[0])


def unsized(doc: dict) -> List[Tuple[Optional[List[int]], str]]:
    """Why a sleeve has no pipe size, the sleeves of one reason together. Where most of a floor has the one reason, it is said of the count and not number by number."""
    by: Dict[str, List[int]] = defaultdict(list)
    for s in doc["sleeves"]:
        if not s["pipe_size"].get("inches"):
            by[str(s["pipe_size"].get("why") or "no size could be read beside it")].append(s["no"])
    out: List[Tuple[Optional[List[int]], str]] = []
    for t, v in sorted(by.items(), key=lambda x: x[1]):
        out.append((None, f"{len(v)} of the {len(doc['sleeves'])} sleeves have no pipe size (\"to confirm\" in the schedule): {t.rstrip('.')}.") if len(v) > 12 else (v, t))
    return out


def from_riser(doc: dict) -> List[Tuple[List[int], str]]:
    """Where the pipe size of a sleeve is from, when it is not printed on the plan: the riser diagram and the storey, the sleeves of one place together."""
    by: Dict[str, List[int]] = defaultdict(list)
    for s in doc["sleeves"]:
        t = size_from(s)
        if t:
            by[t].append(s["no"])
    return sorted(((v, t) for t, v in by.items()), key=lambda x: x[0])


def size_from(s: dict) -> Optional[str]:
    """"size from P-501, 3rd to 4th floor", of a sleeve whose size a riser diagram gives; None when the plan prints it."""
    z = s["pipe_size"]
    return z.get("riser") if z.get("inches") and z.get("riser") and not z.get("on_plan") else None


def _riser_sizes(doc: dict, w: float, f: float) -> Optional[_Block]:
    rows = []
    for nos, t in from_riser(doc):
        rows += _para(f"{E.names(nos)}: {t}.", w, f, gap=3.5)
    return _Block("PIPE SIZES FROM THE RISER DIAGRAMS", rows) if rows else None


def unholed(doc: dict) -> List[Tuple[List[int], str]]:
    """Why the hole of a sleeve whose pipe has a size has none itself, the sleeves of one reason together."""
    by: Dict[str, List[int]] = defaultdict(list)
    for s in doc["sleeves"]:
        if s["pipe_size"].get("inches") and not (s["hole"].get("d_in") or s["hole"].get("w_in")) and s["hole"].get("why"):
            by[str(s["hole"]["why"])].append(s["no"])
    return sorted(((v, t) for t, v in by.items()), key=lambda x: x[0])


def _to_confirm(doc: dict, w: float, f: float) -> Optional[_Block]:
    """One list for all: what is not sure of a pipe's sleeve, then of an outlet, then of a duct or a riser."""
    rows = []
    for nos, t in doubts(doc) + O.groups(doc) + DS.confirms(doc) + AS.confirms(doc):
        rows += _para(f"{E.names(nos)}: {t.rstrip('.')}.", w, f, gap=3.5)
    for nos, t in unholed(doc):
        rows += _para(f"{E.names(nos)}, hole: {t.rstrip('.')}.", w, f, gap=3.5)
    for nos, t in unsized(doc):
        rows += _para(t if nos is None else f"{E.names(nos)}, size: {t.rstrip('.')}.", w, f, gap=3.5)
    n = len({n for v, _t in doubts(doc) for n in v})
    return _Block("TO CONFIRM" + (f"   {n} sleeve{'s' if n > 1 else ''}" if n and not O.rows_of(doc) and not doc.get("ducts") and not doc.get("added") else ""), rows, colour=RED) if rows else None


def _sources(doc: dict, w: float, f: float) -> _Block:
    rows = []
    for s in doc["sheets_used"]:
        lu = s["lineup"]
        ok = lu.get("usable")
        what = "plumbing plan" if s["role"] == "plumbing" else "framing plan"
        t = f"{s['sheet_number']}, {what}: " + ("lined up with the architect's plan" + (f", usual error {lu['rms_in']:.2f} in" if lu.get("rms_in") is not None else "") if ok else "NOT USED, " + after_its_name(s["sheet_number"], re.sub(rf"^{re.escape(str(s['sheet_number']))}\s*:\s*", "", str(lu.get("why_not") or "it could not be lined up"))))
        rows += _para(t, w, f, colour=INK if ok else RED)
    if doc["grids"].get("from"):
        rows += _para(doc["grids"]["from"]["text"], w, f, colour=INK)
    for t, ok in DS.sources(doc):
        rows += _para(t, w, f, colour=INK if ok else RED)
    a = doc["frame"].get("a_sheet")
    rows = _para(f"{a}, the architect's plan: every place is on this plan" if a else "No architect's plan could be used for this floor", w, f, colour=INK if a else RED) + rows
    return _Block("SHEETS USED", rows)


SCHEDULE = (("No.", 27), ("Service", 80), ("Riser", 50), ("Pipe", 50), ("Hole", 50), ("Across the plan", 100), ("Up the plan", 100), ("Known from", 66), ("Decide", 46))
SCHEDULE_W = float(sum(c[1] for c in SCHEDULE))
#: the last column of a schedule with a suggested spread
MOVED = ("From the plan", 78)


def _columns(doc: dict) -> Tuple[Tuple[str, int], ...]:
    return SCHEDULE + ((MOVED,) if SP.done(doc) else ())


def _schedule_w(doc: dict) -> float:
    return float(sum(c[1] for c in _columns(doc)))


def _schedule(doc: dict, w: float, f: float) -> _Block:
    datum = doc["grids"].get("datum")
    cols = [(n, cw * w / _schedule_w(doc)) for n, cw in _columns(doc)]
    lead = f + 1.6

    def head(page, x, y, _w):
        page.rect(x, y - 3, x + w, y + f + 4, (0.90, 0.92, 0.94))
        for name, cw in cols:
            page.text(x + 3, y + f, name, f, INK, bold=True)
            x += cw
        if SP.done(doc):
            page.text(x - 3, y + f + 4 + lead, f"The places of the pipes said to be moved are {SP.MARK}", f, RED, bold=True, anchor="end")
    rows = []
    for s in doc["sleeves"]:
        dims = s.get("dims") or {}
        cells = [str(s["no"]), service_short(s["service"]), riser_words(s), pipe_words(s), hole_words(s), dim_words(dims.get("x"), s["tolerance_in"], datum) or "-",
                 dim_words(dims.get("y"), s["tolerance_in"], datum) or "-", KNOWN.get(s["passes"]["basis"], s["passes"]["basis"]) + (" (?)" if s.get("doubt") else ""), ", ".join(str(n) for n in s["trouble"])]
        if len(cols) > len(SCHEDULE):
            cells.append(f"moved {s['moved']['text']}" if s.get("moved") else "as drawn")
        lines = [wrap(c, f, cw - 5) or [""] for c, (_n, cw) in zip(cells, cols)]
        h = 3.8 + lead * max(len(ln) for ln in lines)

        def ink(page, x, y, _w, lines=lines, h=h, s=s):
            x0 = x
            for j, (ln, (_n, cw)) in enumerate(zip(lines, cols)):
                for k, t in enumerate(ln):
                    warn = j in (3, 4) and s_unsized(s, j)
                    page.text(x + 3, y + f + 0.8 + lead * k, t, f, RED if j == 8 or j == 9 and s.get("moved") or warn or (j == 0 and is_red(s)) else INK, bold=j == 0)
                x += cw
            page.line([(x0, y + h), (x0 + w, y + h)], PALE, 0.4)
        rows.append((h, ink))
    if not rows:
        return _Block("PLUMBING: SLEEVE SCHEDULE", _para("No sleeve is drawn on this floor. " + (doc.get("reason") or ""), w, f))
    return _Block(f"PLUMBING: SLEEVE SCHEDULE   {count_words(doc)}", rows, (f + 5.5 + (lead + 2 if SP.done(doc) else 0), head))


def count_words(doc: dict, where: str = "") -> str:
    """97 sleeves (95 without a pipe size, 95 with their service not known). What a crew cannot drill by yet stands beside the number, not in a list."""
    ss = doc["sleeves"]
    n, bare, who = len(ss), sum(1 for s in ss if not s["pipe_size"].get("inches")), sum(1 for s in ss if str(s["service"]).startswith("one of "))
    more = ([f"{bare} WITHOUT A PIPE SIZE"] if bare else []) + ([f"{who} WITH ITS SERVICE NOT KNOWN" if who == 1 else f"{who} WITH THEIR SERVICE NOT KNOWN"] if who else [])
    return f"{n} sleeve{'s' if n != 1 else ''}{where}" + (" (" + ", ".join(more) + ")" if more else "")


def all_words(doc: dict) -> str:
    """The count of every trade by itself: PLUMBING: 20 sleeves (1 WITHOUT A PIPE SIZE) and 8 outlets of fixtures    MECHANICAL: 5 ducts    SPRINKLER AND STANDPIPE: 1 riser"""
    n = len(O.rows_of(doc))
    pipes = [count_words(doc)] if doc["sleeves"] or not n and not DP.counted(doc) else []
    out = [("PLUMBING", " and ".join(pipes + ([f"{n} outlet of a fixture" if n == 1 else f"{n} outlets of fixtures"] if n else []) + ([DP.counted(doc)] if DP.counted(doc) else [])))] + DS.counted(doc) + AS.counted(doc)
    return "   |   ".join(f"{head}: {t}" for head, t in out)


def riser_words(s: dict) -> str:
    """The riser's name in the schedule: a tag that is on the plan and could not be read is not the same as no tag."""
    return s.get("tag") or s.get("tag_list") or ("not read" if s.get("tag_unread") else "-")


def s_unsized(s: dict, column: int) -> bool:
    """Whether the pipe (3) or the hole (4) of a row still has no size."""
    return not s["pipe_size"].get("inches") if column == 3 else not (s["hole"].get("d_in") or s["hole"].get("w_in"))


def not_placed_groups(doc: dict, settled: bool = False) -> List[Dict[str, Any]]:
    """The pipes that are not placed, those with one reason together, most first. `settled`: those the drawings show to have no hole of their own here."""
    g: Dict[tuple, List[dict]] = defaultdict(list)
    for n in doc["not_placed"]:
        if bool(n.get("settled")) != settled or n.get("drop"):         # (a drop without a hole is on the plan, and in a table of its own)
            continue
        g[(n["sheet"], n["reason"])].append(n)
    out = []
    for (sheet, why), ns in g.items():
        tags = sorted({n["tag"] for n in ns if n.get("tag")})
        bare = [n for n in ns if not n.get("tag")]                               # the pipes without a tag are named beside the tagged ones, by what they carry
        told = [service_word(n["service"]) for n in bare if n.get("service") and "," not in n["service"]]
        names = tags + sorted(set(told))
        names += ["pipe without a tag"] if names and len(told) < len(bare) else []
        out.append({"count": sum(n.get("count") or 1 for n in ns), "names": names, "sheet": sheet, "reason": why})
    return sorted(out, key=lambda r: (-r["count"], str(r["sheet"]), r["reason"]))


def _not_placed(doc: dict, w: float, f: float) -> Optional[_Block]:
    rows = []
    for r in not_placed_groups(doc):
        names = ", ".join(r["names"][:30]) + (f" and {len(r['names']) - 30} more" if len(r["names"]) > 30 else "")
        rows += _para(f"{names or ('pipes' if r['count'] > 1 else 'pipe')}{', ' + str(r['count']) + ' of them' if r['count'] > 1 else ''} ({r['sheet']}): {r['reason']}.", w, f, gap=3.5)
    n = sum(r["count"] for r in not_placed_groups(doc))
    return _Block(f"NOT PLACED   {n} on the plumbing plans", rows) if rows else None


def _settled(doc: dict, w: float, f: float) -> Optional[_Block]:
    rows = []
    for r in not_placed_groups(doc, True):
        names = ", ".join(r["names"][:30]) + (f" and {len(r['names']) - 30} more" if len(r["names"]) > 30 else "")
        rows += _para(f"{names or 'pipe'} ({r['sheet']}): {r['reason']}.", w, f, gap=3.5)
    return _Block("NOT THROUGH THIS SLAB   other ends of pipes, and pipes that start here", rows) if rows else None


def _questions(doc: dict, w: float, f: float) -> Optional[_Block]:
    rows = []
    for t, n in Counter(q["text"] for q in doc["questions"]).items():
        rows += _para(t + (f" (asked at {n} places)" if n > 1 else ""), w, f, gap=3.5)
    return _Block("QUESTIONS NOT YET ANSWERED", rows) if rows else None


# ── the sheet itself ───────────────────────────────────────────────────────

def sketch_words(doc: dict) -> Optional[str]:
    """What stands beside the draft notice of a floor whose holes have no grid dimensions: it is a sketch of which pipes go through, and nothing to lay a hole out by."""
    if (doc.get("grids") or {"status": "proven"})["status"] == "proven" or not (_all(doc) or O.rows_of(doc)):
        return None
    some = bool(doc["grids"].get("lines") or doc["grids"].get("left_out"))
    return (f"SKETCH ONLY: {'the grid lines could not be proven' if some else 'no grid lines were read'}, so the holes have no grid dimensions"
            + ("" if (doc.get("checked") or {}).get("framing") else "; not checked against beams and columns"))


def _border(page: Page, meta: dict, doc: dict, sheet_title: str, plan: bool = True):
    """The frame, the band and the title block, the same on every sheet. The count of sheets is written last."""
    w, h = page.w, page.h
    page.rect(EDGE, EDGE, w - EDGE, h - EDGE, None, INK, 2.2)
    page.rect(EDGE, EDGE, w - EDGE, EDGE + BAND, RED)
    if SP.done(doc):
        page.text(w / 2, EDGE + 16, DRAFT, 15, PAPER, bold=True, anchor="middle")
        page.text(w / 2, EDGE + 30, f"SUGGESTED SPREAD, {SP.MARK.split(', ')[1]}", 12, PAPER, bold=True, anchor="middle")
    else:
        page.text((w) / 2, EDGE + 24, DRAFT, 20, PAPER, bold=True, anchor="middle")
    page.text(EDGE + 14, EDGE + 22, "Do not build from this sheet", 11, PAPER, bold=True)
    if sketch_words(doc):
        lines = wrap(sketch_words(doc), 9.5, w / 2 - EDGE - 14 - width(DRAFT, 20, True) / 2 - 24, True)
        for i, ln in enumerate(lines[:3]):
            page.text(w - EDGE - 14, EDGE + (21 if len(lines) == 1 else 14 if len(lines) == 2 else 10) + 11 * i, ln, 9.5, PAPER, bold=True, anchor="end")
    x = w - EDGE - STRIP
    page.line([(x, EDGE + BAND), (x, h - EDGE)], INK, 1.6)
    # title block, from the foot up
    y = h - EDGE - 262
    page.line([(x, y), (w - EDGE, y)], INK, 1.6)
    page.text(x + 10, y + 13, "Space for the engineer's stamp and remarks (left empty)", 7.4, GREY)
    y += 104
    page.line([(x, y), (w - EDGE, y)], INK, 0.8)
    for i, ln in enumerate(wrap(meta.get("project") or "Project", 16, STRIP - 20, True)[:2]):
        page.text(x + 10, y + 20 + 18 * i, ln, 16, INK, bold=True)
    if meta.get("address"):
        page.text(x + 10, y + 53, wrap(meta["address"], 9, STRIP - 20)[0], 9, GREY)
    y += 60
    page.line([(x, y), (w - EDGE, y)], INK, 0.8)
    page.text(x + 10, y + 12, "SLEEVE SHOP DRAWING", 8, GREY, bold=True)
    if SP.done(doc):
        page.text(w - EDGE - 10, y + 12, f"RISER PIPES SPREAD: {SP.MARK}", 8, RED, bold=True, anchor="end")
    page.text(x + 10, y + 32, sheet_title, 17, INK, bold=True)
    y += 42
    page.line([(x, y), (w - EDGE, y)], INK, 0.8)
    split = w - EDGE - 134
    page.line([(split, y), (split, h - EDGE)], INK, 0.8)
    cw = (STRIP - 134) / 3
    for i, (a, b) in enumerate((("DATE", meta.get("date") or ""), ("SCALE", "none" if not plan or not doc["frame"].get("ppi") else scale_words(doc["frame"]["ppi"]) + ("" if measured(doc) else ", not for layout")), ("DRAWN BY", "LeveLog, from the sheets listed"))):
        page.text(x + 10 + cw * i, y + 11, a, 6.8, GREY, bold=True)
        for j, ln in enumerate(wrap(b, 8.6, cw - 12)[:2]):
            page.text(x + 10 + cw * i, y + 23 + 10 * j, ln, 8.6, INK)
        if i:
            page.line([(x + cw * i, y), (x + cw * i, y + 38)], INK, 0.5)
    page.line([(x, y + 38), (split, y + 38)], INK, 0.5)
    page.text(x + 10, y + 50, DRAFT, 9.2, RED, bold=True)
    page.text(split + 67, y + 34, number_of(doc["floor"]), 26 if len(number_of(doc["floor"])) < 7 else 17, INK, bold=True, anchor="middle")
    return split + 67, y + 50


def _scale_bar(page: Page, x: float, y: float, ppi: float):
    f = 12 * ppi
    for i, (a, b) in enumerate(((0, 5), (5, 10), (10, 20))):
        page.rect(x + a * f, y, x + b * f, y + 5, INK if i % 2 == 0 else PAPER, INK, 0.6)
    for a in (0, 5, 10, 20):
        page.text(x + a * f, y + 14, f"{a}'", 7.6, INK, anchor="middle")


def measured(doc: dict) -> bool:
    """Whether the sheet gives dimensions: without them it carries no scale bar, for nobody may lay out a hole by it."""
    return doc["grids"]["status"] == "proven" and any(s.get("dims") for s in _all(doc) + O.rows_of(doc))


def _plan_title(page: Page, plan: _Plan, x: float, y: float, text: str, sub: str, bar: bool = True, more: Sequence[Tuple[str, Any]] = (), wide: float = 0.0) -> float:
    """`more`: what stands beside it, [(words, colour)], a red one bold; the title and they are no wider than `wide`. Gives back the foot of the lowest line."""
    page.text(x, y + 16, text, 17, INK, bold=True)
    w = max(width(text, 17, True), 250)
    page.line([(x, y + 21), (x + w, y + 21)], INK, 1.6)
    page.text(x, y + 33, sub, 9.5, INK)
    if bar:
        _scale_bar(page, x + max(w, width(sub, 9.5)) + 40, y + 14, plan.ppi)
    if not more:
        return y + 33
    x2 = x + max(w, width(sub, 9.5)) + 40 + (20 * 12 * plan.ppi + 40 if bar else 0)
    lines = [(ln, 11.5 if c is RED else 9.5, c) for t, c in more for ln in wrap(t, 11.5 if c is RED else 9.5, x + wide - x2, c is RED)]
    high = sum(size + 3.5 for _ln, size, _c in lines)
    foot = min(max(y + 33 - high, y - 4), page.h - EDGE - 8 - high)      # on the title's own line; many short lines go on under it, never off the sheet
    for ln, size, c in lines:
        foot += size + 3.5
        page.text(x2, foot, ln, size, c, bold=c is RED)
    return max(foot, y + 33)


def _goes_on(paper, w: float, h: float) -> bool:
    return w <= paper[1] - 2 * EDGE - STRIP and h <= paper[2] - 2 * EDGE - BAND


def _paper(plan: _Plan) -> Tuple[str, float, float]:
    w = plan.box[2] - plan.box[0] + 2 * AROUND
    h = plan.box[3] - plan.box[1] + 2 * AROUND + 34
    for p in PAPERS:
        if _goes_on(p, w, h):
            return p
    return "to its own size", max(w + 2 * EDGE + STRIP, 2592.0), max(h + 2 * EDGE + BAND, 1728.0)


def sheets(doc: dict, under: Dict[str, bytes], meta: Optional[dict] = None) -> Dict[str, Any]:
    """{"pages": [Page], "titles": [..], "paper", "conflicts": what could not be written clear of the rest}. `meta`: {project, address, date}. A floor whose walls were
    not read, and that has no dimension to be held to a scale by, is drawn as large as its own paper takes it without another sheet."""
    made = _sheets(doc, under, meta)
    plan = made["plan"]
    if plan is None or not walls_unread(doc) or measured(doc) or not (plan.arch or plan.arch_picture or plan.rooms):
        return made
    now, paper = plan.ppi / 6.0, (made["paper"], made["pages"][0].w, made["pages"][0].h)
    w, h = plan.box[2] - plan.box[0], plan.box[3] - plan.box[1]
    for s in reversed([s for s in SCALES if s > now * 1.01]):
        k = s / now
        if _goes_on(paper, k * w + 2 * AROUND_BARE, k * h + 2 * AROUND_BARE + 34):
            big = _sheets(doc, under, meta, k, paper)
            if len(big["pages"]) <= len(made["pages"]) and len(big["conflicts"]) <= len(made["conflicts"]):
                return big
    return made


def _sheets(doc: dict, under: Dict[str, bytes], meta: Optional[dict] = None, k: float = 1.0, paper: Optional[tuple] = None) -> Dict[str, Any]:
    if k != 1.0:
        doc = _larger(doc, k)
    meta = dict(meta or {})
    pages: List[Page] = []
    titles: List[str] = []
    marks = []

    def new(title: str, paper) -> Page:
        p = Page(paper[1], paper[2])
        marks.append(_border(p, meta, doc, title, plan is not None and not pages))
        pages.append(p)
        titles.append(title)
        return p
    plan = _Plan(doc, under, k) if doc["frame"].get("ppi") and doc["frame"].get("a_page_id") else None
    around = plan.around if plan else AROUND
    if plan and not (plan.rooms or plan.frame or _all(doc) or doc["frame_members"] or O.points(doc) or DP.points(doc)):
        plan = None                                       # nothing of the floor could be read: a sheet that says so, not an empty plan
    paper = paper or (_paper(plan) if plan else PAPERS[0])
    first = new(title_of(doc), paper)
    w, h = paper[1], paper[2]
    left, right, top, foot = EDGE, w - EDGE - STRIP, EDGE + BAND, h - EDGE
    notes = {"tags": [], "dims": [], "conflicts": [], "left": []}
    below = top + 20
    if plan:
        bw, bh = plan.box[2] - plan.box[0], plan.box[3] - plan.box[1]
        x0 = left + (right - left - bw) / 2
        spare = foot - top - (bh + 2 * around + 34)
        y0 = top + around + (0 if spare > 150 else spare / 2)
        plan.put(x0, y0)
        taken = T.Taken((left + 6, top + 4, right - 6, y0 + bh + around - 4))
        plan.underlay(first)
        plan.members(first, taken)
        plan.grid(first, taken)
        notes = annotate(plan, taken)
        _draw_notes(first, plan, notes)
        plan.names(first, taken)
        e = doc.get("electric")
        end = _plan_title(first, plan, left + 26, y0 + bh + around, title_of(doc), f"SCALE {scale_words(plan.ppi)}{'' if measured(doc) else ', not for layout'}   |   Holes through the {doc['floor']['slab']}, seen from above{'. Riser pipes spread: ' + SP.MARK if SP.done(doc) else ''}", measured(doc),
                          [(all_words(doc), INK)] + ([(plan.arch_words, INK)] if plan.arch_words else []) + [(t, RED) for t in lacks(doc)] + ([(f"{e['head']}. {e['text']}", RED)] if e else []), right - left - 52)
        below = end + 19
    else:
        first.text(left + 26, top + 60, f"NO SLEEVE PLAN OF THE {doc['floor']['label'].upper()} CAN BE DRAWN", 20, RED, bold=True)
        below = top + 78
        for ln in wrap(_cap(doc.get("reason") or "no plan of this floor could be used."), 13, right - left - 60):
            first.text(left + 26, below + 13, ln, 13, INK)
            below += 18
        for ln in wrap(f"{doc['electric']['head']}. {doc['electric']['text']}", 13, right - left - 60, True) if doc.get("electric") else ():
            first.text(left + 26, below + 13, ln, 13, RED, bold=True)
            below += 18
        below += 30
    sw = STRIP - 24

    def beside(f):
        red = doc["hole_rule"]["source"] == "none"
        return ([_legend(doc, sw, f)] if doc["sleeves"] or plan else []) + [_Block("SIZE OF THE HOLES", _para(rule_words(doc["hole_rule"]), sw, f, colour=RED if red else INK)), _decide(doc, sw, f),
                _Block("NOTES", [r for i, t in enumerate(note_lines(doc, left=notes["left"]), 1) for r in _para(t, sw, f, lead=f"{i}.")]), _sources(doc, sw, f)]

    @lru_cache(None)
    def lists(f):
        cw = _schedule_w(doc) * f / 8.4
        d = DS.blocks(doc, cw, f)
        o = O.blocks(doc, cw, f)
        return cw, [_schedule(doc, cw, f)] + [b for b in (o["schedule"], *d["schedules"], *AS.blocks(doc, cw, f), _to_confirm(doc, cw, f), DP.block(doc, cw, f), _riser_sizes(doc, cw, f), _not_placed(doc, cw, f), o["open"], d["open"], _questions(doc, cw, f), _settled(doc, cw, f), d["settled"], o["notes"]) if b]

    def spots(page, cw, y):
        n = max(int((right - left - 26) // (cw + 26)), 1)
        return [[page, left + 26 + i * (cw + 26), y, cw, foot - 14] for i in range(n)]
    strip = [right + 12, top + 10, sw, foot - 272]
    f = next((f for f in LETTERS if not _flow(beside(f), [[_Blank(), *strip]])), LETTERS[-1])
    rest = _flow(beside(f), [[first, *strip]])
    f = next((f for f in LETTERS if not _flow(lists(f)[1], spots(_Blank(), lists(f)[0], below))), None) if foot - below > 90 else None
    cw, more = lists(LETTERS[-1])
    if f:
        _flow(lists(f)[1], spots(first, lists(f)[0], below))
        more = []
    else:                                                 # the schedules beside their plan, all of them or the pipes' alone, when they go there; the rest on the next sheet
        n = sum(1 for b in more if _is_table(b))
        got = next(((g, k) for k in dict.fromkeys((n, 1)) for g in LETTERS if k and foot - below > 90 and not _flow(lists(g)[1][:k], spots(_Blank(), lists(g)[0], below))), None)
        if got:
            g, k = got
            _flow(lists(g)[1][:k], spots(first, lists(g)[0], below))
            more = more[k:]
        elif foot - below > 160:                          # else as much of the schedule as goes there, on under the same heading on the next sheet
            more = _flow(more, spots(first, cw, below))
    if rest or more:
        # what is left goes on the smallest sheet that holds it, under a name that says what is there
        title = "SCHEDULE AND LISTS" if any(_is_table(b) for b in more) else "LISTS" if more else "NOTES"
        small = next((p for p in SMALL + PAPERS if p[1] <= paper[1] and _holds(p, rest, more, cw, sw)), paper)
        right, foot = small[1] - EDGE - STRIP, small[2] - EDGE
        strip = [right + 12, top + 10, sw, foot - 272]
        free: List[List[float]] = []

        def column():
            if not free:
                free.extend(spots(new(title, small), cw, top + 16))
            return free.pop(0)
        if rest:
            page = new(title, small)
            _flow(rest, [[page, *strip]])
            free.extend(spots(page, cw, top + 16))
        _flow(more, [], column)
    for p, (x, y) in zip(pages, marks):
        p.text(x, y, f"SHEET {pages.index(p) + 1} OF {len(pages)}", 7.6, GREY, bold=True, anchor="middle")
    return {"pages": pages, "titles": titles, "paper": paper[0], "conflicts": notes["conflicts"], "notes": notes, "plan": plan}


#: sheets for lists alone
SMALL = (("11 x 17 in", 1224.0, 792.0), ("18 x 24 in", 1728.0, 1296.0))


def _is_table(b: _Block) -> bool:
    """A trade's table of holes; what stands in place of the electric one is one of them."""
    return "SCHEDULE" in b.title or b.title.startswith("ELECTRIC")


def _holds(paper, rest: Sequence[_Block], more: Sequence[_Block], cw: float, sw: float) -> bool:
    """Whether one sheet of this paper takes the notes that are left in its strip and the lists beside it."""
    right, foot, top = paper[1] - EDGE - STRIP, paper[2] - EDGE, EDGE + BAND
    n = int((right - EDGE - 26) // (cw + 26))
    if rest and _flow(rest, [[_Blank(), right + 12, top + 10, sw, foot - 272]]):
        return False
    return not more or n >= 1 and not _flow(more, [[_Blank(), EDGE + 26 + i * (cw + 26), top + 16, cw, foot - 14] for i in range(n)])


def beside_page(doc: dict, under: Dict[str, bytes], meta: Optional[dict] = None) -> Optional[Page]:
    """The app's sleeves and the job's own holes over one another, for the screen of the people who run the job: it is in no file that is handed on."""
    c = doc.get("comparison")
    if not c or not doc["frame"].get("ppi"):
        return None
    plan = _Plan(doc, under)
    paper = _paper(plan)
    page = Page(paper[1], paper[2])
    _border(page, dict(meta or {}), doc, "BESIDE THE JOB'S SLEEVE SHEET")
    plan.put(EDGE + (page.w - 2 * EDGE - STRIP - (plan.box[2] - plan.box[0])) / 2, EDGE + BAND + AROUND)
    plan.underlay(page)
    plan.members(page)
    plan.names(page)
    by_no = {s["no"]: s for s in doc["sleeves"]}
    green, amber = (0.05, 0.50, 0.24), (0.85, 0.45, 0.0)
    same, place, extra, unsaid = set(c["same"]), set(c.get("place_only") or ()), set(c["extra"]), set(c.get("not_compared") or ())
    blue, grey = (0.10, 0.35, 0.75), (0.45, 0.45, 0.45)
    for m in c.get("other_trades") or ():
        x, y = plan.at(m["at_pt"])
        if EDGE + 8 < x < page.w - EDGE - STRIP - 8 and EDGE + BAND + 8 < y < page.h - EDGE - 8:
            page.circle(x, y, 4.2, None, grey, 0.8)
    out = 0
    for m in c["missing"]:
        x, y = plan.at(m["at_pt"])
        if not (EDGE + 8 < x < page.w - EDGE - STRIP - 8 and EDGE + BAND + 8 < y < page.h - EDGE - 8):
            out += 1
            continue
        page.circle(x, y, 4.2, None, RED, 1.1)
    for ms, col in ((c.get("outlets") or (), blue), (c.get("perhaps") or (), grey)):
        for m in ms:
            x, y = plan.at(m["at_pt"])
            if EDGE + 8 < x < page.w - EDGE - STRIP - 8 and EDGE + BAND + 8 < y < page.h - EDGE - 8:
                page.circle(x, y, 4.2, None, col, 1.1)
    for m in c["moved"]:
        x, y = plan.at(by_no[m["no"]]["at_pt"])
        q = (x + m["dx_in"] * plan.ppi, y + m["dy_in"] * plan.ppi)
        page.line([(x, y), q], amber, 1.0)
        page.circle(*q, 3.4, None, amber, 1.0)
    for n, s in by_no.items():
        x, y = plan.at(s["at_pt"])
        col = green if n in same else blue if n in place else grey if n in unsaid else INK if n in extra else amber
        page.rect(x - 2.4, y - 2.4, x + 2.4, y + 2.4, col)
    x = page.w - EDGE - STRIP + 12
    y = EDGE + BAND + 20
    rows = [(green, "square", f"Same place, same service: {len(same)}"), (blue, "square", f"A hole at its place; which pipe is not known here: {len(place)}"),
            (amber, "square", f"Moved: {len(c['moved'])}. The line runs to where the job's sheet has it"), (grey, "square", f"Could not be compared (no service or size): {len(unsaid)}"), (INK, "square", f"Only in this drawing: {len(extra)}"),
            (RED, "ring", f"Only on the job's sleeve sheet: {len(c['missing'])}" + (f", {out} of them off this page" if out else "")), (grey, "ring", f"Its holes for ducts and other trades: {len(c.get('other_trades') or ())}"
                                                                                                                                                       + (f"; near sleeves that could not be compared: {len(c['perhaps'])}" if c.get("perhaps") else ""))]
    rows += [(blue, "ring", f"Where this drawing has the outlet of a fixture (F-): {len(c['outlets'])}")] if c.get("outlets") else []
    page.text(x, y, "WHAT THE MARKS MEAN", 9.5, INK, bold=True)
    for i, (col, kind, t) in enumerate(rows):
        yy = y + 20 + 16 * i
        page.rect(x + 3, yy - 6, x + 8, yy - 1, col) if kind == "square" else page.circle(x + 5.5, yy - 3.5, 4.2, None, col, 1.1)
        page.text(x + 18, yy, t, 8.4, INK)
    for i, ln in enumerate(wrap(c["text"] + " The job's sheet was laid beside this drawing after it was made.", 8.4, STRIP - 24)):
        page.text(x, y + 30 + 16 * len(rows) + 11 * i, ln, 8.4, INK)
    _plan_title(page, plan, EDGE + 26, plan.on[3] + AROUND, title_of(doc), f"SCALE {scale_words(plan.ppi)}   |   against {c['sheet'].get('sheet_number') or 'the job sleeve sheet'}", measured(doc))
    return page


def cover_page(docs: Sequence[dict], meta: Optional[dict] = None) -> Page:
    """The floors that have no drawing, one line each with the reason: in place of an empty sheet for every one of them."""
    meta = dict(meta or {})
    page = Page(PAPERS[0][1], PAPERS[0][2])
    blank = {"floor": {"key": "LIST", "label": "floors without a drawing"}, "frame": {}}
    _border(page, meta, blank, "FLOORS WITHOUT A DRAWING")
    x, w = EDGE + 26, page.w - 2 * EDGE - STRIP - 60
    y = EDGE + BAND + 40
    page.text(x, y, "FLOORS WITHOUT A DRAWING", 20, INK, bold=True)
    y += 30
    for d in docs:
        page.text(x, y + 12, _cap(d["floor"]["label"]), 13, INK, bold=True)
        for ln in wrap(_cap(d.get("reason") or "no pipe could be shown to go through this slab."), 12, w - 150):
            page.text(x + 150, y + 12, ln, 12, INK)
            y += 16
        n = d["counts"]["not_placed"]
        if n:
            page.text(x + 150, y + 12, f"{n} pipe{'s' if n > 1 else ''} or mark{'s' if n > 1 else ''} on its plumbing plans {'are' if n > 1 else 'is'} not placed: the reasons are in the workbook and on the screen.", 12, INK)
            y += 16
        n = ((d.get("duct_info") or {}).get("counts") or {}).get("not_placed")
        if n:
            page.text(x + 150, y + 12, f"{n} duct{'s' if n > 1 else ''} or riser{'s' if n > 1 else ''} on its mechanical and sprinkler plans {'are' if n > 1 else 'is'} not placed: the reasons are in the workbook and on the screen.", 12, INK)
            y += 16
        for r in d.get("added_open") or ():
            for ln in wrap(f"{r['no']}, {r['service']}: put through this floor by a person, and its place here is not shown: {r['why']}.", 12, w - 150):
                page.text(x + 150, y + 12, ln, 12, RED)
                y += 16
        y += 10
        page.line([(x, y), (x + w, y)], PALE, 0.6)
        y += 6
    e = next((d["electric"] for d in docs if d.get("electric")), None)
    if e:
        for ln in wrap(f"{AS.NOT_IN}. {AS.seen_words(e['status'], e)} The electrician must give the place and size of each.{' ' + e['elsewhere'] if e.get('elsewhere') else ''}", 13, w, True):
            page.text(x, y + 16, ln, 13, RED, bold=True)
            y += 18
        y += 8
    left = meta.get("unnamed_sheets") or next((d["unnamed_sheets"] for d in docs if d.get("unnamed_sheets")), None)
    if left:
        from lib import plan_sleeve_ducts as DU
        page.text(x, y + 22, "PLUMBING PLANS THAT WERE NOT USED", 14, INK, bold=True)
        y += 34
        for ln in wrap("No drawing was made from these. " + ". ".join(DU.unused_said(u) for u in left) + ".", 12, w):
            page.text(x, y + 12, ln, 12, INK)
            y += 16
    return page


def pdf(docs: Sequence[dict], under: Dict[str, bytes], meta: Optional[dict] = None) -> bytes:
    """One file for one floor or for several."""
    pages = [p for d in docs for p in sheets(d, under, meta)["pages"]]
    name = (meta or {}).get("project") or "Project"
    what = docs[0]["floor"]["label"] if len(docs) == 1 else "all floors"
    return write(pages, f"Sleeve shop drawing, {what}, {name}", DRAFT)


#: a hole that is drawn already, on the picture of a question
_DRAWN = (0.45, 0.45, 0.45)


def place_page(doc: dict, under: Dict[str, bytes]) -> Optional[Tuple[Page, Tuple[float, float]]]:
    """The picture a person puts a riser on: the plan and its grid lines. The holes that are drawn already are laid over it by the screen, large enough to read at
    every size (lib.plan_sleeve_shafts.map_of). (the page, the place of the plan at its corner)"""
    if not doc["frame"].get("ppi") or not doc["frame"].get("a_page_id"):
        return None
    plan = _Plan(doc, under)
    page = _ends(doc, plan, (), False)
    return page, (-plan.dx, -plan.dy)


def ends_page(doc: dict, under: Dict[str, bytes], choices: Sequence[dict]) -> Optional[Page]:
    """A picture for one question: the plan with each pipe end that has no tag, numbered as the buttons are. It is no sheet and carries no sleeve."""
    if not doc["frame"].get("ppi") or not choices:
        return None
    return _ends(doc, _Plan(doc, under), choices)


def _ends(doc: dict, plan: "_Plan", choices: Sequence[dict], marks: bool = True) -> Page:
    plan.put(20, 40)
    page = Page(plan.box[2] - plan.box[0] + 40, plan.box[3] - plan.box[1] + 60)
    plan.underlay(page)
    plan.members(page)
    page.rect(0, 0, page.w, 26, RED)
    page.text(page.w / 2, 18, DRAFT, 14, PAPER, bold=True, anchor="middle")
    held = [(s["at_pt"], str(s["no"])) for s in list(doc["sleeves"]) + list(doc.get("ducts") or ()) + list(doc.get("added") or ())] if marks else []
    for p, no in held:                                   # the holes that are drawn already: what is asked about is seen beside them
        x, y = plan.at(p)
        page.rect(x - 2.2, y - 2.2, x + 2.2, y + 2.2, None, _DRAWN, 0.9)
        page.text(x + 3.4, y - 2.6, no, 5.2, _DRAWN)
    if held:
        page.rect(22, page.h - 15, 26.4, page.h - 10.6, None, _DRAWN, 0.9)
        page.text(31, page.h - 10.6, "a hole that is drawn already, with its number on the sheet", 7.5, _DRAWN)
    for i, c in enumerate(choices, 1):
        for p in c.get("at_pts") or [c["at_pt"]]:
            x, y = plan.at(p)
            page.circle(x, y, 3.4, PAPER, colour_of(c.get("service") or ""), 1.6)
    done: List[Tuple[float, float]] = []
    for i, c in ((c.get("n") or i, c) for i, c in enumerate(choices, 1)):
        x, y = plan.at(c["at_pt"])
        spots = [(x + r * math.cos(a), y + r * math.sin(a)) for r in (15, 26, 38, 52, 68) for a in (0, math.pi, -math.pi / 2, math.pi / 2, -math.pi / 4, math.pi / 4, 3 * math.pi / 4, -3 * math.pi / 4)]
        pts = [plan.at(p) for q in choices for p in q.get("at_pts") or [q["at_pt"]]]
        x1, y1 = next((p for p in spots if all(math.dist(p, q) > 19 for q in done) and all(math.dist(p, q) > 12 for q in pts)), spots[-1])
        done.append((x1, y1))
        page.line([(x, y), (x1, y1)], INK, 0.7)
        page.circle(x1, y1, 9, INK)
        page.text(x1, y1 + 3.8, str(i), 10.5, PAPER, bold=True, anchor="middle")
    return page


def picture(data: bytes, page: int, wide: int, box: Optional[T.Box] = None, colours: int = 96) -> Tuple[bytes, int, int]:
    """One sheet of a made PDF as a PNG `wide` dots across: (its bytes, width, height). `box`: only that part of the sheet, under the sheet's own red band."""
    import io
    import pypdfium2 as pdfium
    from PIL import Image
    from lib.pdfium_lock import PDFIUM_LOCK
    with PDFIUM_LOCK:
        f = pdfium.PdfDocument(data)
        try:
            p = f[page]
            w, h = p.get_size()
            if box is None:
                im = p.render(scale=wide / w).to_pil().convert("RGB")
            else:
                x0, y0, x1, y1 = box
                k = wide / (x1 - x0)
                part = p.render(scale=k, crop=(x0, h - y1, w - x1, y0)).to_pil().convert("RGB")
                half = min((x1 - x0) / 2, w / 2 - EDGE - 2)
                band = p.render(scale=k, crop=(w / 2 - half, h - EDGE - BAND + 2, w / 2 - half, EDGE + 2)).to_pil().convert("RGB")
                im = Image.new("RGB", (part.width, part.height + band.height), tuple(int(255 * c) for c in RED))
                im.paste(band, ((part.width - band.width) // 2, 0))
                im.paste(part, (0, band.height))
        finally:
            f.close()
    im = im.quantize(colours, method=2, dither=0)
    out = io.BytesIO()
    im.save(out, "PNG", compress_level=6)
    return out.getvalue(), im.width, im.height


__all__ = ["unsized", "sheets", "pdf", "picture", "ends_page", "place_page", "dim_words", "hole_words", "pipe_words", "size_from", "from_riser", "tag_words", "rule_words", "note_lines", "not_placed_groups", "service_word", "code_of", "colour_of",
           "number_of", "title_of", "plan_alone", "beside_page", "cover_page", "clear_words", "sketch_words", "not_held", "riser_words", "doubts", "day_words", "day_of", "in_plain_words", "service_short", "scale_words", "feet", "step_of", "KNOWN", "DRAFT", "SERVICES"]
