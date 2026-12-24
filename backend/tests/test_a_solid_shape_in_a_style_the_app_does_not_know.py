"""What is surely drawn as something solid is listed whatever its style; what is written, pointed at, measured or only outlined is not.

Every sheet is made here. The solid shapes are drawn at random: an outline a member can have, filled in any of ten ways, turned, at
three scales; the ones that are no concrete are drawn at the same three scales."""
import math
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("pypdfium2")
from lib import plan_page, plan_unread  # noqa: E402

W, H = 420, 360
SCALES = [0.75, 1.125, 1.5]


# ───────────── drawing ─────────────

def sheet(tmp_path, body: str, name="sheet"):
    data = (f"q 1 0 0 -1 0 {H} cm\n" + body + "Q\n").encode("latin1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>".encode(),
            b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)
    f = tmp_path / f"{name}.pdf"
    f.write_bytes(out)
    return plan_page.open_page(str(f), 1)


def path(p, close=False, w=0.7, col="0 G", op="S", dash=""):
    return f"q [{dash}] 0 d {col} {w} w " + " ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + (" h " if close else " ") + op + " Q\n"


def line(a, b, **k):
    return path([a, b], **k)


def strokes(p, close=True, **k):
    q = p + p[:1] if close else p
    return "".join(line(a, b, **k) for a, b in zip(q, q[1:]))


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def mid(w, h, x=210, y=180):
    return box(x - w / 2, y - h / 2, w, h)


def rect(x, y, wide, high, **k):
    return path(box(x, y, wide, high), True, **k)


def ring(r, x=210, y=180, n=48):
    return [(x + r * math.cos(2 * math.pi * a / n), y + r * math.sin(2 * math.pi * a / n)) for a in range(n)]


def text(x, y, t, size=6.0):
    """Printed text with its middle at x, y."""
    x -= 0.27 * size * len(t)
    return f"BT 0 g /F1 {size} Tf 1 0 0 -1 {x:.2f} {y + 0.35 * size:.2f} Tm ({t}) Tj ET\n"


def clipped(p, body):
    return "q " + " ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + " h W n\n" + body + "Q\n"


def hatch(p, step=4.0, ang=45.0, w=0.25, col="0 G"):
    """Lines side by side, each cut off where the outline is, as a drawing program writes them."""
    from shapely import LineString, Polygon
    g, out = Polygon(p), ""
    c, s, (cx, cy) = math.cos(math.radians(ang)), math.sin(math.radians(ang)), g.centroid.coords[0]
    for k in range(-90, 91):
        x, y = cx - s * k * step, cy + c * k * step
        cut = LineString([(x - 400 * c, y - 400 * s), (x + 400 * c, y + 400 * s)]).intersection(g)
        out += "".join(line(*q.coords, w=w, col=col) for q in getattr(cut, "geoms", [cut]) if q.geom_type == "LineString" and q.length > 0.3)
    return out


def scattered(p, draw, step):
    """Small marks all over an outline."""
    from shapely import Point, Polygon
    R, g = random.Random(4), Polygon(p).buffer(-1.0)
    x0, y0, x1, y1 = g.bounds
    at = [(x0 + step * (i + 0.7 * R.random()), y0 + step * (j + 0.7 * R.random())) for i in range(int((x1 - x0) / step) + 1) for j in range(int((y1 - y0) / step) + 1)]
    return "".join(draw(x, y) for x, y in at if g.contains(Point(x, y)))


dot = lambda x, y: path(ring(0.45, x, y, 6), True, col="0 g", op="f")
triangle = lambda x, y: path([(x - 1, y + 0.8), (x + 1, y + 0.8), (x, y - 1)], True, w=0.15)
painted = lambda col: lambda p: path(p, True, col=col, op="f")
NOTES = "".join(text(60 + 140 * k, y, t, 7) for y, t in ((14, "SEE NOTE 4 ON S-001"), (350, "TYP. U.O.N.")) for k in range(3))
FILLS = {
    "a grey tone": painted("0.7 g"), "a pale yellow": painted("1 1 0.8 rg"), "a pale blue": painted("0.85 0.93 1 rg"), "a strong colour": painted("0.9 0.3 0.2 rg"),
    "hatching": hatch, "steep hatching": lambda p: hatch(p, 3.0, 70), "a net": lambda p: hatch(p, 4, 30) + hatch(p, 4, 120), "light hatching": lambda p: hatch(p, 3, 45, 0.25, "0.6 G"),
    "dots": lambda p: scattered(p, dot, 2.6), "small triangles": lambda p: scattered(p, triangle, 3.4),
}


