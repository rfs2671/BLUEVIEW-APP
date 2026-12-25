"""Any set of drawings: a number shown without "at least" is exactly what is drawn, a number with it is never more than is drawn,
and every filled, speckled or marked column that is not counted is named with its place. Invented sheets only; the generator knows
the truth of each. One scenario is one habit of a drafting office that once broke the promise."""

from __future__ import annotations

import math
import random
from collections import defaultdict

import pytest

fitz = pytest.importorskip("fitz")

from lib import plan_columns_by_mark as CM  # noqa: E402
from lib import plan_takeoff_trades as T  # noqa: E402
from lib.plan_page import open_page  # noqa: E402

W, H = 2592.0, 1728.0  # 36 x 24 in
SC = {0.75: '1/8"', 1.125: '3/16"', 1.5: '1/4"', 3.0: '1/2"', 4.5: '3/4"'}
FL = ["1ST FLOOR", "2ND FLOOR", "3RD FLOOR", "4TH FLOOR"]
BLK = (0, 0, 0)


class Sh:
    def __init__(s, doc, rot=0):
        s.rot = rot
        s.pg = doc.new_page(width=H if rot in (90, 270) else W, height=W if rot in (90, 270) else H)
        s.pg.set_rotation(rot)
        s.m = s.pg.derotation_matrix

    def p(s, x, y):
        return fitz.Point(x, y) * s.m

    def text(s, x, y, t, size=9, font="helv"):
        w = fitz.get_text_length(t, fontsize=size)
        s.pg.insert_text(s.p(x - w / 2, y + size * 0.35), t, fontsize=size, rotate=s.rot)
        return (x - w / 2, y - size / 2, x + w / 2, y + size / 2)

    def line(s, a, b, w=0.5, c=BLK, dashes=None):
        s.pg.draw_line(s.p(*a), s.p(*b), width=w, color=c, dashes=dashes)

    def path(s, runs, stroke=BLK, fill=None, w=0.8, close=True):
        q = s.pg.new_shape()
        for r in runs:
            q.draw_polyline([s.p(*v) for v in (list(r) + [r[0]] if close else r)])
        q.finish(color=stroke, fill=fill, width=w, closePath=False)
        q.commit()

    def circle(s, x, y, r, stroke=BLK, fill=None, w=0.8):
        s.pg.draw_circle(s.p(x, y), r, color=stroke, fill=fill, width=w)


def poly(shape, x, y, a, b, ang=0):
    """a, b in points"""
    if shape == "L":
        t = a
        v = [(-b / 2, -b / 2), (-b / 2 + t, -b / 2), (-b / 2 + t, b / 2 - t), (b / 2, b / 2 - t), (b / 2, b / 2), (-b / 2, b / 2)]
    elif shape == "cham":
        k = min(a, b) * 0.2
        v = [
            (-a / 2 + k, -b / 2),
            (a / 2 - k, -b / 2),
            (a / 2, -b / 2 + k),
            (a / 2, b / 2 - k),
            (a / 2 - k, b / 2),
            (-a / 2 + k, b / 2),
            (-a / 2, b / 2 - k),
            (-a / 2, -b / 2 + k),
        ]
    else:
        v = [(-a / 2, -b / 2), (a / 2, -b / 2), (a / 2, b / 2), (-a / 2, b / 2)]
    c, n = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(x + p * c - q * n, y + p * n + q * c) for p, q in v]


