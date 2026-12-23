"""Every outline of an architect's tag shape holds a counted tag or is excused. The shape is learned from the plan's own
read tags, compared as a drawn shape (corners, rounded ends, proportions, any rotation). Synthetic drawings only."""
import math
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from lib import plan_openings as op  # noqa: E402
from test_review_1136c_schedule_regions import word  # noqa: E402
from test_review_1136e_layered_census import page  # noqa: E402

LAY = "XR|A-DOOR-IDEN"
FAMILY_OF = {"D3": "DOOR", "D4": "DOOR", "W1": "WINDOW"}


def _turn(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def outline(kind, cx, cy, deg=0, scale=1.0, layer=LAY):
    """one closed tag outline, 20 x 10 (a circle 12 across)"""
    L, H = 10.0 * scale, 5.0 * scale
    if kind == "rect":
        pts = [(-L, -H), (L, -H), (L, H), (-L, H)]
    elif kind == "hex":
        pts = [(-L, 0), (-L + H, -H), (L - H, -H), (L, 0), (L - H, H), (-L + H, H)]
    elif kind == "pill":
        arc = lambda x0, a0: [(x0 + H * math.cos(math.radians(a0 + 15 * k)), H * math.sin(math.radians(a0 + 15 * k)))
                              for k in range(13)]
        pts = arc(L - H, -90) + arc(-(L - H), 90)
    else:
        pts = [(6 * scale * math.cos(math.radians(15 * k)), 6 * scale * math.sin(math.radians(15 * k))) for k in range(24)]
    p = _turn(pts, cx, cy, deg)
    xs, ys = [q[0] for q in p], [q[1] for q in p]
    return {"layer": layer, "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (0, 0, 0),
            "items": [("l", p[i], p[(i + 1) % len(p)]) for i in range(len(p))]}


def mark_word(text, cx, cy):
    return word(text, cx - 4, cy - 2.5, cx + 4, cy + 2.5)


def learn(pg, marks):
    """as the product does: the outline round each read tag"""
    reads = []
    for mark, x, y in marks:
        o = op.outline_round(pg, x, y)
        if o:
            reads.append((FAMILY_OF[mark], mark, o, op.words_inside(op._words_of(pg), o)))
    return op.learned_shapes(reads)


def sheet(kind, n=4, extra_draws=(), extra_words=(), mark="D3"):
    ws, dr, marks = [], [], []
    for i in range(n):
        cx = 100 + 60 * i
        ws.append(mark_word(mark, cx, 100))
        dr.append(outline(kind, cx, 100))
        marks.append((mark, cx, 100))
    pg = page(ws + list(extra_words), dr + list(extra_draws))
    return pg, learn(pg, marks)


def places(pg, shapes):
    return sorted((round(d["x"]), round(d["y"])) for d in op.unaccounted_outlines(pg, shapes, FAMILY_OF))


KINDS = ("rect", "hex", "pill", "circle")


@pytest.mark.parametrize("kind", KINDS)
def test_an_empty_outline_of_the_learned_shape_is_found_at_any_rotation(kind):
    pg, shapes = sheet(kind, extra_draws=[outline(kind, 400, 300), outline(kind, 500, 300, deg=90),
                                          outline(kind, 600, 300, deg=33)])
    assert shapes["DOOR"] and places(pg, shapes) == [(400, 300), (500, 300), (600, 300)]
    assert shapes["DOOR"][0]["plain"] is (kind in ("rect", "circle"))


@pytest.mark.parametrize("kind,other", [(a, b) for a in KINDS for b in KINDS if a != b])
def test_another_shape_of_the_same_size_is_not_a_tag_outline(kind, other):
    pg, shapes = sheet(kind, extra_draws=[outline(other, 400, 300), outline(other, 500, 300, deg=90)])
    assert shapes["DOOR"] and places(pg, shapes) == []


def test_two_shapes_in_one_family_are_each_known():
    ws, dr, marks = [], [], []
    for i, kind in enumerate(["pill"] * 3 + ["hex"] * 3):
        cx = 100 + 60 * i
        ws.append(mark_word("D3", cx, 100))
        dr.append(outline(kind, cx, 100))
        marks.append(("D3", cx, 100))
    pg = page(ws, dr + [outline("pill", 500, 300), outline("hex", 600, 300), outline("rect", 700, 300)])
    shapes = learn(pg, marks)
    assert len(shapes["DOOR"]) == 2 and places(pg, shapes) == [(500, 300), (600, 300)]


def test_two_tags_teach_no_shape():
    pg, shapes = sheet("pill", n=2, extra_draws=[outline("pill", 400, 300)])
    assert shapes == {}


def test_a_box_round_a_tag_and_other_words_teaches_no_shape():
    ws, dr, marks = [], [], []
    for i in range(3):
        cx = 100 + 80 * i
        ws += [mark_word("D3", cx, 100), word("BEDROOM", cx - 12, 92, cx + 8, 97)]
        dr.append(outline("rect", cx, 98, scale=1.8))
        marks.append(("D3", cx, 100))
    pg = page(ws, dr)
    assert learn(pg, marks) == {}


OTHER = ["36\" x 84\"", "3'-0\" x 7'-0\"", "8'-6\"", "9\"", "120 SF", "45 SQ. FT.", "APT # 2A", "UNIT 14", "APT PHB"]
NOT_OTHER = ["BEDROOM", "EXIT", "36 x", "APT", "A-12 NOTE", "3'-0\" CLR"]


def _text(t, cx, cy):
    parts = t.split(" ")
    return [word(w, cx - 8 + 16 * i / len(parts), cy - 2, cx - 8 + 16 * (i + 1) / len(parts) - 0.5, cy + 2)
            for i, w in enumerate(parts)]


@pytest.mark.parametrize("text", OTHER)
def test_text_that_is_plainly_something_else_is_excused(text):
    pg, shapes = sheet("pill", extra_draws=[outline("pill", 400, 300)], extra_words=_text(text, 400, 300))
    assert places(pg, shapes) == []


@pytest.mark.parametrize("text", NOT_OTHER)
def test_any_other_text_is_a_doubtful_place(text):
    pg, shapes = sheet("pill", extra_draws=[outline("pill", 400, 300)], extra_words=_text(text, 400, 300))
    assert places(pg, shapes) == [(400, 300)]


def test_a_white_mask_is_not_an_outline():
    mask = dict(outline("pill", 400, 300), colour=(255, 255, 255))
    pg, shapes = sheet("pill", extra_draws=[mask])
    assert shapes and places(pg, shapes) == []


@pytest.mark.parametrize("seed", range(8))
def test_over_random_architects_exactly_the_textless_and_unknown_outlines_are_doubtful(seed):
    """60 sheets each. Truth comes from the generator: the architect's shape, which outlines hold what, and look-alikes of
    another shape."""
    rng = random.Random(seed)
    for case in range(60):
        kind = rng.choice(KINDS)
        ws, dr, marks, truth = [], [], [], []
        spots = rng.sample([(100 + 70 * i, 100 + 70 * j) for i in range(8) for j in range(6)], rng.randint(6, 30))
        n_read = rng.randint(3, min(8, len(spots) - 1))
        for k, (x, y) in enumerate(spots):
            deg = rng.choice([0, 0, 90, rng.randint(1, 179)])
            what = "read" if k < n_read else rng.choice(["empty", "misread", "other", "lookalike", "read"])
            if what == "lookalike":
                dr.append(outline(rng.choice([z for z in KINDS if z != kind]), x, y, deg))
                continue
            dr.append(outline(kind, x, y, deg if what in ("empty", "misread") else 0))      # written text runs with its outline
            if what == "read":
                mark = rng.choice(["D3", "D4"])
                ws.append(mark_word(mark, x, y))
                marks.append((mark, x, y))
                continue
            if what == "misread":
                ws.append(mark_word(rng.choice(["D", "03", "BEDROOM", "~"]), x, y))
            if what == "other":
                ws += _text(rng.choice(OTHER), x, y)
            else:
                truth.append((x, y))
        pg = page(ws, dr)
        shapes = learn(pg, marks)
        assert shapes.get("DOOR"), (seed, case, kind)
        got = places(pg, shapes)
        # "03" is a mark's look without its letter: it reads as no mark of this set, so it is doubtful too
        assert got == sorted(truth), (seed, case, kind, got, sorted(truth))


def _stroked_pill(cx, cy):
    """a pill as some CAD exports draw it: two straight sides and two rounded ends of many tiny lines, separate paths"""
    def path(pts):
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return {"layer": "", "rect": (min(xs), min(ys), max(xs), max(ys)), "colour": (0, 0, 0),
                "items": [("l", a, b) for a, b in zip(pts, pts[1:])]}
    cap = lambda x0, a0: [(x0 + 4 * math.cos(math.radians(a0 + 180 * k / 96)), cy + 4 * math.sin(math.radians(a0 + 180 * k / 96)))
                          for k in range(97)]
    return [path(cap(cx + 5, -90)), path(cap(cx - 5, 90)), path([(cx - 5, cy - 4), (cx + 5, cy - 4)]),
            path([(cx + 5, cy + 4), (cx - 5, cy + 4)])]


def test_a_pill_drawn_as_strokes_with_many_tiny_lines_is_an_outline():
    ws, dr, marks = [], [], []
    for i in range(3):
        cx = 100 + 60 * i
        ws.append(mark_word("D3", cx, 100))
        dr += _stroked_pill(cx, 100)
        marks.append(("D3", cx, 100))
    pg = page(ws, dr + _stroked_pill(400, 300))
    shapes = learn(pg, marks)
    assert shapes.get("DOOR") and places(pg, shapes) == [(400, 300)]


def test_a_size_written_beside_the_tag_is_not_part_of_the_mark():
    ws = [mark_word("D36", 200, 200), mark_word('36"', 208, 192)]
    pg = page(ws, [outline("pill", 200, 200, scale=0.7)])
    assert op.outline_round(pg, 200, 200, "D36") is not None


def _strokes(d):
    """the same outline drawn one stroke at a time"""
    return [dict(d, items=[it], rect=(min(it[1][0], it[2][0]), min(it[1][1], it[2][1]),
                                      max(it[1][0], it[2][0]), max(it[1][1], it[2][1]))) for it in d["items"]]


@pytest.mark.parametrize("deg", [0, 90, 33])
def test_a_tag_that_other_linework_runs_up_to_is_still_found(deg):
    import math as m
    pill = outline("pill", 200, 200, deg=deg, scale=0.9)
    ends = [it[1] for it in pill["items"]][::4]                          # a tread cut off where it meets the tag
    lines = []
    for x, y in ends:
        r = m.hypot(x - 200, y - 200)
        far = (x, y)
        for _ in range(4):
            nxt = (far[0] + (x - 200) / r * 12, far[1] + (y - 200) / r * 12)
            lines.append({"layer": pill["layer"], "items": [("l", far, nxt)], "colour": (0, 0, 0),
                          "rect": (min(far[0], nxt[0]), min(far[1], nxt[1]), max(far[0], nxt[0]), max(far[1], nxt[1]))})
            far = nxt
    for i in range(len(ends)):           # and the far ends run together, as a stair's stringers join its treads
        ring = [lines[4 * i + 3]["items"][0][2], lines[4 * ((i + 1) % len(ends)) + 3]["items"][0][2]]
        for k in range(6):
            u = (ring[0][0] + (ring[1][0] - ring[0][0]) * k / 6, ring[0][1] + (ring[1][1] - ring[0][1]) * k / 6)
            v = (ring[0][0] + (ring[1][0] - ring[0][0]) * (k + 1) / 6, ring[0][1] + (ring[1][1] - ring[0][1]) * (k + 1) / 6)
            lines.append({"layer": pill["layer"], "items": [("l", u, v)], "colour": (0, 0, 0),
                          "rect": (min(u[0], v[0]), min(u[1], v[1]), max(u[0], v[0]), max(u[1], v[1]))})
    pg = page([mark_word("D3", 200, 200)], _strokes(pill) + lines)
    got = op.outline_round(pg, 200, 200, "D3")
    assert got and max(got["w"], got["h"]) < 23 and len(got["shape"]["corners"]) == 0, got