def listed(tmp_path, body, ppi, pipes, known=(), r=1.2):
    """Which of the pipes go through a listed shape."""
    areas = plan_unread.find(sheet(tmp_path, NOTES + body), ppi, list(known))
    ids = [{"id": n, "kind": "riser", "x": x, "y": y, "r": r} for n, (x, y) in enumerate(pipes)]
    return {i for p in plan_unread.places(areas, ids) for i in p["pipes"]}


# ───────────── a filled outline, whatever the fill ─────────────

def member(R, p):
    """An outline a member can have, and a point well inside it."""
    t, L = R.choice([8, 10, 12, 16, 24]) * p, R.choice([60, 90, 140]) * p
    a = R.choice([24, 30, 36, 48]) * p                             # (a fill is four marks or more; a smaller one has fewer)
    kind = R.choice(["square", "wall", "round", "corner", "tee", "eight sides"])
    x, y = 210 - L / 2, 180 - L / 2
    q = {"square": mid(a, a * R.choice([1, 1.5])), "wall": mid(L, t), "round": ring(a / 2), "eight sides": ring(a / 2, n=8),
         "corner": [(x, y), (x + L, y), (x + L, y + t), (x + t, y + t), (x + t, y + L), (x, y + L)],
         "tee": [(x, y), (x + L, y), (x + L, y + t), (210 + t / 2, y + t), (210 + t / 2, y + L), (210 - t / 2, y + L), (210 - t / 2, y + t), (x, y + t)]}[kind]
    at = {"corner": (x + t / 2, y + L / 2), "tee": (210, y + L / 2)}.get(kind, (210, 180))
    c, s = (lambda v: (math.cos(v), math.sin(v)))(math.radians(R.choice([0, 0, 0, 90, 30, 12])))
    turn = lambda v: (210 + c * (v[0] - 210) - s * (v[1] - 180), 180 + s * (v[0] - 210) + c * (v[1] - 180))
    return [turn(v) for v in q], turn(at), (kind, round(t / p), round(a / p))