def inside(v, x, y):
    k = False
    for i in range(len(v)):
        (x1, y1), (x2, y2) = v[i - 1], v[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            k = not k
    return k


def dots(sh, v, rng, n=14, one=False):
    xs, ys = [p[0] for p in v], [p[1] for p in v]
    got = []
    while len(got) < n:
        x, y = rng.uniform(min(xs) + 1, max(xs) - 1), rng.uniform(min(ys) + 1, max(ys) - 1)
        if inside(v, x, y):
            got.append((x, y))
    if one:
        sh.path([[(x, y), (x + 0.6, y + 0.5)] for x, y in got], w=0.1, close=False)
    else:
        for x, y in got:
            sh.line((x, y), (x + 0.6, y + 0.5), w=0.1)


def ngon(x, y, r, n):
    return [(x + r * math.cos(2 * math.pi * k / n), y + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


class Set:
    def __init__(s, seed):
        s.rng = random.Random(seed)
        r = s.rng
        s.ppi = r.choice([0.75, 1.125, 1.5])
        s.rot = r.choice([0, 0, 90, 270])
        n = r.randint(4, 7)
        fam = r.choice(["C", "C-", "T", "K", "CC"])
        s.marks = [f"{fam}{i}" for i in range(1, n + 1)]
        s.size = {m: r.choice([(12, 24), (14, 28), (16, 16), (18, 30), (12, 36)]) for m in s.marks}
        s.style = r.choice(["dark", "grey", "speck"])
        s.stories = {m: range(4) for m in s.marks}
        s.doc = fitz.open()
        s.pages = []
        s.truth = defaultdict(list)
        s.cell = {}
        s.schedule_sheets = 1
        s.layout = r.choice(["top", "side", "bottom"])
        s.scale = True

    # -- schedule --
    def sched_text(s, m):
        z = s.size[m]
        return s.cell.get(m) or (f'{z[0]}" DIA' if len(z) == 1 else f"{z[0]}X{z[1]}")

    def schedule(s, sn="S-301", marks=None, title="COLUMN SCHEDULE"):
        sh = Sh(s.doc, s.rot)
        ms = marks or s.marks
        cw, rh = 80, 60
        u0, v0 = 260, 220
        flip = s.layout == "side"
        at = (lambda u, v: (v, u)) if flip else (lambda u, v: (u, v))
        sh.text(500, 90, "COLUMN SCHEDULE", 14)
        for i in range(len(ms) + 1):
            sh.line(at(u0 + cw * i, v0 - 30), at(u0 + cw * i, v0 + rh * 4 + 30), 0.4)
        sh.line(at(u0 - 110, v0), at(u0 - 110, v0 + rh * 4), 0.4)
        for k in range(5):
            sh.line(at(u0 - 110, v0 + rh * k), at(u0 + cw * len(ms), v0 + rh * k), 0.4)
        hy = v0 + rh * 4 + 14 if s.layout == "bottom" else v0 - 14
        for i, m in enumerate(ms):
            sh.text(*at(u0 + cw * (i + 0.5), hy), m)
            for f in s.stories[m]:
                x, y = at(u0 + cw * (i + 0.5), v0 + rh * (3 - f + 0.5))
                sh.text(x, y - 7, s.sched_text(m), 8)
                sh.text(x, y + 8, "8-#8", 8)
        for f, nme in enumerate(FL):
            sh.text(*at(u0 - 55, v0 + rh * (3 - f + 0.5)), nme, 8)
        s.add(sn, title)
        return sh

    def add(s, sn, title):
        s.pages.append(dict(page_id=sn, page_number=len(s.doc), sheet_number=sn, sheet_title=title, discipline="S"))

    def slab(s, sh, pts, pad=70):
        """The floor the columns stand in: its edge, and a beam line through every one. One connected drawing."""
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, y0, x1, y1 = min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad
        sh.path([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]], w=0.8)
        for x in sorted(set(xs)):
            sh.line((x, y0), (x, y1), 0.25)
        for y in sorted(set(ys)):
            sh.line((x0, y), (x1, y), 0.25)

    def plan(s, sn="S-102", title="2ND FLOOR FRAMING PLAN", scale=None, slab=True):
        sh = Sh(s.doc, s.rot)
        s.add(sn, title)
        sh.sn = sn
        sh.line((60, 1690), (2400, 1690))
        sh.line((60, 1690), (60, 1400))
        if s.scale if scale is None else scale:
            sh.text(1200, 1660, f"SCALE: {SC[s.ppi]} = 1'-0\"", 10)
        sh.spots = [(200 + 210 * i, 200 + 190 * j) for j in range(7) for i in range(10)]
        if slab:
            s.slab(sh, sh.spots)
        s.rng.shuffle(sh.spots)
        return sh

    # -- one column --
    def col(
        s,
        sh,
        x,
        y,
        m=None,
        size=None,
        style=None,
        shape="rect",
        ang=0,
        where="in",
        kind=None,
        real=True,
        ppi=None,
        txt=None,
        tsize=None,
    ):
        r = s.rng
        style = style or s.style
        z = size or s.size[m]
        pp = ppi or s.ppi
        round_ = len(z) == 1
        if round_:
            rad = z[0] * pp / 2
            v = ngon(x, y, rad, 24)
            half = rad, rad
            fill = {"dark": (0.15,) * 3, "grey": (0.6,) * 3, "pale": (0.82,) * 3}.get(style)
            sh.circle(x, y, rad, fill=fill)
        else:
            a, b = z[0] * pp, z[1] * pp
            if ang == 0 and shape == "rect" and r.random() < 0.5:
                a, b = b, a
            v = poly(shape, x, y, a, b, ang)
            half = max(abs(p[0] - x) for p in v), max(abs(p[1] - y) for p in v)
            fill = {"dark": (0.15,) * 3, "grey": (0.6,) * 3, "pale": (0.82,) * 3}.get(style)
            if style == "strokes":
                for i in range(len(v)):
                    sh.line(v[i - 1], v[i], 0.8)
            elif style == "batched":
                sh.path([v])
                sh.batch = getattr(sh, "batch", []) + [v]
            elif style == "thick":
                sh.line(((v[0][0] + v[1][0]) / 2, v[0][1]), ((v[2][0] + v[3][0]) / 2, v[2][1]), abs(v[1][0] - v[0][0]))
            else:
                sh.path([v], fill=fill)
        if style in ("speck", "strokes"):
            dots(sh, v, r)
        if style == "speck1":
            dots(sh, v, r, 30, one=True)
        at = [(x, y)]
        if m or txt:
            t = txt or m
            h = tsize or (9 if s.ppi > 0.8 or where != "in" else 7)
            if where == "in":
                sh.text(x, y, t, h)
            elif where == "beside":
                at.append((x + half[0] + 4 + fitz.get_text_length(t, fontsize=h) / 2, y))
                sh.text(x + half[0] + 4 + fitz.get_text_length(t, fontsize=h) / 2, y, t, h)
            elif where == "leader":
                q = (x + half[0] + 40, y - 45)
                sh.line((x + half[0], y - 2), (q[0] - 8, q[1] + 5), 0.4)
                sh.text(*q, t, h)
                at.append(q)
        if real:
            s.truth[sh.sn].append(
                dict(
                    at=at,
                    m=m,
                    evident=style not in ("plain", "hatch"),
                    marked=bool(m or txt),
                    style=style,
                    kind=kind or "base",
                    size=z,
                    shape="round" if round_ else shape,
                    half=max(half),
                )
            )

    def base(s, sh, n=None, **kw):
        for m in s.marks + [s.rng.choice(s.marks) for _ in range(n if n is not None else s.rng.randint(1, 6))]:
            s.col(sh, *sh.spots.pop(), m, **kw)

    def arrows(s, sh, x, y, L, vert=False, filled=True):
        f = (lambda u, v: (x + v, y + u)) if vert else (lambda u, v: (x + u, y + v))
        sh.line(f(-L, 0), f(L, 0), 0.4)
        for g in (-1, 1):
            sh.path([[f(g * L, 0), f(g * (L - 9), 2.2), f(g * (L - 9), -2.2)]], stroke=None, fill=BLK if filled else None)


SCEN = {}


def scen(f):
    SCEN[f.__name__] = f
    return f


@scen
def control(s):
    s.schedule()
    s.base(s.plan(), where=s.rng.choice(["in", "beside"]))


@scen
def control_unmarked(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for _ in range(s.rng.randint(1, 3)):
        s.col(sh, *sh.spots.pop(), None, s.rng.choice(list(s.size.values())), kind="unmarked")


@scen
def turned(s):
    s.schedule()
    sh = s.plan()
    s.base(sh, ang=s.rng.choice([15, 30, 45, 62]))
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], ang=s.rng.uniform(5, 85), kind="turned unmarked")


@scen
def Lshape(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (12, 36), shape="L", kind="L unmarked")


@scen
def Lshape_marked(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), s.marks[0], (12, 36), shape="L", where=s.rng.choice(["in", "beside", "leader"]), kind="L marked")


