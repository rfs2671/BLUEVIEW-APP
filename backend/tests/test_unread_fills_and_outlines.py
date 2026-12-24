"""What is drawn over an area is listed, whatever its style; what is written, pointed or measured is not.

The sheets are made here: every fill and every note is drawn at three sizes and scales, on an empty page.
"""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("pypdfium2")
from lib import plan_page, plan_unread  # noqa: E402

W, H = 400, 300


def sheet(tmp_path, body: str):
    body = (f"1 0 0 -1 0 {H} cm\n" + body).encode()                 # y runs down, as on the read page
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {W} {H}] /Contents 4 0 R /Resources << >> >>".encode(),
            b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 5\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    out += b"trailer << /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % x
    f = tmp_path / "sheet.pdf"
    f.write_bytes(out)
    return plan_page.open_page(str(f), 1)


def line(*p, w=0.25, g=0.0):
    return f"{w} w {g} G " + " ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + " S\n"


def ring(*p, w=0.4):
    return f"{w} w 0 G " + " ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + " h S\n"


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def hatch(x, y, w, h, step=4.0):
    out, d = "", -h + step / 2
    while d < w:
        a, b = max(d, 0), min(d + h, w)
        if b - a > 0.5:
            out += line((x + a, y + a - d), (x + b, y + b - d))
        d += step
    return out


def triangles(x, y, w, h, step=5.0):
    n, m = max(int(w / step), 2), max(int(h / step), 2)
    return "".join(ring((x + (i + .5) * w / n - 1, y + (j + .5) * h / m + 1), (x + (i + .5) * w / n + 1, y + (j + .5) * h / m + 1),
                        (x + (i + .5) * w / n, y + (j + .5) * h / m - 1), w=0.15) for i in range(n) for j in range(m))


FILLS = {
    "hatching without an edge": hatch,
    "small triangles": triangles,
    "a grey tone": lambda x, y, w, h: f"0.8 g {x} {y} {w} {h} re f\n",
    "an empty outline": lambda x, y, w, h: ring(*box(x, y, w, h)),
    "an empty outline in four strokes": lambda x, y, w, h: "".join(line(a, b, w=0.4) for a, b in zip(box(x, y, w, h), box(x, y, w, h)[1:] + box(x, y, w, h)[:1])),
    "close ruled lines": lambda x, y, w, h: "".join(line((x + .5 + i, y), (x + .5 + i, y + h), w=0.7, g=0.6) for i in range(int(w))),
}


@pytest.mark.parametrize("name", sorted(FILLS))
@pytest.mark.parametrize("ppi", [0.75, 1.125, 1.5])
@pytest.mark.parametrize("size", [(12, 12), (12, 24), (60, 10)])
def test_a_fill_under_a_pipe_is_listed(tmp_path, name, ppi, size):
    w, h = size[0] * ppi, size[1] * ppi
    areas = plan_unread.find(sheet(tmp_path, FILLS[name](150.0, 120.0, w, h)), ppi)
    pipe = {"id": 1, "kind": "riser", "x": 150 + w / 2, "y": 120 + h / 2, "r": 1.0}
    assert [p["pipes"] for p in plan_unread.places(areas, [pipe])] == [[1]]


LETTERS = {"A": [[(0, 7), (2.5, 0), (5, 7)], [(1, 4.5), (4, 4.5)]], "E": [[(5, 0), (0, 0), (0, 7), (5, 7)], [(0, 3.5), (4, 3.5)]],
           "L": [[(0, 0), (0, 7), (5, 7)]], "T": [[(0, 0), (5, 0)], [(2.5, 0), (2.5, 7)]], "N": [[(0, 7), (0, 0), (5, 7), (5, 0)]],
           "Z": [[(0, 0), (5, 0), (0, 7), (5, 7)]]}


def words(x, y, t):
    out = ""
    for c in t:
        for s in LETTERS.get(c, []):
            out += line(*[(x + a, y + b) for a, b in s], w=0.4)
        x += 7
    return out