@pytest.mark.parametrize("seed", range(100))
def test_a_filled_outline_is_listed_whatever_its_shape_and_its_fill(tmp_path, seed):
    R, ppi = random.Random(seed), SCALES[seed % 3]
    fill = sorted(FILLS)[seed % len(FILLS)]
    p, at, what = member(R, ppi)
    how = R.choice(["whole", "strokes", "dashed"])
    edge = path(p, True) if how == "whole" else strokes(p) if how == "strokes" else path(p, True, dash="5 2.5")
    assert listed(tmp_path, FILLS[fill](p) + edge, ppi, [at, (30, 180)]) == {0}, (fill, how, ppi, *what)


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("q", [mid(27, 27), mid(120, 12), ring(18), ring(20, n=8)], ids=["square", "wall", "round", "eight sides"])
def test_a_fill_that_the_outline_cuts_off_is_a_fill(tmp_path, q, ppi):
    """The lines run on past the outline and are cut off there when the sheet is printed: some programs write a fill so."""
    k = ppi / 1.125
    q = [(210 + (x - 210) * k, 180 + (y - 180) * k) for x, y in q]
    assert listed(tmp_path, clipped(q, hatch(mid(300, 300), 3.0)) + path(q, True), ppi, [(210, 180)]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("fill", sorted(set(FILLS) - {"hatching", "steep hatching", "a net", "light hatching", "dots", "small triangles"}))
def test_a_colour_needs_no_line_round_it(tmp_path, fill, ppi):
    p = mid(24 * ppi, 24 * ppi)
    assert listed(tmp_path, FILLS[fill](p), ppi, [(210, 180)]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
def test_a_hatched_wall_that_runs_on_past_its_faces_is_listed(tmp_path, ppi):
    t, L = 12 * ppi, 150 * ppi
    faces = "".join(line((210 - L / 2, 180 + s * t / 2), (210 + L / 2, 180 + s * t / 2)) for s in (-1, 1))
    assert listed(tmp_path, faces + hatch(mid(L, t)), ppi, [(210, 180), (210 + L / 4, 180)]) == {0, 1}


# ───────────── an empty outline that is joined to concrete ─────────────

@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("dash", ["", "5 2.5"])
@pytest.mark.parametrize("size", [36, 48, 60, 72, 96])
def test_a_cap_or_a_footing_or_a_drop_panel_round_a_column_is_listed(tmp_path, size, dash, ppi):
    col, cap = mid(20 * ppi, 20 * ppi), mid(size * ppi, size * ppi)
    at = [(210 + (size + 20) / 4 * ppi, 180), (210, 180)]
    for edge in (path(cap, True, dash=dash), strokes(cap, dash=dash)):
        # the column was read: the pipe in it is the column's own, the pipe beside it goes through the cap
        got = listed(tmp_path, hatch(col, 3) + path(col, True) + edge, ppi, at, known=[col], r=0.8)
        assert got == {0}


def curve(ppi, n, joined):
    """A wall round a quarter circle, each face n straight pieces; its two ends."""
    r, t = 110 * ppi, 12 * ppi
    x, y = 210 - 0.6 * r, 180 + 0.6 * r
    arc = lambda q: [(x + q * math.cos(-math.pi / 2 * k / n), y + q * math.sin(-math.pi / 2 * k / n)) for k in range(n + 1)]
    a, b = arc(r), arc(r - t)
    out = path(a) + path(b) if joined else strokes(a, False) + strokes(b, False)
    m = -math.pi / 2 * (n // 2 + 0.5) / n
    ends = [box(x + r - t - 6 * ppi, y, t + 12 * ppi, 24 * ppi), box(x - 24 * ppi, y - r - 6 * ppi, 24 * ppi, t + 12 * ppi)]
    return out, a + b[::-1], (x + (r - t / 2) * math.cos(m), y + (r - t / 2) * math.sin(m)), ends


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("n", [8, 24])
@pytest.mark.parametrize("joined", [True, False])
@pytest.mark.parametrize("filled", [True, False])
def test_a_curved_wall_of_short_straight_pieces_is_listed(tmp_path, n, joined, filled, ppi):
    faces, p, at, ends = curve(ppi, n, joined)
    body = faces + "".join(path(e, True, col="0 g", op="f") for e in ends) + (hatch(p) if filled else "")
    assert listed(tmp_path, body, ppi, [at, (30, 180)], known=ends) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("dash", ["", "6 3"])
def test_an_empty_beam_between_two_columns_that_were_read_is_listed(tmp_path, dash, ppi):
    L, t, c = 120 * ppi, 14 * ppi, 24 * ppi
    ends = [mid(c, c, 210 + s * (L + c) / 2) for s in (-1, 1)]
    body = "".join(path(e, True) for e in ends) + "".join(line((210 - L / 2, 180 + s * t / 2), (210 + L / 2, 180 + s * t / 2), dash=dash) for s in (-1, 1))
    assert listed(tmp_path, body, ppi, [(210, 180), (210, 180 + 40 * ppi)], known=ends) == {0}


# ───────────── what is no concrete ─────────────

def flight(p):
    w, t = 44 * p, 11 * p
    return "".join(rect(210 - w / 2, 180 + t * (k - 5), w, t) for k in range(10)), [(210, 180 + t / 2), (210, 180 - 3.5 * t)]


def bars(p):
    return "".join(line((130, 180 + v * p), (290, 180 + v * p), w=1.0) for v in (-20, -8, 4, 16)), [(210, 180 - 14 * p), (210, 180 - 2 * p)]


def shaft(p):
    q = mid(40 * p, 30 * p)
    return path(q, True) + line(q[0], q[2], w=0.4) + line(q[1], q[3], w=0.4), [(210, 180), (210 + 10 * p, 180)]


def rooms(p):
    R = random.Random(5)
    return "".join(rect(x, y, 70 + 16 * R.random(), 68 + 20 * R.random(), col="0.8 G", w=0.4) for x in range(14, 330, 98) for y in range(30, 260, 100)), [(54, 70), (152, 170), (250, 70)]


def table(p):
    out = "".join(line((120, 120 + 14 * k), (300, 120 + 14 * k), w=0.5) for k in range(9)) + "".join(line((x, 120), (x, 232), w=0.5) for x in (120, 160, 230, 300))
    return out + "".join(text(x, 127 + 14 * k, t) for k in range(8) for x, t in ((140, "C%d" % k), (195, "24x24"), (265, "8-#9"))), [(140, 127), (195, 141), (225, 155), (265, 230)]


def lot(p):
    q = mid(170 * p, 150 * p)
    return path(q, True, w=1.0) + hatch(q, 9, w=0.2) + text(210, 180, "ADJACENT BUILDING", 8), [(210 + 40 * p, 180 + 40 * p), (210 - 60 * p, 180 - 30 * p)]


def slab_edge(p):
    return path(mid(180 * p, 170 * p), True, w=1.2, dash="12 4") + path(mid(172 * p, 162 * p), True, w=0.4), [(210, 180), (210, 180 - 83 * p)]


def dimension(p):
    y = lambda s: 180 + s * 7 * p
    return "".join(line((130, y(s)), (290, y(s)), w=0.25) + "".join(line((x - 2, y(s) + 2), (x + 2, y(s) - 2), w=0.7) for x in (140, 210, 280)) for s in (-1, 1)) \
        + "".join(line((x, 150), (x, 210), w=0.25) for x in (140, 210, 280)), [(175, 180), (245, 180)]


def north(p):
    q = lambda *v: [(210 + 20 * math.cos(math.radians(a)) * k, 180 + 20 * math.sin(math.radians(a)) * k) for a, k in v]
    return path(ring(20), True) + path(q((150, .55), (165, 1), (285, 1), (45, 1), (60, .55))) + line(*q((60, .55), (85, 1))) + line(*q((150, .55), (125, 1))), [(210, 180), (214, 188)]


def cut_flag(p):
    return path([(205, 165), (191, 181), (207, 180)], True, col="0 g", op="f") + line((206, 180), (209, 205), w=4) + line((209, 205), (215, 300)), [(201, 176)]


TAGS = {
    "a grid letter": lambda p: (path(ring(11), True) + text(210, 180, "C", 9) + line((210, 191), (210, 290), w=0.3, dash="10 3 2 3"), [(207, 184)]),
    "a six-sided keynote": lambda p: (path(ring(9, n=6), True) + text(210, 180, "4", 7), [(210, 185)]),
    "a detail bubble": lambda p: (path(ring(12), True) + line((198, 180), (222, 180), w=0.5) + text(210, 174, "3", 7) + text(210, 186, "S-301", 6), [(210, 183)]),
    "a level in a box": lambda p: (rect(188, 173, 44, 14) + text(210, 180, "T/S 42.50", 7), [(210, 180)]),
    "a note in a frame": lambda p: (rect(170, 160, 80, 40) + "".join(text(210, 168 + 8 * k, t) for k, t in enumerate(("SEE NOTE 4", "ON SHEET", "FOR DETAIL", "TYPICAL"))), [(210, 180), (180, 172)]),
}
NONE = {"a stair flight": flight, "bars side by side": bars, "a shaft crossed by its diagonals": shaft, "the architect's light rooms": rooms, "the cells of a table": table,
        "the neighbour's lot": lot, "a slab edge": slab_edge, "a north sign": north, "the flag of a section cut": cut_flag, "a dimension": dimension, **TAGS}


@pytest.mark.parametrize("name", sorted(NONE))
@pytest.mark.parametrize("ppi", SCALES)
def test_what_is_no_concrete_is_not_listed(tmp_path, name, ppi):
    body, pipes = NONE[name](ppi)
    far = mid(20, 20, 380, 300)                                    # a column that was read, somewhere else
    assert listed(tmp_path, body + path(far, True, col="0 g", op="f"), ppi, pipes, known=[far]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_an_empty_outline_that_joins_nothing_is_not_listed(tmp_path, ppi):
    """It may be anything: a pad, a curb, a step in the floor. The list says for the sheet that such shapes are not looked for."""
    assert listed(tmp_path, rect(180, 160, 60, 40), ppi, [(210, 180)]) == set()


def test_an_opening_that_was_read_does_not_make_the_box_beside_it_concrete(tmp_path):
    hole, page = mid(30, 30), sheet(tmp_path, path(mid(30, 30), True) + rect(225, 165, 30, 30))
    assert plan_unread.find(page, 1.125, [hole], []) == []
    assert plan_unread.find(page, 1.125, [hole], [hole])


def test_what_was_read_is_not_listed_again_and_a_piece_that_was_left_is(tmp_path):
    p = mid(120, 14)
    page = sheet(tmp_path, hatch(p) + path(p, True))
    assert plan_unread.find(page, 1.0, [p]) == []
    got = plan_unread.find(page, 1.0, [box(150, 173, 70, 14)])
    assert len(got) == 1 and got[0]["box"][0] > 215


def test_the_pieces_of_a_shape_cover_it_and_leave_its_hole_open():
    from shapely import Point, Polygon
    frame = Polygon(box(0, 0, 100, 60), [box(20, 20, 60, 20)])
    got = [Polygon(p) for p in plan_unread.pieces(frame)]
    assert math.isclose(sum(g.area for g in got), frame.area, rel_tol=0.02) and not any(g.contains(Point(50, 30)) for g in got)


def test_a_sheet_that_takes_too_long_is_given_up(tmp_path, monkeypatch):
    page = sheet(tmp_path, hatch(mid(120, 14)) + path(mid(120, 14), True))
    assert plan_unread.areas(page, 1.0)
    monkeypatch.setattr(plan_unread, "LOOK_S", -1.0, raising=False)
    assert plan_unread.areas(page, 1.0) is None