@scen
def chamfered(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (20, 20), shape="cham", kind="chamfered unmarked")


@scen
def long_blade(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.rng.choice([(12, 72), (10, 60), (14, 96), (12, 66)]), kind="long unmarked")


@scen
def big_round(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (66,), kind="66in round unmarked")


def _round(s, mk=True):
    m = s.marks[-1]
    s.size[m] = (s.rng.choice([18, 24, 30]),)
    return m


@scen
def dim_arrows_round_unmarked(s):
    m = _round(s)
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, None, s.size[m], kind="round, dimension line with 2 arrowheads", style=s.rng.choice(["dark", "grey", "speck"]))
    s.arrows(sh, x, y, s.rng.randint(35, 90), s.rng.random() < 0.5)


@scen
def dim_arrows_round_leader(s):
    m = _round(s)
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(
        sh, x, y, m, where="leader", kind="round on leader, dimension line with 2 arrowheads", style=s.rng.choice(["dark", "grey"])
    )
    s.arrows(sh, x, y, s.rng.randint(35, 90))


@scen
def dim_arrows_round_marked(s):
    m = _round(s)
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, m, kind="round marked + arrows")
    s.arrows(sh, x, y, 60)


@scen
def bar_dots_no_arrows(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for _ in range(3):
        x, y = sh.spots.pop()
        sh.circle(x, y, 4.5, fill=(0.5,) * 3)
        sh.line((x, y - 50), (x, y + 50), 0.3)


@scen
def round_bad_glyph_beam(s):
    m = _round(s)
    s.cell[m] = s.rng.choice([f'{s.size[m][0]}" PHI', f"{s.size[m][0]} IN DIA", f'{s.size[m][0]}" CIRC', "SEE PLAN"])
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for _ in range(2):
        x, y = sh.spots.pop()
        s.col(
            sh,
            x,
            y,
            m,
            kind="round, size cell unread, beam at its face",
            style=s.rng.choice(["dark", "speck"]) if False else "speck",
        )
        rr = s.size[m][0] * s.ppi / 2
        sh.line((x + rr, y), (x + rr * 5 + 40, y), 0.6)


@scen
def round_plain_bad_glyph(s):
    m = _round(s)
    s.cell[m] = f"{s.size[m][0]} IN DIA"
    s.style = "speck"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), m, style="plain", kind="plain round marked, size cell unread")