NOTES = {
    "a drawn note": lambda x, y: words(x - 30, y - 4, "TALLEAZNET"),
    "one heavy bar": lambda x, y: line((x - 80, y), (x + 80, y), w=1.4),
    "a dimension": lambda x, y: line((x - 60, y), (x + 60, y)) + "".join(line((x + d - 2, y + 2), (x + d + 2, y - 2), w=.6) for d in (-60, 0, 60)),
    "a leader": lambda x, y: line((x, y), (x + 60, y - 30)) + f"0 g {x} {y} m {x + 6.0} {y - 4.6} l {x + 4.8} {y - 1.0} l h f\n",
}


@pytest.mark.parametrize("name", sorted(NOTES))
@pytest.mark.parametrize("ppi", [0.75, 1.125, 1.5])
def test_a_note_is_not_listed(tmp_path, name, ppi):
    areas = plan_unread.find(sheet(tmp_path, NOTES[name](200.0, 150.0)), ppi)
    pipes = [{"id": d, "kind": "riser", "x": 200.0 + d, "y": 150.0, "r": 2.0} for d in (-20, 0, 3, 20)]
    assert plan_unread.places(areas, pipes) == []


def test_what_is_already_read_is_not_listed_again(tmp_path):
    page = sheet(tmp_path, hatch(150, 120, 30, 30))
    assert plan_unread.find(page, 1.0)
    assert plan_unread.find(page, 1.0, known=[box(150, 120, 30, 30)]) == []


def test_a_stair_is_one_place_and_a_beam_that_crosses_another_is_a_place_of_its_own(tmp_path):
    stair = "".join(ring(*box(60, 60 + 12 * k, 44, 12)) for k in range(8))
    got = plan_unread.find(sheet(tmp_path, stair), 1.0)
    assert len(got) == 1 and got[0]["box"][3] - got[0]["box"][1] > 90
    beams = ring(*box(60, 140, 280, 14), w=.8) + ring(*box(190, 40, 14, 220), w=.8)
    got = plan_unread.find(sheet(tmp_path, beams), 1.0)
    assert sorted(max(a["size_in"]) for a in got) == [220, 280]


def test_the_edge_of_what_is_read_is_no_place_and_what_stands_on_it_is(tmp_path):
    """A hatched wall was read a little too small, and a stub of the same hatching stands on it: the stub is left, the teeth are not."""
    page = sheet(tmp_path, hatch(60, 120, 280, 20) + dashes((58, 118), (342, 118)) + dashes((58, 142), (342, 142)) + hatch(180, 142, 24, 40))
    got = plan_unread.find(page, 1.0, known=[box(63, 123, 274, 14)])
    pipes = [{"id": n, "kind": "riser", "x": x, "y": y, "r": 2.0} for n, x, y in (("edge", 100, 119), ("edge", 280, 141), ("end", 61, 130), ("stub", 192, 165))]
    assert {i for p in plan_unread.places(got, pipes) for i in p["pipes"]} == {"stub"}


def test_the_pieces_of_an_area_cover_it_and_leave_its_hole_open(tmp_path):
    from shapely import Point, Polygon, unary_union
    page = sheet(tmp_path, FILLS["an empty outline"](150, 120, 40, 20))
    a, = plan_unread.areas(page, 1.0)
    assert math.isclose(unary_union([Polygon(p) for p in a["polys"]]).area, 800, rel_tol=0.1) and a["ink"] == "outline"
    frame = Polygon(box(0, 0, 100, 60), [box(20, 20, 60, 20)])
    got = [Polygon(p) for p in plan_unread.pieces(frame)]
    assert math.isclose(sum(g.area for g in got), frame.area, rel_tol=0.02) and not any(g.contains(Point(50, 30)) for g in got)


# ── outlines that are not closed, not whole, or not strokes ──

