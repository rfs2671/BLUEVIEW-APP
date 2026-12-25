"""A plan sheet drawn with known doors, and the whole way from it to the "What to order" page: a helper of the door
tests. Synthetic drawings only. `mode`: "" (a PDF with no layers), "doors" (a door layer, no tag layer) or "ncs" (door,
door tag, window and wall layers)."""
import math
import re

import fitz

MODES = ("", "doors", "ncs")
PPI = 1.5                       # 1/4" = 1'-0"
SCALES = {1.5: '1/4" = 1\'-0"', 2.25: '3/8" = 1\'-0"', 3.0: '1/2" = 1\'-0"'}
LAYERS = {"": {}, "doors": {"door": "DOORS"},
          "ncs": {"door": "XR|A-Door", "iden": "XR|A-Door-Iden", "glaz": "XR|A-Glaz", "wall": "XR|A-Wall"}}


class Sheet:
    """Drawn in inches from a cell's origin, along its wall (x) and off it (y), turned with the cell."""

    def __init__(self, mode="", width=2400, height=1700, layers=None, ppi=PPI):
        self.doc, self.mode, self.ppi = fitz.open(), mode, ppi
        self.page = self.doc.new_page(width=width, height=height)
        self.layers = {k: self.doc.add_ocg(v) for k, v in (layers or LAYERS[mode]).items()}
        self.page.insert_text((width - 300, height - 30), "SCALE: " + SCALES[ppi], fontsize=9)
        self.origin, self.turn, self.pen = (0.0, 0.0), 0, 0.6
        self.thick = 5.0                                        # of the walls, inches

    def cell(self, x, y, turn=0):
        self.origin, self.turn = (x, y), turn
        return self

    def at(self, x, y):
        a = math.radians(self.turn)
        x, y = x * self.ppi, y * self.ppi
        return fitz.Point(self.origin[0] + x * math.cos(a) - y * math.sin(a),
                          self.origin[1] + x * math.sin(a) + y * math.cos(a))

    # ── strokes ──
    def line(self, p, q, layer="door", pen=None):
        self.page.draw_line(self.at(*p), self.at(*q), color=(0, 0, 0), width=pen or self.pen, oc=self.layers.get(layer, 0))

    def poly(self, pts, layer="door", pen=None, closed=True):
        for p, q in zip(pts, pts[1:] + (pts[:1] if closed else [])):
            self.line(p, q, layer, pen)

    def leaf(self, hinge, deg, length, side=1, layer="door"):
        a = math.radians(deg)
        u, t = (math.cos(a), math.sin(a)), 1.5 * side
        tip = (hinge[0] + u[0] * length, hinge[1] + u[1] * length)
        self.poly([hinge, tip, (tip[0] - u[1] * t, tip[1] + u[0] * t), (hinge[0] - u[1] * t, hinge[1] + u[0] * t)], layer)

    def arc(self, c, r, a0, a1, layer="door"):
        pts = [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * k / 18)),
                c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * k / 18))) for k in range(19)]
        self.poly(pts, layer, 0.35, closed=False)

    def curve(self, c, r, a0, a1, layer="door"):
        """A quarter circle drawn as one curve."""
        u, v = ((math.cos(math.radians(a)), math.sin(math.radians(a))) for a in (a0, a1))
        p, q, k = (c[0] + r * u[0], c[1] + r * u[1]), (c[0] + r * v[0], c[1] + r * v[1]), 0.5523 * r
        self.page.draw_bezier(self.at(*p), self.at(p[0] + k * v[0], p[1] + k * v[1]),
                              self.at(q[0] + k * u[0], q[1] + k * u[1]), self.at(*q), color=(0, 0, 0), width=0.35,
                              oc=self.layers.get(layer, 0))

    def dashes(self, c, r, a0, a1, layer="door", n=11):
        """A quarter circle drawn as `n` short lines with gaps between them."""
        for k in range(n):
            p, q = (math.radians(a0 + (a1 - a0) * (k + part) / n) for part in (0.0, 0.6))
            self.line((c[0] + r * math.cos(p), c[1] + r * math.sin(p)), (c[0] + r * math.cos(q), c[1] + r * math.sin(q)),
                      layer, 0.25)

    def outline(self, pts, layer="door", pen=0.5, fill=None):
        """One closed path."""
        self.page.draw_polyline([self.at(*p) for p in pts], color=(0, 0, 0), fill=fill, width=pen, closePath=True,
                                oc=self.layers.get(layer, 0))

    def box(self, x, y, words, layer="iden", shape="box"):
        """A mark in a box or in a circle."""
        c = self.at(x, y)
        if shape == "box":
            self.page.draw_rect(fitz.Rect(c.x - 13, c.y - 6.25, c.x + 13, c.y + 6.25), color=(0, 0, 0), width=0.6,
                                oc=self.layers.get(layer, 0))
        else:
            self.page.draw_circle(c, 10, color=(0, 0, 0), width=0.6, oc=self.layers.get(layer, 0))
        self.page.insert_text((c.x - fitz.get_text_length(words, fontsize=7) / 2, c.y + 2.5), words, fontsize=7)

    def wall(self, x0, x1, y0=None, y1=0.0):
        y0 = -self.thick if y0 is None else y0
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "wall", 1.4)

    def walls(self, gap, run=30.0):
        """The wall on both sides of a doorway `gap` inches wide that starts at 0."""
        self.wall(-run, 0.0)
        self.wall(gap, gap + run)

    def text(self, x, y, words, size=8):
        p = self.at(x, y)
        self.page.insert_text((p.x - fitz.get_text_length(words, fontsize=size) / 2, p.y + 3), words, fontsize=size)

    def oval(self, x, y, words):
        """A door tag: on the door tag layer where the sheet has one."""
        c, w, h = self.at(x, y), 29.0, 12.5
        r = h / 2
        x0, x1, k = c.x - w / 2 + r, c.x + w / 2 - r, 0.5523 * r
        sh = self.page.new_shape()
        sh.draw_line((x0, c.y - r), (x1, c.y - r))
        sh.draw_bezier((x1, c.y - r), (x1 + k, c.y - r), (x1 + r, c.y - k), (x1 + r, c.y))
        sh.draw_bezier((x1 + r, c.y), (x1 + r, c.y + k), (x1 + k, c.y + r), (x1, c.y + r))
        sh.draw_line((x1, c.y + r), (x0, c.y + r))
        sh.draw_bezier((x0, c.y + r), (x0 - k, c.y + r), (x0 - r, c.y + k), (x0 - r, c.y))
        sh.draw_bezier((x0 - r, c.y), (x0 - r, c.y - k), (x0 - k, c.y - r), (x0, c.y - r))
        sh.finish(color=(0, 0, 0), width=0.6, closePath=False, oc=self.layers.get("iden", 0))
        sh.commit()
        self.page.insert_text((c.x - fitz.get_text_length(words, fontsize=8) / 2, c.y + 3), words, fontsize=8)

    # ── doors, each in its own doorway starting at 0 ──
    def door(self, w, text=None, tag=None, hand=1, x=0.0, walls=True, swing=True, deg=90):
        """A leaf open `deg` degrees, with its swing. `hand` 1: hinged at the left jamb."""
        if walls:
            self.walls(w)
        hinge = x if hand == 1 else x + w
        at = deg if hand == 1 else 180 - deg
        self.leaf((hinge, 0), at, w, -hand)
        if swing:
            self.arc((hinge, 0), w, 0 if hand == 1 else 180, at)
        self.says(x + w / 2, w * 0.45 + 5, text, tag)

    def says(self, x, y, text, tag):
        if text:
            self.text(x, y, text)
        if tag:
            self.oval(x, y + (16 if text else 8), tag)

    def line_door(self, w, text=None, tag=None):
        """The leaf drawn as one line, with its swing."""
        self.walls(w)
        self.line((0, 0), (0, w))
        self.arc((0, 0), w, 0, 90)
        self.says(w / 2, w * 0.45 + 5, text, tag)

    def pair(self, w, text=None, tag=None, other=None, egress=False):
        """Two leaves that meet: `w` each, or `w` and `other`; `egress`: they swing to opposite sides."""
        b = other or w
        gap = w + b
        self.walls(gap)
        self.leaf((0, 0), 90, w, -1)
        self.arc((0, 0), w, 0, 90)
        if egress:
            self.leaf((gap, -5), -90, b, -1)
            self.arc((gap, -5), b, 180, 270)
        else:
            self.leaf((gap, 0), 90, b, 1)
            self.arc((gap, 0), b, 180, 90)
        self.says(gap / 2, w * 0.45 + 5, text, tag)

    def folding(self, w, text=None, tag=None):
        """One folding door: two panels hinged to each other, standing in a V."""
        self.walls(w)
        p, a = w / 2, math.radians(60)
        self.leaf((0, 0), 60, p, 1)
        self.leaf((2 * p * math.cos(a), 0), 120, p, -1)
        self.says(w / 2, w * 0.45 + 5, text, tag)

    def sliding(self, w, overlap=1.0, text=None, tags=(), layer="door"):
        """Two panels `w` wide on two tracks in one doorway; `overlap` 0: end to end on one track."""
        gap = 2 * w - overlap
        self.walls(gap)
        self.leaf((0, -4.5), 0, w, 1, layer)
        self.leaf((w - overlap, -2.4 if overlap else -4.5), 0, w, 1, layer)
        if text:
            self.text(gap / 2, 12, text)
        for k, t in enumerate(tags):
            self.oval(gap * (0.25 + 0.5 * k) if len(tags) > 1 else gap / 2, 14, t)

    def read(self, tmp_path, name="sheet"):
        from lib.plan_page import PlanPage
        path = str(tmp_path / f"{name}.pdf")
        self.doc.save(path)
        return PlanPage(path, 1)