@scen
def touching_wall(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for mk in (s.marks[0], None):
        x, y = sh.spots.pop()
        z = s.size[s.marks[0]]
        s.rng.random()
        s.col(sh, x, y, mk, z, kind="touching walls" + ("" if mk else " unmarked"), where="in")
        h = max(z) * s.ppi / 2
        sh.path([[(x - 120, y - 4), (x - h, y - 4), (x - h, y + 4), (x - 120, y + 4)]], fill=(0.6,) * 3)
        sh.path([[(x + h, y - 4), (x + 90, y - 4), (x + 90, y + 4), (x + h, y + 4)]], fill=(0.6,) * 3)


@scen
def in_wall_open_side(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    a, b = 12 * s.ppi, 24 * s.ppi
    v = poly("rect", x, y, a, b)
    sh.path([[v[0], v[1], v[2], v[3]]], close=False)
    dots(sh, v, s.rng)
    sh.line((x - a / 2, y - b / 2 - 60), (x - a / 2, y - b / 2))
    sh.line((x - a / 2, y + b / 2), (x - a / 2, y + b / 2 + 60))
    s.truth[sh.sn].append(
        dict(
            at=[(x, y)],
            m=None,
            evident=True,
            marked=False,
            style="speck",
            kind="speckled, side open to wall",
            size=(12, 24),
            shape="rect",
            half=b / 2,
        )
    )


@scen
def four_strokes_unmarked(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], style="strokes", kind="speckled, 4 separate strokes, unmarked")


@scen
def four_strokes_marked(s):
    s.schedule()
    s.base(s.plan(), style="strokes")


@scen
def speckle_one_path(s):
    s.style = "speck1"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], kind="speckle drawn as one path, unmarked")


@scen
def batched_fill(s):
    s.style = "batched"
    s.schedule()
    sh = s.plan()
    s.base(sh, 14)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], kind="fills in one path, unmarked")
    sh.path(sh.batch, stroke=None, fill=(0.6,) * 3)
    for t, v in zip(s.truth[sh.sn], sh.batch):
        if t["m"]:
            sh.text(*t["at"][0], t["m"], 7)


@scen
def pale_fill(s):
    s.style = "pale"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], kind="pale grey fill, black outline, unmarked")


@scen
def round_many_sides(s):
    m = _round(s)
    s.style = "dark"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    v = ngon(x, y, s.size[m][0] * s.ppi / 2, s.rng.choice([90, 96, 128]))
    sh.path([v], fill=(0.15,) * 3)
    s.truth[sh.sn].append(
        dict(
            at=[(x, y)],
            m=None,
            evident=True,
            marked=False,
            style="dark",
            kind="round of >80 sides, unmarked",
            size=s.size[m],
            shape="round",
            half=20,
        )
    )


@scen
def leader_marks(s):
    s.schedule()
    s.base(s.plan(), where="leader")