def dashes(a, b, on=5.0, off=2.5, w=0.8, g=0.0):
    n, out, L = 0.0, "", math.dist(a, b)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    while n < L:
        e = min(n + on, L)
        out += line((a[0] + ux * n, a[1] + uy * n), (a[0] + ux * e, a[1] + uy * e), w=w, g=g)
        n += on + off
    return out


def slabs(a, b, on=7.0, off=3.0, t=1.1):
    """The same dashes as some programs write them: each one painted as two black triangles."""
    out, x = "0 g\n", a[0]
    while x < b[0]:
        e = min(x + on, b[0])
        out += f"{x} {a[1]} m {e} {a[1]} l {e} {a[1] + t} l h {x} {a[1]} m {e} {a[1] + t} l {x} {a[1] + t} l h f\n"
        x += on + off
    return out


def circle(x, y, r, n=14, share=0.6, w=0.6, m=4):
    out = ""
    for k in range(n):
        t0, t1 = 2 * math.pi * k / n, 2 * math.pi * (k + share) / n
        out += line(*[(x + r * math.cos(t0 + (t1 - t0) * i / m), y + r * math.sin(t0 + (t1 - t0) * i / m)) for i in range(m + 1)], w=w)
    return out


def dash_dot(y, x0=120, x1=280):
    """Long dashes with a round dot between, as a pen with round ends draws it: a stroke of no length."""
    return "1 J " + "".join(line((x, y), (min(x + 27, x1), y), w=1) + (line((x + 36, y), (x + 36, y), w=1) if x + 36 < x1 else "")
                            for x in range(x0, x1, 45)) + "0 J "


ENDS = ring(*box(108, 138, 12, 24), w=1.0) + ring(*box(280, 138, 12, 24), w=1.0)
OPEN = {
    "a dashed beam between two columns": ENDS + dashes((120, 142), (280, 142)) + dashes((120, 158), (280, 158)),
    "a dash-dot header between two posts": ring(*box(114, 144, 6, 12), w=1.0) + ring(*box(280, 144, 6, 12), w=1.0) + dash_dot(147.7) + dash_dot(152.3)
    + "".join(words(20, y, "TALLEAN") for y in (40, 60, 80)),
    "a dashed beam painted in triangles": ENDS + slabs((120, 142), (280, 142)) + slabs((120, 158), (280, 158)),
    "a column of light broken strokes": dashes((190, 140), (214, 140), 4, 2, .5, .5) + dashes((214, 140), (214, 164), 4, 2, .5, .5)
    + dashes((214, 164), (190, 164), 4, 2, .5, .5) + dashes((190, 164), (190, 140), 4, 2, .5, .5),
    "a round pile of short dashes": circle(200, 150, 9),
    "a wall between two columns": ENDS + line((120, 143), (280, 143), w=.7) + line((120, 157), (280, 157), w=.7),
    "strokes in pairs": "".join(line((150 + 9 * i + d, 130), (150 + 9 * i + d, 170)) for i in range(11) for d in (0, 2)),
    "short dashes at every turn": "".join(line((150 + 7 * i + 2 * ((i * 7 + j * 3) % 5) / 5, 130 + 7 * j),
                                               (150 + 7 * i + 3.4 * math.cos(i * 2.1 + j), 130 + 7 * j + 3.4 * math.sin(i * 2.1 + j)))
                                          for i in range(14) for j in range(6)),
    "two marks by turns": "".join(line((150 + 6 * i, 130 + 6 * j), (152 + 6 * i, 133 + 6 * j), (154 + 6 * i, 130 + 6 * j), w=.3) if (i + j) % 2
                                  else line((150 + 6 * i, 130 + 6 * j), (150 + 6 * i, 133 + 6 * j), (153.5 + 6 * i, 133 + 6 * j), w=.3)
                                  for i in range(16) for j in range(7)),
}


