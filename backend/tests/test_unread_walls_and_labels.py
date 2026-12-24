"""Empty walls, cores and beams are found however their faces are cut; a member with its own name in it is a member; a fill in a
light pen or drawn wide is a fill.

The sheets are made here. The wall networks are drawn at random: walls laid across and along each other, their outline drawn
whole, stroke by stroke, dashed or open where a wall runs on; a pipe in any wall must be listed."""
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


def box(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def rect(x, y, wide, high, **k):
    return path(box(x, y, wide, high), True, **k)


def circle(x, y, r, **k):
    return path([(x + r * math.cos(a * math.pi / 24), y + r * math.sin(a * math.pi / 24)) for a in range(48)], True, **k)


def text(x, y, t, size=6.0):
    """Printed text with its middle at x, y."""
    x -= 0.27 * size * len(t)
    return f"BT 0 g /F1 {size} Tf 1 0 0 -1 {x:.2f} {y + 0.35 * size:.2f} Tm ({t}) Tj ET\n"


NOTES = "".join(text(60 + 140 * k, y, t, 7) for y, t in ((14, "SEE NOTE 4 ON S-001"), (350, "TYP. U.O.N.")) for k in range(3))


def hatch(x, y, w, h, step, ang=45, col="0 G", pw=0.3):
    out, L = f"q {x} {y} {w} {h} re W n {col} {pw} w ", w + h
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    cx, cy, k = x + w / 2, y + h / 2, -L
    while k < L:
        px, py = cx - s * k, cy + c * k
        out += f"{px - c * L:.2f} {py - s * L:.2f} m {px + c * L:.2f} {py + s * L:.2f} l S "
        k += step
    return out + "Q\n"


def listed(tmp_path, body, ppi, pipes, r=1.6):
    """Which of the pipes are listed."""
    areas = plan_unread.find(sheet(tmp_path, NOTES + body), ppi)
    ids = [{"id": n, "kind": "riser", "x": x, "y": y, "r": r} for n, (x, y) in enumerate(pipes)]
    return {i for p in plan_unread.places(areas, ids) for i in p["pipes"]}


# ───────────── walls ─────────────

def _lines(p, close=True, **k):
    q = p + p[:1] if close else p
    return "".join(line(a, b, **k) for a, b in zip(q, q[1:]))


def _core(p):
    w, h, t = 120 * p, 96 * p, 12 * p
    x, y = 210 - w / 2, 180 - h / 2
    return box(x, y, w, h), box(x + t, y + t, w - 2 * t, h - 2 * t), [(x + t / 2, 180), (210, y + t / 2), (x + t / 2, y + t / 2)]


def core_whole(p):
    a, b, q = _core(p)
    return path(a, True) + path(b, True), q


def core_in_eight_lines(p):
    a, b, q = _core(p)
    return _lines(a) + _lines(b), q


def core_in_open_polylines(p):
    a, b, q = _core(p)
    return path(a + a[:1]) + path(b[2:] + b[:3]), q


def core_dashed(p):
    a, b, q = _core(p)
    return path(a, True, dash="5 2.5") + path(b, True, dash="5 2.5"), q


def core_with_a_partition(p):
    w, h, t = 180 * p, 90 * p, 12 * p
    x, y, i = 210 - w / 2, 180 - h / 2, (180 * p - 36 * p) / 2
    return rect(x, y, w, h) + rect(x + t, y + t, i, h - 2 * t) + rect(x + 2 * t + i, y + t, i, h - 2 * t), [(210, 180), (x + t / 2, 180)]


def core_small(p):
    w, h, t = 80 * p, 72 * p, 8 * p
    return rect(210 - w / 2, 180 - h / 2, w, h) + rect(210 - w / 2 + t, 180 - h / 2 + t, w - 2 * t, h - 2 * t), [(210 - w / 2 + t / 2, 180)]


def wall_round(p):
    return circle(210, 180, 60 * p) + circle(210, 180, 48 * p), [(210 + 54 * p, 180), (210, 180 - 54 * p)]


def wall_loop(p):
    w, h, t = 195 * p, 170 * p, 14 * p
    return rect(210 - w / 2, 180 - h / 2, w, h) + rect(210 - w / 2 + t, 180 - h / 2 + t, w - 2 * t, h - 2 * t), [(210, 180 - h / 2 + t / 2)]


def corner_running_on(p):
    a, t = 110 * p, 12 * p
    x, y = 210 - a / 2, 180 - a / 2
    return (line((x, y), (x + a, y)) + line((x, y), (x, y + a)) + line((x + t, y + t), (x + a, y + t)) + line((x + t, y + t), (x + t, y + a)),
            [(x + t / 2, y + a / 2), (x + a / 2, y + t / 2)])


def tee_running_on(p):
    L, t, g, y = 150 * p, 12 * p, 6 * p, 150
    return (line((210 - L / 2, y), (210 + L / 2, y)) + line((210 - L / 2, y + t), (210 - g, y + t)) + line((210 + g, y + t), (210 + L / 2, y + t))
            + line((210 - g, y + t), (210 - g, y + t + 80 * p)) + line((210 + g, y + t), (210 + g, y + t + 80 * p)),
            [(210 - L / 4, y + t / 2), (210 + L / 4, y + t / 2), (210, y + t + 40 * p)])


def girder_with_a_cross_beam(p):
    L, h, t, c, out = 190 * p, 100 * p, 14 * p, 20 * p, ""
    for sx in (-1, 1):
        for sy in (-1, 1):
            out += rect(210 + sx * L / 2 - c / 2, 180 + sy * h / 2 - c / 2, c, c)
    for sy in (-1, 1):
        o, i, e = 180 + sy * (h / 2 + t / 2), 180 + sy * (h / 2 - t / 2), L / 2 - c / 2
        out += line((210 - e, o), (210 + e, o)) + line((210 - e, i), (210 - t / 2, i)) + line((210 + t / 2, i), (210 + e, i))
    for sx in (-1, 1):
        out += line((210 + sx * t / 2, 180 - h / 2 + t / 2), (210 + sx * t / 2, 180 + h / 2 - t / 2))
    return out, [(210 - L / 4, 180 - h / 2), (210 + L / 4, 180 + h / 2), (210, 180)]


def two_wall_lines(p):
    L, t = 160 * p, 10 * p
    return line((210 - L / 2, 180 - t / 2), (210 + L / 2, 180 - t / 2), w=1.4) + line((210 - L / 2, 180 + t / 2), (210 + L / 2, 180 + t / 2), w=1.4), [(210, 180)]


def two_dashed_lines(p):
    L, t = 170 * p, 30 * p
    return "".join(line((210 - L / 2, 180 + s * t / 2), (210 + L / 2, 180 + s * t / 2), dash="6 3") for s in (-1, 1)), [(210, 180), (150, 180)]


def wide_cap(p):
    return rect(210 - 36 * p, 180 - 36 * p, 72 * p, 72 * p, w=1.0), [(210, 180)]


def wide_girder(p):
    return rect(210 - 80 * p, 180 - 36 * p, 160 * p, 72 * p), [(210, 180)]


WALLS = [core_whole, core_in_eight_lines, core_in_open_polylines, core_dashed, core_with_a_partition, core_small, wall_round, wall_loop,
         corner_running_on, tee_running_on, girder_with_a_cross_beam, two_wall_lines, two_dashed_lines, wide_cap, wide_girder]


@pytest.mark.parametrize("draw", WALLS, ids=lambda f: f.__name__)
@pytest.mark.parametrize("ppi", SCALES)
def test_an_empty_wall_or_beam_is_listed_however_its_faces_are_cut(tmp_path, draw, ppi):
    body, pipes = draw(ppi)
    assert listed(tmp_path, body, ppi, pipes) == set(range(len(pipes)))


def network(seed, ppi):
    """Walls laid across each other at random: (what is drawn, pipes in them)."""
    from shapely import Point, Polygon, affinity, box as rect_, unary_union
    R = random.Random(seed)
    t = R.choice([6, 8, 10, 12, 16, 24]) * ppi
    v = sorted(R.sample(range(40, 380, 10), 2 + R.random().__gt__(0.5)))
    h = sorted(R.sample(range(50, 310, 10), 2))
    v, h = [x for i, x in enumerate(v) if not i or x - v[i - 1] > 3 * t], [y for i, y in enumerate(h) if not i or y - h[i - 1] > 3 * t]
    over = R.choice([0, 0, 25])
    walls = [rect_(x, h[0] - over, x + t, h[-1] + t + over) for x in v] + [rect_(v[0] - over, y, v[-1] + t + over, y + t) for y in h]
    g = affinity.rotate(unary_union(walls), R.choice([0, 0, 0, 90, 30, 12]), (210, 180))
    how = R.choice(["whole", "strokes", "polylines", "dashed", "one path"])
    out, rings = "", [list(r.coords)[:-1] for r in (g.exterior, *g.interiors)]
    pen = R.choice([0.35, 0.7, 1.2])
    if how == "one path":
        out = f"0 G {pen} w " + " ".join(" ".join(f"{x:.2f} {y:.2f} {'l' if i else 'm'}" for i, (x, y) in enumerate(p)) + " h" for p in rings) + " S\n"
    for p in rings if not out else []:
        if how == "whole":
            out += path(p, True, w=pen)
        elif how == "dashed":
            out += path(p, True, w=pen, dash="5 2.5")
        elif how == "strokes":
            e = list(zip(p, p[1:] + p[:1]))
            R.shuffle(e)
            out += "".join(line(a, b, w=pen) for a, b in e)
        else:
            k = R.randrange(len(p))
            q = p[k:] + p[:k + 1]
            m = R.randrange(1, len(q) - 1)
            out += path(q[:m + 1], w=pen) + path(q[m:], w=pen)
    pipes, inner = [], g.buffer(-min(0.3 * t, t / 2 - 1.0))
    while len(pipes) < 6:
        q = Point(R.uniform(0, W), R.uniform(0, H))
        if inner.contains(q):
            pipes.append((q.x, q.y))
    return out, pipes, (how, round(t / ppi), over)


@pytest.mark.parametrize("seed", range(40))
def test_a_pipe_in_any_wall_of_a_random_network_is_listed(tmp_path, seed):
    ppi = SCALES[seed % 3]
    body, pipes, what = network(seed, ppi)
    assert listed(tmp_path, body, ppi, pipes, 1.0) == set(range(6)), what


def test_the_room_inside_a_core_and_the_bay_between_beams_are_no_places(tmp_path):
    for ppi in SCALES:
        assert listed(tmp_path, core_whole(ppi)[0], ppi, [(210, 180)]) == set()
        L, t, c = 170 * ppi, 12 * ppi, 40 * ppi
        two = "".join(rect(210 - L / 2, 180 + s * (c / 2 + t / 2) - t / 2, L, t) for s in (-1, 1))
        assert listed(tmp_path, two, ppi, [(210, 180), (210, 180 - c / 2 - t / 2)]) == {1}


def test_bars_side_by_side_and_a_measured_strip_are_no_wall(tmp_path):
    for ppi in SCALES:
        bars = "".join(line((140, 180 + 28 * k), (280, 180 + 28 * k), w=0.9) for k in (-1, 0, 1))
        assert listed(tmp_path, bars, ppi, [(220, 180), (220, 166), (220, 194)]) == set()


# ───────────── a member with its name in it ─────────────

def column_with_three_lines(p):
    s = max(30 * p, 30)
    return rect(210 - s / 2, 180 - s / 2, s, s) + text(210, 171, "C12") + text(210, 180, "24x30") + text(210, 189, "8-#9"), [(210 + s / 2 - 4, 180 - s / 2 + 4)]


def wall_close_round_its_label(p):
    return rect(210 - 25, 175, 50, 10) + text(210, 180, '12" CONC. WALL'), [(210 - 21, 180)]


def round_column(name, d):
    def draw(p):
        r = d * p / 2
        return circle(210, 180, r) + text(210, 180, name, min(7, r)), [(210 + r * 0.6, 180)]
    return draw


def round_column_with_three_lines(p):
    r = max(18 * p, 17)
    return circle(210, 180, r) + text(210, 173, "C12", 5.5) + text(210, 180, '36" DIA', 5.5) + text(210, 187, "8-#9", 5.5), [(211, 180)]


def eight_sided_column(p):
    r = 14 * p
    return path([(210 + r * math.cos(math.pi * (1 + 2 * k) / 8), 180 + r * math.sin(math.pi * (1 + 2 * k) / 8)) for k in range(8)], True) \
        + text(210, 180, "C4", min(7, r)), [(210, 180)]


LABELLED = {"three lines in a square": column_with_three_lines, "a wall close round its label": wall_close_round_its_label,
            "round C1": round_column("C1", 24), "round C12": round_column("C12", 30), "round, three lines": round_column_with_three_lines,
            "eight sides": eight_sided_column}


@pytest.mark.parametrize("name", sorted(LABELLED))
@pytest.mark.parametrize("ppi", SCALES)
def test_a_member_with_its_own_name_in_it_is_listed(tmp_path, name, ppi):
    body, pipes = LABELLED[name](ppi)
    assert listed(tmp_path, body, ppi, pipes) == set(range(len(pipes)))


def grid_bubble(name):
    return lambda: circle(210, 180, 11) + text(210, 180, name, 9) + line((210, 191), (210, 290), w=0.3, dash="10 3 2 3")


NOTED = {
    "a grid letter": grid_bubble("C"), "a grid number": grid_bubble("12"), "a grid name with a dot": grid_bubble("A.5"),
    "a six-sided keynote": lambda: path([(210 + 9 * math.cos(k * math.pi / 3), 180 + 9 * math.sin(k * math.pi / 3)) for k in range(6)], True) + text(210, 180, "4", 7),
    "a level in a box": lambda: rect(188, 173, 44, 14) + text(210, 180, "T/S 42.50", 7),
    "a detail bubble": lambda: circle(210, 180, 12) + line((198, 180), (222, 180), w=0.5) + text(210, 174, "3", 7) + text(210, 186, "S-301", 6),
    "a note in a frame": lambda: rect(170, 160, 80, 40) + text(210, 168, "SEE NOTE 4") + text(210, 176, "ON SHEET") + text(210, 184, "FOR DETAIL") + text(210, 192, "TYPICAL"),
}


@pytest.mark.parametrize("name", sorted(NOTED))
@pytest.mark.parametrize("ppi", SCALES)
def test_a_note_in_its_frame_is_not_listed(tmp_path, name, ppi):
    assert listed(tmp_path, NOTED[name](), ppi, [(210, 180), (210, 185), (207, 182)]) == set()


# ───────────── light and wide fills ─────────────

def _in(size, draw):
    return lambda p: (draw(210 - size * p / 2, 180 - size * p / 2, size * p), [(212, 183)])


LIGHT = {
    "yellow hatching": _in(36, lambda x, y, s: hatch(x, y, s, s, 4, col="1 1 0 RG")),
    "light grey hatching": _in(36, lambda x, y, s: hatch(x, y, s, s, 4, col="0.77 G")),
    "light green hatching": _in(36, lambda x, y, s: hatch(x, y, s, s, 4, col="0.5 1 0.5 RG")),
    "a yellow outline": _in(36, lambda x, y, s: rect(x, y, s, s, col="1 1 0 RG")),
    "a light grey outline": _in(24, lambda x, y, s: rect(x, y, s, s, col="0.77 G")),
    "hatching 20 points apart": _in(110, lambda x, y, s: hatch(x, y, s, s, 20)),
    "a net 16 points wide": _in(90, lambda x, y, s: hatch(x, y, s, s, 16, 0) + hatch(x, y, s, s, 16, 90)),
}


@pytest.mark.parametrize("name", sorted(LIGHT))
@pytest.mark.parametrize("ppi", SCALES)
def test_a_light_or_wide_fill_is_listed(tmp_path, name, ppi):
    body, pipes = LIGHT[name](ppi)
    assert listed(tmp_path, body, ppi, pipes) == set(range(len(pipes)))


@pytest.mark.parametrize("ppi", SCALES)
def test_dots_thrown_into_an_outline_are_listed_however_far_apart(tmp_path, ppi):
    R, s = random.Random(3), 48 * ppi
    dots = "".join(circle(210 - s / 2 + R.random() * s, 180 - s / 2 + R.random() * s, 0.4, col="0 g", op="f") for _ in range(26))
    assert listed(tmp_path, dots, ppi, [(210, 180)]) == {0}


def test_the_background_drawing_in_a_light_pen_is_no_place(tmp_path):
    """Rooms all over the sheet in one light pen are the architect's; the hatched pier in another light pen is not."""
    R, back = random.Random(5), ""
    for x in range(14, 330, 98):
        for y in range(30, 260, 100):
            back += rect(x, y, 80 + R.random() * 16, 78 + R.random() * 20, col="0.8 G", w=0.4)
    pier = hatch(190, 160, 40, 40, 4, col="1 0.9 0 RG")
    assert listed(tmp_path, back, 1.125, [(x + 40, y + 40) for x in range(14, 330, 98) for y in range(30, 260, 100)]) == set()
    assert listed(tmp_path, back + pier, 1.125, [(210, 180)]) == {0}


def why(tmp_path, body, ppi, pipes):
    """{pipe: how it is listed}: "one by one" or on the sheet's one line of shapes that may be concrete."""
    areas = plan_unread.find(sheet(tmp_path, body), ppi)
    out = {}
    for p in plan_unread.places(areas, [{"id": i, "kind": "riser", "x": x, "y": y, "r": 1.6} for i, (x, y) in enumerate(pipes)]):
        for i in p["pipes"]:
            out.setdefault(i, set()).add("maybe" if p["why"] == ["maybe"] else "one by one")
    return out


def test_two_lines_side_by_side_share_the_sheets_one_line_and_a_closed_outline_has_its_own(tmp_path):
    ppi = 1.125
    rooms = "".join(line((20, y), (400, y), w=0.5) + line((20, y + 6), (400, y + 6), w=0.5) for y in (60, 180, 300))
    got = why(tmp_path, rooms + rect(200, 100, 27, 27), ppi, [(100, 63), (300, 183), (213, 113)])
    assert got == {0: {"maybe"}, 1: {"maybe"}, 2: {"one by one"}}


def test_a_strip_painted_as_triangles_with_a_repeated_corner_is_read(tmp_path):
    flat = "0 g 300 40 m 320 40 l 320 60 l h 300 40 m 300 40 l 320 60 l h f\n"
    assert why(tmp_path, flat + rect(200, 100, 27, 27), 1.125, [(213, 113)]) == {0: {"one by one"}}


def test_a_white_box_laid_behind_a_letter_is_nothing(tmp_path):
    box_ = "q 1 g 1 G 0 w 203 173 14 14 re B Q\n"
    assert why(tmp_path, line((60, 180), (380, 180)) + box_ + text(210, 180, "S"), 1.125, [(214, 184)]) == {}


@pytest.mark.parametrize("ppi", [1.125, 1.5])
@pytest.mark.parametrize("turned", [False, True])
def test_columns_dashed_with_the_gap_in_the_middle_of_each_side_are_no_brackets(tmp_path, ppi, turned):
    """Twelve of them, each in two halves round its printed number: a row of "[ ]" to look at."""
    body, pipes = "", []
    for n in range(12):
        x, y, w, h = 40 + 60 * (n % 6), 90 + 110 * (n // 6), 24 * ppi, 12 * ppi
        if turned:
            w, h = h, w
        a, b = 0.42, 0.58
        if turned:
            halves = [[(x, y + a * h), (x, y), (x + w, y), (x + w, y + a * h)], [(x, y + b * h), (x, y + h), (x + w, y + h), (x + w, y + b * h)]]
        else:
            halves = [[(x + a * w, y), (x, y), (x, y + h), (x + a * w, y + h)], [(x + b * w, y), (x + w, y), (x + w, y + h), (x + b * w, y + h)]]
        body += "".join(path(p, w=0.42) for p in halves) + text(x + w / 2, y + h / 2, "%02d" % (n + 1), 7.0)
        pipes.append((x + 2, y + 2))
    assert listed(tmp_path, body, ppi, pipes) == set(range(12))


@pytest.mark.parametrize("ppi", SCALES)
def test_a_round_column_with_its_mark_and_a_line_up_to_it_is_on_the_sheets_line(tmp_path, ppi):
    """A grid line's bubble looks the same: it may be either, and is not left out."""
    r = max(15 * ppi, 11)
    body = circle(210, 180, r) + text(210, 180, "C12", min(7, r / 2)) + line((210 + r, 180), (330, 180), w=0.3)
    assert why(tmp_path, body, ppi, [(210 + 0.75 * r, 180)]) == {0: {"maybe"}}