@scen
def all_plain_in(s):
    s.style = "plain"
    s.schedule()
    sh = s.plan()
    s.base(sh)


@scen
def all_plain_one_unmarked(s):
    s.style = "plain"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], kind="all plain, one unmarked")


@scen
def all_plain_two_marks_word(s):
    s.style = "plain"
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.size["x"] = (24, 36)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], txt=f"{s.marks[0]}/{s.marks[1]}", kind="all plain, one marked C1/C2")


@scen
def two_marks(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, s.marks[0], (24, 36), kind="two marks", tsize=6)
    sh.text(x, y + 9, s.marks[1], 6)


@scen
def shear_tag(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, s.marks[0], (24, 36), kind="marked column with a wall tag in it", tsize=6)
    sh.text(x, y + 9, s.rng.choice(["SW1", "W2", "W8"]), 6)


@scen
def section_tag(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, None, (24, 36), kind="unmarked column under a sheet reference")
    sh.text(x, y, "S-301", 6)


@scen
def two_sched_sheets(s):
    k = len(s.marks) // 2
    s.schedule("S-301", s.marks[:k])
    s.schedule("S-302", s.marks[k:], "COLUMN SCHEDULE - CONTINUED")
    s.base(s.plan())


@scen
def grid_positions(s):
    s.marks = [f"{a}{b}" for a in "ABD" for b in (1, 2)]
    s.size = {m: (14, 28) for m in s.marks}
    s.stories = {m: range(4) for m in s.marks}
    s.schedule()
    sh = s.plan()
    s.base(sh, 0)
    for i, g in enumerate("ABD"):
        sh.circle(120, 260 + 190 * i, 14)
        sh.text(120, 260 + 190 * i, g)
        sh.line((134, 260 + 190 * i), (2000, 260 + 190 * i), 0.2)
    x, y = sh.spots.pop()
    sh.circle(x, y, 14)
    sh.text(x, y, "A1")
    sh.line((x, y + 14), (x, y + 90), 0.3)


@scen
def full_height_line(s):
    """a grid line or match line over 80% of the sheet, right of 55% of its width: columns stand on both sides of it"""
    s.schedule()
    sh = s.plan()
    xg = s.rng.choice([1565, 1775])
    sh.line((xg, 100), (xg, 1600), 0.3)
    s.base(sh, 14)


@scen
def two_plans_one_sheet(s):
    s.schedule()
    sh = s.plan(
        title=s.rng.choice(
            ["2ND & 3RD FLOOR FRAMING PLANS", "2ND AND 3RD FLOOR FRAMING PLAN", "2ND FLOOR AND 3RD FLOOR FRAMING PLANS"]
        ),
        slab=False,
    )
    for dy, n in ((0, 2), (800, 3)):
        s.slab(sh, [(200 + 250 * i, 300 + dy + 250 * j) for i in range(len(s.marks)) for j in range(2)])
        for i, m in enumerate(s.marks):
            s.col(sh, 200 + 250 * i, 300 + dy, m)
        sh.text(900, 700 + dy, FL[n - 1] + " FRAMING PLAN", 14)
    s.twofloors = True


@scen
def enlarged_same_sheet(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)

    for i, m in enumerate(s.marks[:3]):
        s.col(sh, *sh.spots.pop(), m, ppi=s.ppi * 2, real=False)
    sh.text(1700, 1600, "ENLARGED PART PLAN", 12)
    sh.text(1700, 1620, f"{SC.get(s.ppi*2, chr(51)+'/8'+chr(34))}=1'-0\"", 9)


@scen
def partplan_same_scale(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for i, m in enumerate(s.marks[:2]):
        s.col(sh, *sh.spots.pop(), m, real=False)
    sh.text(1700, 1600, "PART PLAN - ALTERNATE SLAB", 12)


@scen
def enlarged_own_sheet(s):
    s.schedule()
    s.base(s.plan())
    sh = s.plan("S-103", s.rng.choice(["ENLARGED PART PLAN - 2ND FLOOR", "2ND FLOOR ENLARGED PLAN", "2ND FLOOR PART PLAN"]))
    for m in s.marks[:3]:
        s.col(sh, *sh.spots.pop(), m)
    s.truth.pop("S-103")


@scen
def legend(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = 1900, 1480
    sh.text(x, y - 60, "LEGEND", 12)
    s.col(sh, x - 60, y, s.marks[0], real=False)
    sh.text(x + 130, y, "INDICATES CONCRETE COLUMN AND MARK", 8)


@scen
def two_buildings(s):
    s.schedule()
    a = s.plan("S-102", "2ND FLOOR FRAMING PLAN - BUILDING A")
    s.base(a)
    b = s.plan("S-112", "2ND FLOOR FRAMING PLAN - BUILDING B")
    s.base(b)


@scen
def no_scale(s):
    s.scale = False
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, s.size[s.marks[0]], kind="unmarked")


@scen
def no_scale_long(s):
    s.scale = False
    s.ppi = 1.5
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (24, 64), kind="no scale, over 90pt long, unmarked")