@pytest.mark.parametrize("name", sorted(OPEN))
def test_an_open_or_broken_drawing_under_a_pipe_is_listed(tmp_path, name):
    areas = plan_unread.find(sheet(tmp_path, OPEN[name]), 1.125)
    pipe = {"id": 1, "kind": "riser", "x": 200.0, "y": 150.0, "r": 2.0}
    assert [p["pipes"] for p in plan_unread.places(areas, [pipe])] == [[1]]


def bows(x, y, w, h, r=5.0):
    """A cloud round a note: a closed line of equal bows."""
    p = [(x + 2 * r * i, y) for i in range(int(w / 2 / r))] + [(x + w, y + 2 * r * i) for i in range(int(h / 2 / r))] \
        + [(x + w - 2 * r * i, y + h) for i in range(int(w / 2 / r))] + [(x, y + h - 2 * r * i) for i in range(int(h / 2 / r))]
    out = []
    for a, b in zip(p, p[1:] + p[:1]):
        c, t = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.atan2(a[1] - b[1], a[0] - b[0])
        out += [(c[0] + r * math.cos(t + math.pi * k / 8), c[1] + r * math.sin(t + math.pi * k / 8)) for k in range(8)]
    return ring(*out, w=.6)


QUIET = {
    "a frame drawn close round a note": ring(*box(140, 143, 120, 14)) + words(147, 146.5, "TALLEANETZLATENT"),
    "a cloud round a changed note": bows(150, 120, 100, 60) + words(166, 146.5, "TALLEANETZ"),
    "a ring at the tail of an arrow": circle(200, 150, 3, 1, 1.0, m=24) + line((200, 147), (200, 138), w=1) + line((197, 141), (200, 138), w=1)
    + line((203, 141), (200, 138), w=1),
    "two letters with a dot between in a ring": circle(200, 150, 10, 1, 1.0, m=24)
    + line((196.2, 148), (195.2, 147), (193, 147), (191.8, 148.2), (191.8, 151.8), (193, 153), (195.2, 153), (196.2, 152), w=.4)
    + line((199.8, 152.6), (200.2, 152.6), (200.2, 153), (199.8, 153), (199.8, 152.6), w=.4)
    + line((203.8, 148), (204.8, 147), (207, 147), (208, 148), (208, 149.4), (203.8, 153), (208.2, 153), w=.4),
    "a ring with an arrow through it": circle(200, 150, 10, 1, 1.0, m=24) + line((200, 164), (200, 136), w=.5) + "0 g 197 142 m 200 134 l 203 142 l h f\n",
    "ticks along a bar": line((130, 150), (270, 150), w=.9) + "".join(line((140 + 10 * k, 147.5), (140 + 10 * k, 152.5), w=.3) for k in range(13)),
    "the thin scatter on a slab": "".join(f"0 g {40 + (i * 137) % 320} {30 + (i * 89) % 240} .4 .4 re f\n" for i in range(60)),
}


@pytest.mark.parametrize("name", sorted(QUIET))
def test_a_mark_that_belongs_to_a_note_is_not_listed(tmp_path, name):
    areas = plan_unread.find(sheet(tmp_path, QUIET[name]), 1.125)
    pipes = [{"id": d, "kind": "riser", "x": 200.0 + d, "y": 150.0, "r": 2.0} for d in (-40, -20, 0, 20, 40)]
    assert plan_unread.places(areas, pipes) == []


def test_a_frame_round_a_short_name_is_listed_it_may_be_a_member(tmp_path):
    areas = plan_unread.find(sheet(tmp_path, ring(*box(185, 142, 30, 16)) + words(190, 146.5, "TZA")), 1.125)
    assert plan_unread.places(areas, [{"id": 1, "kind": "riser", "x": 200.0, "y": 150.0, "r": 2.0}])