def schedule(widths, name="DOOR SCHEDULE", **more):
    """{mark: width cell} as a read door schedule."""
    heads = ("MARK", "WIDTH", "HEIGHT") + (("REMARKS",) if more else ())
    return {"name": name, "tier": "schedule_cell", "sheet_number": "A-600",
            "columns": [{"header": c, "role": "identifier" if c == "MARK" else "text"} for c in heads],
            "rows": [[m, w, "7'-0\""] + ([more.get(m, "")] if more else []) for m, w in widths.items()]}


class Read:
    """What a sheet comes to: .rows (stored floor rows), .items (census), .takeoff (export), .page ("What to order")."""

    def __init__(self, page, schedules=(), title="2ND FLOOR PLAN"):
        from lib import plan_openings as popen, plan_plan_tags as ppt, plan_search as ps
        from lib import plan_takeoff_export as export, plan_takeoff_plain as plain
        schedules = list(schedules)
        fams = popen.families(schedules)
        sheet = {"project_id": "p", "company_id": "c", "file_id": "f", "file_hash": "h", "file_name": "x.pdf",
                 "page_id": "A-101", "page_number": 1, "sheet_number": "A-101.00", "sheet_title": title,
                 "discipline": "architectural", "drawing_track": "filed", "drawing_track_label": None}
        floors = [{"arch_p": sheet, "a_sheet": "A-101.00", "units": {"tags": None, "why": "test"}, "space": None}]
        proof = popen.prove_marks(fams, [page]) if fams else []
        got = popen.run_openings(floors, lambda _p: page, fams, track="filed")
        self.rows, self.health = got["rows"], list(got["health"]) + list(proof or [])
        for i, r in enumerate(self.rows):
            r["ordinal"] = i                                        # as the pass numbers them, over all families
        self.items = ppt.census(floors, lambda _p: page, schedules, fams, track="filed")
        recs = list(self.rows) + [dict(x, record_type="set_health") for x in self.health + self.items]
        for name, f in fams.items():
            c = ps.glyph_census("family", "p", ["A-101"], 0, family=name, tags=f["tags"], qty={}, track="filed",
                                scope=ps.OPENING)
            c["count"] = sum(1 for r in self.rows if ps.glyph_in_census(r, c))
            if f.get("ambiguous"):
                c["ambiguous"] = list(f["ambiguous"])               # as the pass writes it
            recs.append(c)
        c = ps.glyph_census("refusals", "p", ["A-101"], 0, track="filed", scope=ps.OPENING)
        c["count"] = sum(1 for r in self.rows if ps.glyph_in_census(r, c))
        self.takeoff = export.build(recs + [c])
        self.page = plain.plain(self.takeoff)

    @property
    def order(self):
        """{what: number} of the confirmed lines."""
        return {r.what: r.qty for r in self.page.rows if r.checked}

    @property
    def left(self):
        """The sentences of the "Not checked" list."""
        return [n.what for n in self.page.not_checked]

    @property
    def check(self):
        """The sentences of "Counted, but check"."""
        return [n.what for n in self.page.to_check]

    @property
    def confirmed(self):
        return int(sum(self.order.values()))

    @property
    def at_least(self):
        """The doors of a mark that is not confirmed because others may be of its type."""
        return sum(int(m.group(1)) for s in dict.fromkeys(self.left) if (m := re.match(r"\S+: at least (\d+)\. ", s)))

    @property
    def at_least_widths(self):
        """{what: number} of the lines that say "at least": more doors as wide may be left out."""
        return {r.what.replace(" (at least)", ""): r.qty for r in self.page.rows if r.minimum}

    @property
    def named(self):
        """How many drawn doors the "Not checked" list says are not in the count."""
        n = 0
        for s in self.left:
            m = re.match(r"(\d+) (?:doors?|drawings? on the door layer) (?:has|have) no tag and", s) \
                or re.match(r"(\d+) (?:door swings? (?:is|are) drawn at no wall|drawn openings? may be)", s) \
                or re.search(r"were not counted here: .*\((\d+) drawn", s)
            n += int(m.group(1)) if m else 0
        return n