@scen
def starts_stops(s):
    r = s.rng
    for m in s.marks[:2]:
        s.stories[m] = r.choice([range(0, 1), range(1, 4), range(0, 2), range(1, 2)])
    s.schedule()
    s.base(s.plan())


@scen
def untitled_no_scale(s):
    s.schedule()
    s.base(s.plan())
    sh = s.plan("S-103", s.rng.choice(["", "COLUMN LAYOUT"]), scale=False)
    st = s.rng.choice(["plain", "leader", "other"])
    for m in s.marks:
        s.col(sh, *sh.spots.pop(), m, style="plain" if st == "plain" else None, where="leader" if st == "leader" else "in", ang=0)
    s.need_sheet = "S-103"
    s.tag = st


@scen
def titled_notes_layout(s):
    t = s.rng.choice(["COLUMN LAYOUT AND NOTES", "COLUMN LAYOUT & DETAILS", "COLUMN LAYOUT AND SCHEDULE"])
    s.schedule()
    s.base(s.plan())
    sh = s.plan("S-103", t)
    s.base(sh)
    s.need_sheet = "S-103"
    s.tag = t


@scen
def wrong_scale_detail(s):
    s.ppi = 1.125
    s.schedule()
    sh = s.plan(scale=False)
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (12, 24), kind="unmarked, sheet also prints a detail scale")
    sh.text(1200, 1660, 'SCALE:3/16"=1\'-0"', 10)
    sh.text(1900, 1600, 'SCALE: 3/4" = 1\'-0"', 9)


def _sched_on_plan(s, style):
    """a two-storey schedule printed on the plan's own sheet, the plan and its title under it"""
    global FL
    s.ppi, s.rot, s.layout, s.style = 1.125, 0, "top", style
    s.stories = {m: range(2) for m in s.marks}
    if s.rng.random() < 0.5:
        s.size = {m: (12, 24) for m in s.marks}
    keep, FL = FL, FL[:2]
    sh = s.schedule("S-102", title="2ND FLOOR FRAMING PLAN")
    FL = keep
    sh.sn = "S-102"
    sh.text(1200, 1660, f"SCALE: {SC[s.ppi]} = 1'-0\"", 10)
    sh.text(205, 1500, "2ND FLOOR", 12)
    s.slab(sh, [(300 + 60 * i, 700 + 60 * i) for i in range(len(s.marks))] + [(1300 + 100 * i, 900) for i in range(len(s.marks))])
    for i, m in enumerate(s.marks):
        s.col(sh, 300 + 60 * i, 700 + 60 * i, m)
        s.col(sh, 1300 + 100 * i, 900, m)


@scen
def two_storey_schedule_on_plan_plain(s):
    _sched_on_plan(s, "plain")


@scen
def two_storey_schedule_on_plan_filled(s):
    _sched_on_plan(s, "dark")


