"""A drawing that sets its letters as outlines carries the text beside them in a stand-in font, whose box runs past the last letter. A tag's ring goes round
the letters, not round that box: such a tag is read, and nobody is asked whether it is one. Synthetic drawings only."""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_tag_symbols as pts  # noqa: E402

K = 0.5523


def _d(items, filled=False, colour=(0, 0, 0)):
    ps = [p for it in items for p in it[1:]]
    xs, ys = [p[0] for p in ps], [p[1] for p in ps]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "TEXT", "filled": filled, "colour": colour, "width": 0.5}


def pill(cx, cy, w, h, turn=False):
    """two flat sides and two end caps, four paths"""
    r, a, b = h / 2, cx - w / 2 + h / 2, cx + w / 2 - h / 2
    f = (lambda p: (cx + (p[1] - cy), cy + (p[0] - cx))) if turn else (lambda p: p)
    cap = lambda x, s: [("c", *map(f, ((x, cy - r), (x + s * K * r, cy - r), (x + s * r, cy - K * r), (x + s * r, cy)))),  # noqa: E731
                        ("c", *map(f, ((x + s * r, cy), (x + s * r, cy + K * r), (x + s * K * r, cy + r), (x, cy + r))))]
    return [_d([("l", f((a, cy - r)), f((b, cy - r)))]), _d([("l", f((a, cy + r)), f((b, cy + r)))]), _d(cap(a, -1)), _d(cap(b, 1))]


def tag(text, cx, cy, over=1.35, turn=False, letters=True, ringed=True, drop=0):
    """(word box, drawings): letters 5 wide, a ring round them, and a text box `over` times as long as the letters"""
    n, wide = len(text), 5.0
    x0, y0 = cx - n * wide / 2, cy - 4.5
    f = (lambda x, y: (cx + (y - cy), cy + (x - cx))) if turn else (lambda x, y: (x, y))
    dr = []
    for i in range(n - drop) if letters else ():
        a, b = f(x0 + i * wide + 0.4, y0 + 0.5), f(x0 + (i + 1) * wide - 0.4, y0 + 8.5)
        dr.append(_d([("l", a, (b[0], a[1])), ("l", (b[0], a[1]), b), ("l", b, (a[0], b[1])), ("l", (a[0], b[1]), a)], True))
    a, b = f(x0, y0), f(x0 + n * wide * over, y0 + 9)
    if ringed:
        dr += pill(cx, cy, n * wide + 9, 12.5, turn)
    return (text, *a, *b, "ttb" if turn else "ltr"), dr


def read(*tags):
    ws, dr = [t[0] for t in tags], [d for t in tags for d in t[1]]
    return sorted(s["text"] for s in pts.tag_symbols(SimpleNamespace(drawings=dr, width=2000.0, height=2000.0), boxes=ws)["symbols"])


@pytest.mark.parametrize("seed", range(25))
def test_every_ringed_mark_is_read_once_however_long_its_text_box_is(seed):
    r = random.Random(seed)
    tags, want = [], []
    for i in range(8):
        text = r.choice(["W", "D", "SW"]) + r.choice(["-", ""]) + str(r.randint(1, 29))
        tags.append(tag(text, 120 + 200 * (i % 4), 200 + 300 * (i // 4), over=r.uniform(1.0, 1.5), turn=r.random() < 0.3))
        want.append(text)
    assert read(*tags) == sorted(want)


def test_without_its_letters_or_its_ring_nothing_is_read_into_it():
    assert read(tag("W-15", 300, 300, over=1.5)) == ["W-15"]
    assert read(tag("W-15", 300, 300, over=1.5, letters=False)) == []        # nothing shows where the word really is
    assert read(tag("W-15", 300, 300, over=1.5, drop=1)) == []               # a shape is missing: these may be another word's
    assert read(tag("W-15", 300, 300, over=1.5, ringed=False)) == []


def test_a_round_ended_tag_is_one_shape_however_its_ends_are_cut_into_curves():
    """Two curves to a round end, or three: from the ends of the curves alone the first passed for a hexagon and the other for a circle, and a mark with both
    was not counted for being "drawn in different shapes"."""
    def cap(x, cy, r, s, n):
        import math
        k = 4 / 3 * math.tan(math.pi / n / 4)
        out = []
        for i in range(n):
            a, b = (-math.pi / 2 + math.pi * (i + j) / n for j in (0, 1))
            p, q = ((x + s * r * math.cos(t), cy + r * math.sin(t)) for t in (a, b))
            out.append(("c", p, (p[0] - s * k * r * math.sin(a), p[1] + k * r * math.cos(a)), (q[0] + s * k * r * math.sin(b), q[1] - k * r * math.cos(b)), q))
        return _d(out)
    tags = []
    for i, n in enumerate((2, 3, 4, 2)):
        cx, cy = 150 + 200 * i, 300
        word, dr = tag("W-8", cx, cy, over=1.0, ringed=False)
        a, b, r = cx - 8, cx + 8, 6.25
        tags.append((word, dr + [_d([("l", (a, cy - r), (b, cy - r))]), _d([("l", (a, cy + r), (b, cy + r))]), cap(a, cy, r, -1, n), cap(b, cy, r, 1, n)]))
    ws, dr = [t[0] for t in tags], [d for t in tags for d in t[1]]
    got = pts.tag_symbols(SimpleNamespace(drawings=dr, width=2000.0, height=2000.0), boxes=ws)["symbols"]
    assert [(s["text"], s["shape"]) for s in got] == [("W-8", "rect")] * 4, [(s["text"], s["shape"]) for s in got]


def _square(mark, cx, cy, r=3.0, w=5.5, h=6.0):
    """A mark in a box with small round corners, each side and each corner a piece of its own."""
    k, dr = 0.4477 * r, []
    for a, b in (((w - r, h), (r - w, h)), ((w, h - r), (w, r - h))):
        dr += [_d([("l", *[(cx + z * p, cy + z * q) for p, q in (a, b)])]) for z in (1, -1)]
    dr += [_d([("c", *[(cx + u * p, cy + v * q) for p, q in ((w - r, h), (w - k, h), (w, h - k), (w, h - r))])]) for u in (1, -1) for v in (1, -1)]
    return (mark, cx - 1.9, cy - 3.0, cx + 1.9, cy + 3.0, "ltr"), dr


def test_a_box_with_rounded_corners_is_not_made_one_with_a_round_ended_tag():
    """The two are told apart by their shape: a number in a box unlike the sheet's door tags may be a note's."""
    word, dr = _square("3", 300, 300)
    oval, od = tag("W-15", 600, 300, over=1.0)
    got = pts.tag_symbols(SimpleNamespace(drawings=dr + od, width=2000.0, height=2000.0), boxes=[word, oval])["symbols"]
    shapes = {s["text"]: s["shape"] for s in got}
    assert set(shapes) == {"3", "W-15"} and shapes["3"] != shapes["W-15"], shapes