def clip(lines, x, y, wide, high, **k):
    """The strokes cut off at a box, as a fill is by its outline."""
    from shapely import LineString
    from shapely import box as sbox
    out = ""
    for p in lines:
        g = LineString(p).intersection(sbox(x, y, x + wide, y + high))
        out += "".join(line(*q.coords, **k) for q in getattr(g, "geoms", [g]) if q.geom_type == "LineString" and q.length > .3)
    return out


def dots(a, b, step=3.0, w=0.8):
    n = max(round(math.dist(a, b) / step), 1)
    return "1 J " + "".join(line((x := a[0] + (b[0] - a[0]) * i / n, y := a[1] + (b[1] - a[1]) * i / n), (x + .01, y), w=w) for i in range(n + 1)) + "0 J "


def turned(body, a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return f"q {c:.5f} {s:.5f} {-s:.5f} {c:.5f} {200 - 200 * c + 150 * s:.3f} {150 - 200 * s - 150 * c:.3f} cm " + body + " Q\n"


def far(y, x0=120, x1=280, on=19.0, off=14.0):
    """A line of dashes far from each other, a dot half way between."""
    out, x = "1 J ", x0
    while x < x1:
        out += line((x, y), (min(x + on, x1), y), w=.7)
        if x + on + off / 2 < x1:
            out += line((x + on + off / 2, y), (x + on + off / 2 + .01, y), w=.7)
        x += on + off
    return out + "0 J "


T_ = [(170, 130), (230, 130), (230, 146), (210, 146), (210, 185), (190, 185), (190, 146), (170, 146)]


def held(w, h, lines, turn, name=""):
    """An outline in the middle of the sheet, the fill cut off by it, and perhaps a name written over both."""
    x, y = 200 - w / 2, 150 - h / 2
    return turned(ring(*box(x, y, w, h)) + clip(lines, x, y, w, h, w=.2), turn) + words(200 - 3.5 * len(name), 146.5, name)


def rows_of_triangles(w, h, p, s):
    x, y = 200 - w / 2, 150 - h / 2
    return [[(x + u * p + v % 2 * p / 2 + a, y + v * p + b) for a, b in ((-s, s), (s, s), (0, -s), (-s, s))]
            for u in range(int(w / p) + 2) for v in range(int(h / p) + 2)]


def three_sides(k, w=36, h=36):
    x, y = 200 - w / 2, 150 - h / 2
    return [(x + k, y + 1.6 * k), (x + w - 2.6 * k, y + h * .6), (x + k, y + h - 1.6 * k)]


CUT = {
    "small triangles cut off by their outline": held(18, 18, rows_of_triangles(18, 18, 7.8, 2.65), 45, "TALE"),
    "wide waves under a bar": turned(clip([[(130 + 2 * k, v * 7.8 + 90 + 3.12 * math.sin(k / 2.2)) for k in range(71)] for v in range(15)], 182, 132, 36, 36, w=.2), 60)
    + line((164, 151), (236, 151), w=1.3),
    "an outline of dots": "".join(dots(a, b) for a, b in zip(box(185, 135, 30, 30), box(185, 135, 30, 30)[1:] + box(185, 135, 30, 30)[:1])),
    "two rows of dots between two walls": dots((182, 135), (182, 165)) + dots((218, 135), (218, 165)) + ring(*box(170, 130, 60, 5), w=.8) + ring(*box(170, 165, 60, 5), w=.8),
    "two lines of far dashes between two walls": far(128) + far(172) + ring(*box(114, 110, 6, 80), w=.8) + ring(*box(280, 110, 6, 80), w=.8),
    "circles round one middle": held(36, 36, [[(200 + r * math.cos(math.pi * k / 24), 150 + r * math.sin(math.pi * k / 24)) for k in range(49)]
                                              for r in (5.2 * (j + .6) for j in range(13))], 0, "TALE"),
    "outlines one in another with a name": turned("".join(ring(*box(173 + 5.2 * k, 127.5 + 5.2 * k, 54 - 10.4 * k, 45 - 10.4 * k), w=.2) for k in range(5)), 45)
    + words(168.5, 146.5, "TALLEATEN"),
    "triangles one in another": turned("".join(ring(*three_sides(4 * k), w=.2) for k in range(3)), 45),
    "a triangle in a triangle": ring(*three_sides(0, 27, 27), w=.2) + ring(*three_sides(6.3, 27, 27), w=.2),
}


@pytest.mark.parametrize("name", sorted(CUT))
def test_a_fill_that_looks_like_lettering_or_far_lines_is_listed(tmp_path, name):
    areas = plan_unread.find(sheet(tmp_path, CUT[name]), 1.125)
    pipe = {"id": 1, "kind": "riser", "x": 200.0, "y": 150.0, "r": 2.0}
    assert [p["pipes"] for p in plan_unread.places(areas, [pipe])] == [[1]]


@pytest.mark.parametrize("x, y, name", [(203, 177, "TALE"), (200, 181, "TALLEATEN"), (186, 172, "TALE")])
def test_an_outline_runs_on_under_the_white_behind_a_word(tmp_path, x, y, name):
    body = "".join(line(a, b, w=.4) for a, b in zip(T_, T_[1:] + T_[:1])) + f"1 g {x - 4} {y - 3} {7 * len(name) + 8} 14 re f\n" + words(x, y, name)
    areas = plan_unread.find(sheet(tmp_path, body), 1.125)
    assert plan_unread.places(areas, [{"id": 1, "kind": "riser", "x": 200.0, "y": 155.0, "r": 1.0}])


def test_the_bay_beside_a_beam_is_no_beam(tmp_path):
    """One line of far dashes alone and, a bay further, the two lines of a narrow beam: only the beam is a place."""
    body = far(120) + far(170) + far(178) + ring(*box(114, 90, 6, 110), w=.8) + ring(*box(280, 90, 6, 110), w=.8)
    areas = plan_unread.find(sheet(tmp_path, body), 1.125)
    pipes = [{"id": n, "kind": "riser", "x": 200.0, "y": y, "r": 1.5} for n, y in (("bay", 140.0), ("beam", 174.0))]
    assert [p["pipes"] for p in plan_unread.places(areas, pipes)] == [["beam"]]


def test_a_number_in_a_six_sided_ring_stays_a_tag(tmp_path):
    body = ring(*[(200 + 9 * math.sin(math.pi * k / 3), 150 - 9 * math.cos(math.pi * k / 3)) for k in range(6)]) + words(195.6, 146.5, "ZO") + ring(*box(20, 20, 360, 260))
    areas = plan_unread.find(sheet(tmp_path, body), 1.125)
    assert plan_unread.places(areas, [{"id": 1, "kind": "riser", "x": 200.0, "y": 150.0, "r": 2.0}]) == []


def test_equal_lines_drawn_with_changing_pens_are_a_fill(tmp_path):
    body = "".join(line((170, 125 + 4.2 * k), (230, 125 + 4.2 * k), w=(.1, .2, .35, .5)[k % 4], g=(.55, .4, .2, 0)[k % 4]) for k in range(12))
    areas = plan_unread.find(sheet(tmp_path, body), 1.125)
    assert plan_unread.places(areas, [{"id": 1, "kind": "riser", "x": 200.0, "y": 150.0, "r": 2.0}])


def test_a_number_in_a_leaning_triangle_is_a_tag(tmp_path):
    two = [(196, 147.5), (196.6, 146.2), (198, 145.6), (199.6, 146), (200.2, 147.2), (199.8, 148.6), (196, 152.4), (200.6, 152.4)]
    body = turned(ring((190.4, 154), (206.4, 154), (198.4, 140), w=.45) + line(*two, w=.4), 24)
    areas = plan_unread.find(sheet(tmp_path, body), 1.125)
    assert plan_unread.places(areas, [{"id": 1, "kind": "riser", "x": 199.0, "y": 149.5, "r": 1.0}]) == []