@scen
def thick_line_column(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    s.col(sh, *sh.spots.pop(), None, (12, 24), style="thick", kind="solid column drawn as one thick stroke, unmarked")


@scen
def layered_nothing_text_notes(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    for _ in range(6):
        sh.text(*sh.spots.pop(), "SEE NOTE 3 FOR SLAB REINF. 8 IN. THICK", 8)


def _r(s):
    m = s.marks[-1]
    s.size[m] = (24,)
    return m


@scen
def sched2_title_below(s):
    global FL
    # two-storey schedule top-left, only the plan's own TITLE printed under it (no stray label)
    s.ppi, s.rot, s.layout, s.style = 1.125, 0, "top", "plain"
    s.stories = {m: range(2) for m in s.marks}
    keep, FL = FL, FL[:2]
    sh = s.schedule("S-102", title="2ND FLOOR FRAMING PLAN")
    FL = keep
    sh.sn = "S-102"
    sh.text(1200, 1660, f"SCALE: {SC[s.ppi]} = 1'-0\"", 10)
    sh.text(215, 1500, "2ND FLOOR FRAMING PLAN", 14)
    s.slab(sh, [(300 + 60 * i, 1000 + 20 * i) for i in range(len(s.marks))] + [(1300 + 100 * i, 900) for i in range(len(s.marks))])
    for i, m in enumerate(s.marks):
        s.col(sh, 300 + 60 * i, 1000 + 20 * i, m)
        s.col(sh, 1300 + 100 * i, 900, m)


@scen
def sched3_title_below(s):
    global FL
    s.ppi, s.rot, s.layout, s.style = 1.125, 0, "top", "plain"
    s.stories = {m: range(3) for m in s.marks}
    keep, FL = FL, FL[:3]
    sh = s.schedule("S-102", title="2ND FLOOR FRAMING PLAN")
    FL = keep
    sh.sn = "S-102"
    sh.text(1200, 1660, f"SCALE: {SC[s.ppi]} = 1'-0\"", 10)
    sh.text(215, 1500, "2ND FLOOR FRAMING PLAN", 14)
    s.slab(sh, [(300 + 60 * i, 1000 + 20 * i) for i in range(len(s.marks))] + [(1300 + 100 * i, 900) for i in range(len(s.marks))])
    for i, m in enumerate(s.marks):
        s.col(sh, 300 + 60 * i, 1000 + 20 * i, m)
        s.col(sh, 1300 + 100 * i, 900, m)


@scen
def wrong_scale_half(s):
    # plan 1/8 run together, a detail 1/2 with spaces; marked columns big, one small unmarked filled
    s.ppi = 0.75
    s.style = "dark"
    s.size = {m: s.rng.choice([(24, 24), (24, 36), (30, 30)]) for m in s.marks}
    s.marks = s.marks[:-1]
    s.schedule()
    sh = s.plan(scale=False)
    for m in s.marks * 2:
        s.col(sh, *sh.spots.pop(), m)
    s.col(sh, *sh.spots.pop(), None, (16, 16), kind="unmarked 16x16")
    sh.text(1200, 1660, 'SCALE:1/8"=1\'-0"', 10)
    sh.text(1900, 1600, 'SCALE: 1/2" = 1\'-0"', 9)


@scen
def section_cut(s):
    # a section cut line with a filled arrowhead at each end along a line of round columns, one of them unmarked
    m = _r(s)
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, None, s.size[m], kind="round on a section cut line", style="dark")
    s.arrows(sh, x, y, 400, True)


@scen
def ctl_nocut(s):
    m = _r(s)
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, None, s.size[m], kind="round no line", style="dark")


@scen
def ABA(s):
    # one floor row prints 12X24, 16X16, 12X24
    s.layout, s.rot = "top", 0
    s.size = {m: (12, 24) for m in s.marks}
    sh = s.schedule()
    for i, m in enumerate(s.marks[:1]):
        sh.text(300, 380 + 8 + 15, "16X16", 6)
        sh.text(300, 380 + 8 + 30, "12X24", 6)
    s.base(s.plan())


@scen
def tag_beside(s):
    s.schedule()
    sh = s.plan()
    s.base(sh)
    x, y = sh.spots.pop()
    s.col(sh, x, y, None, (24, 36), kind="unmarked, sheet ref just outside")
    sh.text(x + 60, y, "S-301", 6)


@scen
def col_plan_and_details(s):
    t = s.rng.choice(["COLUMN PLAN AND DETAILS", "COLUMN LAYOUT", "COLUMN LAYOUT AND DETAILS"])
    s.schedule()
    s.base(s.plan())
    sh = s.plan("S-103", t)
    s.base(sh)
    s.need_sheet = "S-103"
    s.tag = t


@scen
def whole_building(s):
    s.schedule()
    for i, f in enumerate(FL):
        s.base(s.plan(f"S-10{i + 1}", f + " FRAMING PLAN"))


@scen
def whole_building_but_one(s):
    s.schedule()
    for i, f in enumerate(FL[1:]):
        s.base(s.plan(f"S-10{i + 2}", f + " FRAMING PLAN"))


def said_of_floors(got):
    """{floor: (number, whether it is said without "at least")} as the takeoff prints them"""
    out = {}
    for ln in got.lines:
        n, whole = out.get(ln.level, (0, True))
        out[ln.level] = (n + int(ln.qty or 0), whole and "at least" not in (ln.note or ""))
    return out


