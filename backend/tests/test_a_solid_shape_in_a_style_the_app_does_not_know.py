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


# ───────────── what is written on, pointed at or touches a filled shape does not hide it ─────────────

def arrow(tip, tail, filled=True):
    a = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
    b = [(tip[0] - 6 * math.cos(a + s), tip[1] - 6 * math.sin(a + s)) for s in (-0.17, 0.17)]
    return line(tail, tip, w=0.3) + (path([tip, *b], True, col="0 g", op="f") if filled else line(tip, b[0], w=0.3) + line(tip, b[1], w=0.3))


def measured_across(x0, x1, y):
    return line((x0, y), (x1, y), w=0.25) + "".join(line((x - 2, y + 2), (x + 2, y - 2), w=0.7) for x in (x0, x1))


def bubble(x, y, t="4", r=9):
    return path(ring(r, x, y), True) + text(x, y, t, 7)


def angle(p, t=14):
    """An L-shaped wall, and a point in its long leg."""
    q = [(-60, -50), (-60 + t, -50), (-60 + t, 60 - t), (60, 60 - t), (60, 60), (-60, 60)]
    return [(210 + x * p, 180 + y * p) for x, y in q], (210 + 20 * p, 180 + (60 - t / 2) * p)


OVER = {
    "an arrow into a pier": lambda p, k: (k, arrow((210 + 8 * p, 180 - 6 * p), (210 + 60 * p, 180 - 50 * p)), (210 - 8 * p, 180 + 8 * p)),
    "an open arrow into a pier": lambda p, k: (k, arrow((210 + 8 * p, 180 - 6 * p), (210 + 60 * p, 180 - 50 * p), False), (210 - 8 * p, 180 + 8 * p)),
    "a dimension across a pier": lambda p, k: (k, measured_across(210 - 18 * p, 210 + 18 * p, 180 + 6 * p), (210, 180 - 8 * p)),
    "an arrow into the other leg": lambda p, k: (angle(p)[0], arrow((210 - 53 * p, 180 - 20 * p), (210, 180 - 60 * p)), angle(p)[1]),
    "a bubble that touches a wall": lambda p, k: (mid(180 * p, 14 * p), bubble(210 + 60 * p, 180 - 7 * p - 8), (210 - 50 * p, 180)),
    "a grid bubble at a corner": lambda p, k: (angle(p)[0], bubble(210 - 53 * p, 180 - 50 * p - 9, "B", 11), angle(p)[1]),
    "its own mark in a round column": lambda p, k: (ring(15 * p), text(210, 180, "C3", 6), (210 + 9 * p, 180 + 6 * p)),
}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("fill", ["a grey tone", "hatching", "dots"])
@pytest.mark.parametrize("over", sorted(OVER))
def test_a_note_on_a_filled_shape_does_not_hide_it(tmp_path, over, fill, ppi):
    q, note, at = OVER[over](ppi, mid(36 * ppi, 36 * ppi))
    assert listed(tmp_path, FILLS[fill](q) + path(q, True) + note, ppi, [at]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
def test_a_painted_tube_is_listed_and_its_inside_is_not(tmp_path, ppi):
    out, in_ = ring(20 * ppi), ring(12 * ppi)
    d = lambda p: " ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + " h "
    body = "0.7 g " + d(out) + d(in_) + "f*\n" + path(out, True) + path(in_, True)
    assert listed(tmp_path, body, ppi, [(210 + 16 * ppi, 180), (210, 180)]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("how", ["closed", "strokes"])
def test_a_hatched_core_drawn_as_two_outlines_is_listed_and_its_inside_is_not(tmp_path, how, ppi):
    from shapely import Polygon
    a, b = mid(110 * ppi, 96 * ppi), mid(86 * ppi, 72 * ppi)
    g, body = Polygon(a, [b]), ""
    for k in range(-90, 91):
        from shapely import LineString
        cut = LineString([(210 + 4 * k - 300, 180 - 300), (210 + 4 * k + 300, 180 + 300)]).intersection(g)
        body += "".join(line(*q.coords, w=0.25) for q in getattr(cut, "geoms", [cut]) if q.geom_type == "LineString" and q.length > 0.3)
    body += "".join(path(q, True) if how == "closed" else strokes(q) for q in (a, b))
    assert listed(tmp_path, body, ppi, [(210 - 49 * ppi, 190), (210, 180)]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("size", [64, 84, 116])
@pytest.mark.parametrize("fill", ["a grey tone", "hatching", "a net", "dots"])
def test_a_filled_footing_up_to_ten_feet_is_listed(tmp_path, fill, size, ppi):
    q = mid(size * ppi, 0.8 * size * ppi)
    assert listed(tmp_path, FILLS[fill](q) + path(q, True), ppi, [(213, 181)]) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("size", [30, 36, 48])
@pytest.mark.parametrize("step", [2.5, 3.0, 4.0])
@pytest.mark.parametrize("ways", [(0,), (90,), (0, 90)])
def test_a_fill_along_the_sides_is_no_stair_and_no_table(tmp_path, ways, step, size, ppi):
    q = mid(size * ppi, size * ppi)
    assert listed(tmp_path, "".join(hatch(q, step, a) for a in ways) + path(q, True), ppi, [(211, 181)]) == {0}


CAPS = {
    "an arrow": lambda p: (mid(60 * p, 60 * p), arrow((210 + 22 * p, 180 - 20 * p), (210 + 60 * p, 180 - 55 * p))),
    "its bars": lambda p: (mid(60 * p, 60 * p), "".join(line((210 - 27 * p, 180 + v), (210 + 27 * p, 180 + v), w=0.4) + line((210 + v, 180 - 27 * p), (210 + v, 180 + 27 * p), w=0.4)
                                                        for v in (-20 * p, -10 * p, 10 * p, 20 * p))),
    "six sides": lambda p: (ring(34 * p, n=6), ""),
    "a round one": lambda p: (ring(24 * p), ""),
}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("cap", sorted(CAPS))
def test_a_cap_is_listed_with_what_is_drawn_in_it_and_in_any_shape(tmp_path, cap, ppi):
    col, (q, inside) = mid(16 * ppi, 16 * ppi), CAPS[cap](ppi)
    body = path(col, True, col="0 g", op="f") + path(q, True) + inside
    assert listed(tmp_path, body, ppi, [(210 + 15 * ppi, 180 + 2 * ppi)], known=[col], r=0.8) == {0}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("dash", ["", "9 4"])
@pytest.mark.parametrize("wide", [14, 24, 36])
def test_two_faces_from_column_to_column_are_a_wall_or_a_beam_also_where_they_run_on(tmp_path, wide, dash, ppi):
    t, x = wide * ppi / 2, 210
    cols = [mid(14 * ppi, 27 * ppi, x, 180 + s * 70 * ppi) for s in (-1, 1)]
    body = "".join(hatch(c, 3) + path(c, True) for c in cols) \
        + line((x - t, 180 - 100 * ppi), (x - t, 180 + 110 * ppi), dash=dash) + line((x + t, 180 - 84 * ppi), (x + t, 180 + 90 * ppi), dash=dash)
    assert listed(tmp_path, body, ppi, [(x, 180), (x, 180 + 100 * ppi), (x + 40 * ppi, 180)], known=cols) == {0}


@pytest.mark.parametrize("col", ["0.96 0.92 1 rg", "0.93 0.96 1 rg", "1 0.93 0.93 rg"])
def test_a_very_pale_colour_in_an_outline_is_a_fill(tmp_path, col):
    q = mid(30, 30)
    assert listed(tmp_path, path(q, True, col=col, op="f") + path(q, True), 1.125, [(210, 180)]) == {0}


# ───────────── and lettering, frames and the background are none, whatever they stand against ─────────────

GLYPHS = {                                                         # (letters as filled outlines, in boxes of 5 x 7)
    "S": [(0, 0), (5, 0), (5, 1.4), (1.4, 1.4), (1.4, 2.8), (5, 2.8), (5, 7), (0, 7), (0, 5.6), (3.6, 5.6), (3.6, 4.2), (0, 4.2)],
    "L": [(0, 0), (1.4, 0), (1.4, 5.6), (5, 5.6), (5, 7), (0, 7)], "T": [(0, 0), (5, 0), (5, 1.4), (3.2, 1.4), (3.2, 7), (1.8, 7), (1.8, 1.4), (0, 1.4)],
    "E": [(0, 0), (5, 0), (5, 1.4), (1.4, 1.4), (1.4, 2.8), (4, 2.8), (4, 4.2), (1.4, 4.2), (1.4, 5.6), (5, 5.6), (5, 7), (0, 7)],
    "F": [(0, 0), (5, 0), (5, 1.4), (1.4, 1.4), (1.4, 2.8), (4, 2.8), (4, 4.2), (1.4, 4.2), (1.4, 7), (0, 7)],
}


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("high", [9, 12, 18])
@pytest.mark.parametrize("turned", [False, True])
def test_a_word_of_filled_letters_is_no_place(tmp_path, turned, high, ppi):
    k, body, at = high / 7, "", []
    for i, c in enumerate("STEELSLEFT"):
        x, y = 40 + i * 6.6 * k, 180
        q = [(x + u * k, y + v * k) for u, v in GLYPHS[c]]
        q = [(y, x) for x, y in q][::-1] if turned else q
        body += path(q, True, col="0 g", op="f")
        at.append((x + 0.7 * k, y + 0.7 * k) if not turned else (y + 0.7 * k, x + 0.7 * k))
    assert listed(tmp_path, body, ppi, at) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_a_note_in_a_double_frame_is_no_place(tmp_path, ppi):
    body = rect(171, 158, 78, 44) + rect(174, 161, 72, 38) + "".join(text(210, 167 + 9 * k, t) for k, t in enumerate(("SEE SCHEDULE", "MIN OPENING", "COORDINATE", "NOTE 4")))
    assert listed(tmp_path, body, ppi, [(210, 176), (200, 185), (172.5, 180)]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_a_thickness_tag_against_a_wall_is_no_place(tmp_path, ppi):
    wall = mid(140 * ppi, 12 * ppi, 210, 180 - 12 - 6 * ppi)
    body = hatch(wall, 3) + path(wall, True) + path(ring(12, n=4), True) + text(210, 180, '8"', 6)
    assert listed(tmp_path, body, ppi, [(213, 184)], known=[wall]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_a_balcony_with_a_second_line_along_its_edge_is_no_place(tmp_path, ppi):
    w, h, e = 31 * ppi, 104 * ppi, 3.5 * ppi
    x, y = 210 - w / 2 + e, 180 - h / 2 + e
    edge = "".join(line((x, y + k * (h - 2 * e) / 12), (x, y + (k + 0.8) * (h - 2 * e) / 12)) for k in range(12)) \
        + line((x, y), (x + w - 2 * e, y)) + line((x + w - 2 * e, y), (x + w - 2 * e, y + h - 2 * e)) + line((x, y + h - 2 * e), (x + w - 2 * e, y + h - 2 * e))
    assert listed(tmp_path, path(mid(w, h), True) + edge, ppi, [(210, 170)]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_a_wall_and_the_line_with_its_name_beside_it_are_no_wider_wall(tmp_path, ppi):
    wall, y = mid(160 * ppi, 10 * ppi), 180 + 24 * ppi
    x0, x1 = 210 - 80 * ppi, 210 + 80 * ppi
    body = hatch(wall, 3) + path(wall, True) + line((x0, y), (x1, y)) + line((x0, 180), (x0, y)) + line((x1, 180), (x1, y)) + text(210, 180 + 15 * ppi, "LENGTH OF WALL", 6)
    assert listed(tmp_path, body, ppi, [(210 + 60 * ppi, 180 + 14 * ppi)], known=[wall]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_a_table_and_a_bath_against_a_hatched_wall_are_no_place(tmp_path, ppi):
    """The wall's hatching is cut off at the wall when the sheet is printed: its lines run on, unseen, through what stands beside it."""
    wall = mid(140 * ppi, 12 * ppi, 210, 100)
    y = 100 + 6 * ppi + 1
    table = "".join(line((150, y + 10 * k), (270, y + 10 * k)) for k in range(8)) + "".join(line((x, y), (x, y + 70)) for x in (150, 185, 230, 270)) \
        + "".join(text(x, y + 5 + 10 * k, t, 5.5) for k in range(7) for x, t in ((167, f"F{k}"), (207, "4x4x12"), (250, "5-#5")))
    bath = rect(210 - 30 * ppi, y, 60 * ppi, 30 * ppi) + path([(210 + 26 * ppi * math.cos(a / 16 * math.pi), y + 15 * ppi + 12 * ppi * math.sin(a / 16 * math.pi)) for a in range(32)], True)
    cut = clipped(wall, "".join(line((x, 0), (x + 360, 360), w=0.25) for x in range(-360, 420, 4))) + path(wall, True)
    assert listed(tmp_path, cut + table, ppi, [(207, y + 40)]) == set()
    assert listed(tmp_path, cut + bath, ppi, [(210 + 10 * ppi, y + 15 * ppi)], known=[wall]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_what_lies_between_the_slab_edge_and_the_lot_line_is_no_place(tmp_path, ppi):
    i = lambda v: v * ppi                                          # noqa: E731
    gap = [(100, 60), (100 + i(200), 60), (100 + i(200), 60 + i(8)), (100 + i(8), 60 + i(8)), (100 + i(8), 60 + i(60)), (100 + i(40), 60 + i(60)), (100 + i(40), 60 + i(180)), (100, 60 + i(180))]
    col = box(100 + i(40), 60 + i(100), i(20), i(20))
    body = path(gap, True) + hatch(col, 3) + path(col, True)
    assert listed(tmp_path, body, ppi, [(100 + i(20), 60 + i(90))], known=[col]) == set()


@pytest.mark.parametrize("ppi", SCALES)
def test_the_line_round_the_walls_of_a_shaft_does_not_make_the_shaft_solid(tmp_path, ppi):
    w, h, t = 110 * ppi, 100 * ppi, 9 * ppi
    x, y = 210 - w / 2, 180 - h / 2
    walls = [box(x, y + 2 * t, t, h - 3 * t), box(x + w - t, y + 2 * t, t, h - 3 * t), box(x, y + h - t, w, t)]
    body = "".join(scattered(q, lambda a, b: line((a, b), (a + 0.8, b + 0.5), w=0.3), 2.2) + path(q, True) for q in walls) + path(box(x, y, w, h), True) + line((x + t, 180), (x + w - t, 180), w=1.4)
    assert listed(tmp_path, body, ppi, [(210, 180 + 12 * ppi), (x + t / 2, 180)]) == {1}


@pytest.mark.parametrize("ppi", SCALES)
def test_two_bars_either_side_of_a_column_are_no_solid_shape(tmp_path, ppi):
    w, h = 144 * ppi, 37 * ppi
    x, y, cw, ch = 210 - w / 2, 180 - h / 2, 24 * ppi, 12 * ppi
    col = box(210 - cw / 2, y + h - ch - 3 * ppi, cw, ch)
    body = hatch(col, 3) + path(col, True) + line((x, y), (x + w, y), w=2.2) + line((x, y + h), (x + w, y + h), w=2.2) + text(210 + 40 * ppi, 180 - 8 * ppi, "TYP", 5)
    assert listed(tmp_path, body, ppi, [(x + 20 * ppi, 180), (210, y + h - 9 * ppi)]) == {1}


@pytest.mark.parametrize("ppi", SCALES)
def test_the_bars_round_an_opening_that_was_read_are_no_place(tmp_path, ppi):
    hole, col = mid(110 * ppi, 20 * ppi), box(20, 20, 20 * ppi, 20 * ppi)
    page = sheet(tmp_path, hatch(hole) + path(hole, True) + path(mid(170 * ppi, 34 * ppi), True, w=1.4) + path(col, True))
    assert plan_unread.find(page, ppi, [col, hole], [col]) == []
    assert plan_unread.find(page, ppi, [col, hole], [col, hole])


@pytest.mark.parametrize("ppi", SCALES)
@pytest.mark.parametrize("grey", ["0.8 G", "0.65 G", "0.55 G"])
def test_a_room_of_the_grey_background_beside_a_column_is_no_place(tmp_path, grey, ppi):
    col, room = mid(20 * ppi, 20 * ppi), box(210 + 10 * ppi, 160, 44 * ppi, 40 * ppi)
    body = path(col, True, col="0 g", op="f") + path(room, True, col=grey, w=0.3)
    assert listed(tmp_path, body, ppi, [(210 + 30 * ppi, 180)], known=[col]) == set()
    assert listed(tmp_path, body.replace(grey, "0.5 0.5 0.9 RG"), ppi, [(210 + 30 * ppi, 180)], known=[col]) == {0}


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
def winding(p):
    r = 36 * p
    return path(ring(r), True) + "".join(line((210, 180), q, w=0.4) for q in ring(r, n=16)), [(210 + 0.6 * r, 180 + 0.25 * r)]


def small_lot(p):
    q = mid(170 * p, 118 * p)
    return hatch(q, 5) + path(q, True) + rect(160, 174, 100, 12, col="1 g", op="f") + text(210, 180, "EXIST. BUILDING N.I.C.", 7), [(210 + 50 * p, 180 + 30 * p)]


NONE = {"a stair flight": flight, "a winding stair": winding, "a neighbour's small house": small_lot, "bars side by side": bars, "a shaft crossed by its diagonals": shaft, "the architect's light rooms": rooms, "the cells of a table": table,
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