def judge(s, res, got):
    """what the person sees against what was drawn"""
    fails = []
    floors = said_of_floors(got)
    for lv, f in res["floors"].items():
        here = [p for p in s.pages if p["sheet_number"] == f.get("sheet") and len(CM.levels_of(p["sheet_title"])) == 1]
        n, whole = floors.get(T.floor_words(lv), (0, False))
        drawn = len(s.truth.get(here[0]["sheet_number"], [])) if here else None
        if here and (n > drawn or whole and n != drawn):
            fails.append(("WRONG_FLOOR", f"{lv} shown {n} {'exact' if whole else 'at least'}, drawn {drawn}"))
    one = [t for t in got.totals if not t.item.startswith("All ")]
    n = int(sum(t.qty for t in one))
    exact = bool(got.totals) and not any(t.missing for t in got.totals)
    drawn = s.truth.values()
    real = sum(len(v) for v in drawn)
    said = " | ".join(r.reason for r in got.refused)
    if exact and n != real:
        fails.append(("WRONG_EXACT", f"shown {n}, drawn {real}"))
    if not exact and n > real:
        fails.append(("OVER_AT_LEAST", f"at least {n}, drawn {real}"))
    for p in s.pages:
        plan = res["sheets"].get(CM._key(p))
        fl = [f for f in res["floors"].values() if f.get("sheet") == p["sheet_number"]]
        if not fl:
            continue
        f = dict(columns=[c for q in fl for c in q["columns"]], named=[c for q in fl for c in q["named"]])
        out = [p for q in fl for g in q.get("left_out") or [] if isinstance(g, dict) for p in g["at"]]
        for t in s.truth.get(p["sheet_number"], []):
            near = lambda q: q is not None and any(math.dist(q, a) <= 8 + 0.6 * t["half"] * (k == 0) for k, a in enumerate(t["at"]))
            if any(near(c["at"]) for c in f["columns"]):
                continue
            op = [x for x in f["named"] if x["open"] and near(x["at"])]
            # filled, speckled, hatched or marked: a column, so it is asked. Plain with no mark: at least listed with its place
            if not op and (t["evident"] or t["marked"] or not any(near(p) for p in out)):
                led = [e for e in plan["ledger"] if near(e["at"])]
                fails.append(
                    (
                        "UNNAMED",
                        f"{t['kind']} [{t['style']}]: ledger "
                        + (led[0]["state"] + ": " + str(led[0]["why"]) if led else "NO ENTRY"),
                    )
                )
    if getattr(s, "need_sheet", None) and s.need_sheet not in said:
        fails.append(("SHEET_NOT_NAMED", s.tag))
    return n, real, exact, fails, said


def name_number(n):
    return sum((i + 1) * ord(c) for i, c in enumerate(n))


# ordinary drawings, whose floor is proven whole: here "at least" would be a false alarm. Not "grid_positions": a second A1, in a plain
# circle with a line out of it, looks like a grid label and like a round column with a beam, and nothing on the sheet tells which
EXACT = ["control", "all_plain_in", "two_sched_sheets", "full_height_line", "dim_arrows_round_marked", "ABA",
         "whole_building", "whole_building_but_one", "layered_nothing_text_notes"]
MORE = [("all_plain_two_marks_word", 1), ("batched_fill", 1), ("in_wall_open_side", 1), ("full_height_line", 1), ("untitled_no_scale", 3)]


@pytest.mark.parametrize("name, seed", [(n, 0) for n in SCEN] + MORE)
def test_a_number_is_exact_or_at_least_and_what_is_left_out_is_named(tmp_path, name, seed):
    s = Set(name_number(name) * 100000 + seed)
    SCEN[name](s)
    path = str(tmp_path / "s.pdf")
    s.doc.save(path)
    s.doc.close()
    res = CM.read_set(s.pages, lambda p: open_page(path, p["page_number"]))
    assert res, "the column schedule was not read"
    got = T.column_lines([{"record_type": "structure_track", "track": "filed", "columns_by_mark": CM.report(res)}])
    shown, drawn, exact, fails, said = judge(s, res, got)
    assert not fails, (shown, drawn, exact, said)
    if name in EXACT:
        assert all(whole for _n, whole in said_of_floors(got).values()) and shown == drawn, (shown, drawn, said)
    # the building's own number is whole only when every floor of the schedule is counted
    assert exact == (name == "whole_building"), said
